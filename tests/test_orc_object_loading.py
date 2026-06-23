from __future__ import annotations

import ctypes
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import lljit
from lljit import SymbolNotFoundError
from lljit import orc


LLVM_AS = Path("/opt/homebrew/opt/llvm/bin/llvm-as")
LLC = Path("/opt/homebrew/opt/llvm/bin/llc")
LLVM_AR = Path("/opt/homebrew/opt/llvm/bin/llvm-ar")

OBJECT_IR = """
define i64 @compiled_add(i64 %a, i64 %b) {
entry:
  %sum = add i64 %a, %b
  ret i64 %sum
}
"""


def _require_llvm_tools() -> tuple[Path, Path]:
    llvm_as = LLVM_AS if LLVM_AS.exists() else shutil.which("llvm-as")
    llc = LLC if LLC.exists() else shutil.which("llc")
    if llvm_as is None or llc is None:
        raise unittest.SkipTest("llvm-as and llc are required for ORC object loading tests")
    return Path(llvm_as), Path(llc)


def _require_archive_tools() -> tuple[Path, Path, Path]:
    llvm_as, llc = _require_llvm_tools()
    llvm_ar = LLVM_AR if LLVM_AR.exists() else shutil.which("llvm-ar")
    if llvm_ar is None:
        raise unittest.SkipTest("llvm-ar is required for ORC static library tests")
    return llvm_as, llc, Path(llvm_ar)


def _build_object(tmp_path: Path) -> tuple[Path, bytes]:
    llvm_as, llc = _require_llvm_tools()
    ir_path = tmp_path / "compiled_add.ll"
    bitcode_path = tmp_path / "compiled_add.bc"
    object_path = tmp_path / "compiled_add.o"
    ir_path.write_text(OBJECT_IR)
    subprocess.run([str(llvm_as), str(ir_path), "-o", str(bitcode_path)], check=True)
    subprocess.run([str(llc), "-filetype=obj", str(bitcode_path), "-o", str(object_path)], check=True)
    return object_path, object_path.read_bytes()


def _build_archive(tmp_path: Path) -> tuple[Path, bytes]:
    _llvm_as, _llc, llvm_ar = _require_archive_tools()
    object_path, _object_bytes = _build_object(tmp_path)
    archive_path = tmp_path / "libcompiled_add.a"
    subprocess.run([str(llvm_ar), "rcs", str(archive_path), str(object_path)], check=True)
    return archive_path, archive_path.read_bytes()


class ORCObjectLoadingTests(unittest.TestCase):
    def test_add_object_file_path_uses_supplied_resource_tracker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            object_path, _object_bytes = _build_object(Path(tmp))

            jit = orc.LLJITBuilder().create()
            try:
                jd = jit.create_jit_dylib("object_path")
                tracker = jd.create_resource_tracker()
                returned_tracker = jit.add_object_file(jd, str(object_path), tracker)

                self.assertIs(returned_tracker, tracker)
                symbol = jit.lookup(jd, "compiled_add")
                fn = ctypes.CFUNCTYPE(ctypes.c_int64, ctypes.c_int64, ctypes.c_int64)(symbol.address)
                self.assertEqual(fn(40, 2), 42)

                tracker.remove()
                with self.assertRaises(SymbolNotFoundError):
                    jit.lookup(jd, "compiled_add")
            finally:
                jit.close()

    def test_add_object_bytes_creates_resource_tracker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _object_path, object_bytes = _build_object(Path(tmp))

            jit = orc.LLJITBuilder().create()
            try:
                jd = jit.create_jit_dylib("object_bytes")
                tracker = jit.add_object_file(jd, object_bytes)

                self.assertFalse(tracker.closed)
                symbol = jit.lookup(jd, "compiled_add")
                fn = ctypes.CFUNCTYPE(ctypes.c_int64, ctypes.c_int64, ctypes.c_int64)(symbol.address)
                self.assertEqual(fn(1, 41), 42)

                tracker.remove()
                with self.assertRaises(SymbolNotFoundError):
                    jit.lookup(jd, "compiled_add")
            finally:
                jit.close()

    def test_define_object_materialization_unit_materializes_object_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _object_path, object_bytes = _build_object(Path(tmp))

            jit = orc.LLJITBuilder().create()
            try:
                jd = jit.create_jit_dylib("object_materialization_unit")
                tracker = jd.define_object_materialization_unit(object_bytes, object_name="compiled_add.o")

                self.assertFalse(tracker.closed)
                symbol = jit.lookup(jd, "compiled_add")
                fn = ctypes.CFUNCTYPE(ctypes.c_int64, ctypes.c_int64, ctypes.c_int64)(symbol.address)
                self.assertEqual(fn(39, 3), 42)

                tracker.remove()
                with self.assertRaises(SymbolNotFoundError):
                    jit.lookup(jd, "compiled_add")
            finally:
                jit.close()

    def test_basic_object_materialization_unit_descriptor_can_be_defined(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _object_path, object_bytes = _build_object(Path(tmp))

            jit = orc.LLJITBuilder().create()
            try:
                jd = jit.create_jit_dylib("object_descriptor_materialization_unit")
                unit = orc.BasicObjectLayerMaterializationUnit(object_bytes, object_name="compiled_add.o")

                tracker = jd.define_materialization_unit(unit)

                self.assertIsInstance(tracker, orc.ResourceTracker)
                symbol = jit.lookup(jd, "compiled_add")
                fn = ctypes.CFUNCTYPE(ctypes.c_int64, ctypes.c_int64, ctypes.c_int64)(symbol.address)
                self.assertEqual(fn(38, 4), 42)
            finally:
                jit.close()

    def test_define_object_materialization_unit_accepts_object_file_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            object_path, _object_bytes = _build_object(Path(tmp))

            jit = orc.LLJITBuilder().create()
            try:
                jd = jit.create_jit_dylib("object_file_materialization_unit")
                tracker = jit.define_object_materialization_unit(jd, str(object_path))

                self.assertFalse(tracker.closed)
                symbol = jit.lookup(jd, "compiled_add")
                fn = ctypes.CFUNCTYPE(ctypes.c_int64, ctypes.c_int64, ctypes.c_int64)(symbol.address)
                self.assertEqual(fn(2, 40), 42)
            finally:
                jit.close()

    def test_link_static_library_path_materializes_member_on_lookup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            archive_path, _archive_bytes = _build_archive(Path(tmp))

            jit = orc.LLJITBuilder().create()
            try:
                jd = jit.create_jit_dylib("archive_path")
                jit.link_static_library(jd, str(archive_path))

                symbol = jit.lookup(jd, "compiled_add")
                fn = ctypes.CFUNCTYPE(ctypes.c_int64, ctypes.c_int64, ctypes.c_int64)(symbol.address)
                self.assertEqual(fn(40, 2), 42)
            finally:
                jit.close()

    def test_link_static_library_bytes_materializes_member_on_lookup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _archive_path, archive_bytes = _build_archive(Path(tmp))

            jit = orc.LLJITBuilder().create()
            try:
                jd = jit.create_jit_dylib("archive_bytes")
                jit.link_static_library(jd, archive_bytes, archive_name="libcompiled_add.a")

                symbol = jit.lookup(jd, "compiled_add")
                fn = ctypes.CFUNCTYPE(ctypes.c_int64, ctypes.c_int64, ctypes.c_int64)(symbol.address)
                self.assertEqual(fn(1, 41), 42)
            finally:
                jit.close()

    def test_static_library_generator_path_materializes_member_on_lookup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            archive_path, _archive_bytes = _build_archive(Path(tmp))

            jit = orc.LLJITBuilder().create()
            try:
                jd = jit.create_jit_dylib("archive_generator_path")
                generator = jd.add_generator(orc.generator_for_static_library(str(archive_path)))

                symbol = jit.lookup(jd, "compiled_add")
                fn = ctypes.CFUNCTYPE(ctypes.c_int64, ctypes.c_int64, ctypes.c_int64)(symbol.address)

                self.assertIsInstance(generator, orc.StaticLibraryDefinitionGenerator)
                self.assertEqual(fn(30, 12), 42)
            finally:
                jit.close()

    def test_static_library_generator_bytes_can_be_removed_before_lookup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _archive_path, archive_bytes = _build_archive(Path(tmp))

            jit = orc.LLJITBuilder().create()
            try:
                jd = jit.create_jit_dylib("archive_generator_bytes_removed")
                generator = jd.add_generator(
                    orc.generator_for_static_library(archive_bytes, archive_name="libcompiled_add.a")
                )

                generator.remove()

                self.assertTrue(generator.closed)
                with self.assertRaises(SymbolNotFoundError):
                    jit.lookup(jd, "compiled_add")
            finally:
                jit.close()

    def test_object_transform_callback_can_observe_and_return_object_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _object_path, object_bytes = _build_object(Path(tmp))
            calls: list[tuple[str, int]] = []

            def transform(name: str, data: bytes) -> bytes:
                calls.append((name, len(data)))
                return data

            builder = orc.LLJITBuilder()
            builder.set_object_transform(transform)
            jit = builder.create()
            try:
                jd = jit.create_jit_dylib("object_transform")
                jit.add_object_file(jd, object_bytes)

                symbol = jit.lookup(jd, "compiled_add")
                fn = ctypes.CFUNCTYPE(ctypes.c_int64, ctypes.c_int64, ctypes.c_int64)(symbol.address)
                self.assertEqual(fn(20, 22), 42)
                self.assertTrue(calls)
                self.assertTrue(any(size == len(object_bytes) for _name, size in calls))
            finally:
                jit.close()

    def test_facade_link_static_library_path_materializes_member_on_lookup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            archive_path, _archive_bytes = _build_archive(Path(tmp))

            with lljit.LLJIT() as jit:
                lib = jit.create_library("facade_archive")
                lib.link_static_library(str(archive_path))
                fn = lib.function("compiled_add", ctypes.c_int64, [ctypes.c_int64, ctypes.c_int64])
                self.assertEqual(fn(21, 21), 42)


if __name__ == "__main__":
    unittest.main()
