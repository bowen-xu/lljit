from __future__ import annotations

import ctypes
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import lljit
from lljit import orc


LLVM_AS = Path("/opt/homebrew/opt/llvm/bin/llvm-as")
LLC = Path("/opt/homebrew/opt/llvm/bin/llc")

MATERIALIZE_IR = """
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
        raise unittest.SkipTest("llvm-as and llc are required for materialization integration tests")
    return Path(llvm_as), Path(llc)


def _write_ir(tmp_path: Path) -> Path:
    path = tmp_path / "compiled_add.ll"
    path.write_text(MATERIALIZE_IR)
    return path


def _build_bitcode(tmp_path: Path) -> bytes:
    llvm_as, _llc = _require_llvm_tools()
    ir_path = _write_ir(tmp_path)
    bitcode_path = tmp_path / "compiled_add.bc"
    subprocess.run([str(llvm_as), str(ir_path), "-o", str(bitcode_path)], check=True)
    return bitcode_path.read_bytes()


def _build_object(tmp_path: Path) -> tuple[Path, bytes]:
    llvm_as, llc = _require_llvm_tools()
    ir_path = _write_ir(tmp_path)
    bitcode_path = tmp_path / "compiled_add.bc"
    object_path = tmp_path / "compiled_add.o"
    subprocess.run([str(llvm_as), str(ir_path), "-o", str(bitcode_path)], check=True)
    subprocess.run([str(llc), "-filetype=obj", str(bitcode_path), "-o", str(object_path)], check=True)
    return object_path, object_path.read_bytes()


class MaterializationIntegrationTests(unittest.TestCase):
    def test_facade_add_bitcode_materializes_function(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bitcode = _build_bitcode(Path(tmp))

        with lljit.LLJIT() as jit:
            lib = jit.create_library("bitcode")
            lib.add_bitcode(bitcode)
            fn = lib.function("compiled_add", ctypes.c_int64, [ctypes.c_int64, ctypes.c_int64])
            self.assertEqual(fn(19, 23), 42)

    def test_facade_add_object_file_materializes_function(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            object_path, _object_bytes = _build_object(Path(tmp))

            with lljit.LLJIT() as jit:
                lib = jit.create_library("object_file")
                lib.add_object_file(str(object_path))
                fn = lib.function("compiled_add", ctypes.c_int64, [ctypes.c_int64, ctypes.c_int64])
                self.assertEqual(fn(40, 2), 42)

    def test_facade_add_object_bytes_materializes_function(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _object_path, object_bytes = _build_object(Path(tmp))

        with lljit.LLJIT() as jit:
            lib = jit.create_library("object_bytes")
            lib.add_object(object_bytes)
            fn = lib.function("compiled_add", ctypes.c_int64, [ctypes.c_int64, ctypes.c_int64])
            self.assertEqual(fn(1, 41), 42)

    def test_orc_parse_bitcode_add_module_materializes_function(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bitcode = _build_bitcode(Path(tmp))

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("orc_bitcode")
            module = orc.parse_bitcode(orc.ThreadSafeContext(), bitcode, source_name="compiled_add.bc")
            tracker = jit.add_ir_module(jd, module)
            symbol = jit.lookup(jd, "compiled_add")
            fn_type = ctypes.CFUNCTYPE(ctypes.c_int64, ctypes.c_int64, ctypes.c_int64)
            fn = fn_type(symbol.address)

            self.assertEqual(fn(21, 21), 42)
            self.assertFalse(tracker.closed)
            self.assertTrue(module.consumed)
        finally:
            jit.close()

    def test_lllazyjit_add_lazy_bitcode_materializes_function(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bitcode = _build_bitcode(Path(tmp))

        jit = orc.LLLazyJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lazy_bitcode")
            jit.add_lazy_bitcode(jd, bitcode, source_name="compiled_add.bc")

            symbol = jit.lookup(jd, "compiled_add")
            fn_type = ctypes.CFUNCTYPE(ctypes.c_int64, ctypes.c_int64, ctypes.c_int64)
            fn = fn_type(symbol.address)

            self.assertEqual(fn(20, 22), 42)
        finally:
            jit.close()


if __name__ == "__main__":
    unittest.main()
