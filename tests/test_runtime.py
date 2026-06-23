from __future__ import annotations

import ctypes
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import lljit
from lljit import diagnostics
from lljit import runtime


LLVM_AS = Path("/opt/homebrew/opt/llvm/bin/llvm-as")
LLC = Path("/opt/homebrew/opt/llvm/bin/llc")

OBJECT_IR = """
define i64 @runtime_exported_answer() {
entry:
  ret i64 42
}
"""


def _require_llvm_tools() -> tuple[Path, Path]:
    llvm_as = LLVM_AS if LLVM_AS.exists() else shutil.which("llvm-as")
    llc = LLC if LLC.exists() else shutil.which("llc")
    if llvm_as is None or llc is None:
        raise unittest.SkipTest("llvm-as and llc are required for runtime object-symbol tests")
    return Path(llvm_as), Path(llc)


def _build_object(tmp_path: Path) -> tuple[Path, bytes]:
    llvm_as, llc = _require_llvm_tools()
    ir_path = tmp_path / "runtime_symbols.ll"
    bitcode_path = tmp_path / "runtime_symbols.bc"
    object_path = tmp_path / "runtime_symbols.o"
    ir_path.write_text(OBJECT_IR)
    subprocess.run([str(llvm_as), str(ir_path), "-o", str(bitcode_path)], check=True)
    subprocess.run([str(llc), "-filetype=obj", str(bitcode_path), "-o", str(object_path)], check=True)
    return object_path, object_path.read_bytes()


class RuntimeTests(unittest.TestCase):
    def test_runtime_helpers_are_available_from_top_level_package(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        answer = callback_type(lambda: 42)

        callback_address = lljit.address_of_ctypes_function(answer)
        native_abi_address = lljit.address_of_symbol(
            "lljit_native_abi_version",
            library_path=lljit.native_library_path(),
        )

        self.assertGreater(callback_address, 0)
        self.assertIsNotNone(native_abi_address)
        self.assertGreater(native_abi_address, 0)
        self.assertIsNone(
            lljit.address_of_symbol(
                "lljit_symbol_that_should_not_exist",
                library_path=lljit.native_library_path(),
            )
        )
        self.assertTrue(callable(lljit.attach_symbols))
        self.assertTrue(callable(lljit.load_dynamic_library))
        self.assertTrue(callable(lljit.attach_dynamic_library))

    def test_attach_symbols_report_and_callback_call(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)

        @callback_type
        def answer() -> int:
            return 42

        ir = """
        declare i64 @host_answer()

        define i64 @call_host_answer() {
        entry:
          %result = call i64 @host_answer()
          ret i64 %result
        }
        """

        with lljit.LLJIT() as jit:
            report = runtime.attach_symbols(
                jit,
                {"host_answer": runtime.address_of_ctypes_function(answer)},
                required=["host_answer"],
            )
            self.assertTrue(report.ok)
            self.assertEqual(report.to_dict()["missing"], [])
            self.assertIn("ok", report.format())

            jit.add_ir("runtime_symbols", ir)
            entry = jit.entry_function("call_host_answer", lljit.EntrySignature.i64_0())
            self.assertEqual(entry.call_or_raise(), 42)

    def test_runtime_spec_from_symbols(self) -> None:
        spec = runtime.RuntimeSpec.from_symbols(
            "demo",
            required=["personality"],
            optional=["version"],
            personality=["personality"],
            throw=["throw"],
            catch=["catch"],
            version=["runtime_version"],
        )

        self.assertEqual(spec.name, "demo")
        self.assertEqual(spec.required_symbols, ["personality"])
        self.assertEqual(spec.optional_symbols, ["version"])
        self.assertEqual(spec.personality_symbols, ["personality"])
        self.assertEqual(spec.throw_symbols, ["throw"])
        self.assertEqual(spec.catch_symbols, ["catch"])
        self.assertEqual(spec.version_symbols, ["runtime_version"])

    def test_check_object_symbols_reports_runtime_spec_coverage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            object_path, object_bytes = _build_object(Path(tmp))
            spec = runtime.RuntimeSpec.from_symbols(
                "object-runtime",
                required=["runtime_exported_answer"],
                optional=["runtime_optional_missing"],
            )

            by_file = runtime.check_object_symbols(object_path, spec=spec)
            by_bytes = runtime.check_object_symbols(object_bytes, spec=spec)

        self.assertTrue(by_file.ok)
        self.assertEqual(by_file.library, "object-runtime")
        self.assertIn("runtime_exported_answer", by_file.found)
        self.assertEqual(by_file.missing, [])
        self.assertEqual(by_bytes.found, by_file.found)

    def test_check_object_symbols_reports_missing_required_symbols(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            object_path, _object_bytes = _build_object(Path(tmp))

            report = runtime.check_object_symbols(
                object_path,
                required=["runtime_exported_answer", "runtime_required_missing"],
                library="object-runtime",
            )

        self.assertFalse(report.ok)
        self.assertEqual(report.library, "object-runtime")
        self.assertIn("runtime_exported_answer", report.found)
        self.assertEqual(report.missing, ["runtime_required_missing"])
        self.assertIn("runtime_required_missing", report.format())

    def test_check_dynamic_library_symbols_reports_exported_symbols(self) -> None:
        spec = runtime.RuntimeSpec.from_symbols(
            "native-runtime",
            required=["lljit_native_abi_version"],
            optional=["lljit_symbol_that_should_not_exist"],
        )

        report = runtime.check_dynamic_library_symbols(lljit.native_library_path(), spec=spec)

        self.assertTrue(report.ok)
        self.assertTrue(report.loadable)
        self.assertEqual(report.missing_symbols, [])
        self.assertIn("lljit_native_abi_version", report.found_symbols)
        self.assertNotIn("lljit_symbol_that_should_not_exist", report.found_symbols)
        self.assertIn("ok", report.format())
        self.assertIs(lljit.RuntimeLibraryReport, runtime.RuntimeLibraryReport)
        self.assertTrue(callable(lljit.check_dynamic_library_symbols))

    def test_diagnostics_check_runtime_library_reports_required_symbols(self) -> None:
        report = diagnostics.check_runtime_library(
            lljit.native_library_path(),
            ["lljit_native_abi_version", "lljit_symbol_that_should_not_exist"],
        )

        self.assertFalse(report.ok)
        self.assertTrue(report.loadable)
        self.assertIn("lljit_native_abi_version", report.found_symbols)
        self.assertEqual(report.missing_symbols, ["lljit_symbol_that_should_not_exist"])
        self.assertTrue(callable(lljit.check_runtime_library))

    def test_runtime_library_require_symbols_reports_missing_without_jit(self) -> None:
        library = runtime.load_dynamic_library(
            str(lljit.native_library_path()),
            spec=runtime.RuntimeSpec.from_symbols(
                "native-runtime",
                required=["lljit_symbol_that_should_not_exist"],
            ),
        )

        report = library.check_symbols()

        self.assertFalse(report.ok)
        self.assertTrue(report.loadable)
        self.assertEqual(report.missing_symbols, ["lljit_symbol_that_should_not_exist"])
        with self.assertRaises(lljit.SymbolNotFoundError):
            library.require_symbols()

    def test_runtime_library_require_symbols_uses_jit_visibility_report(self) -> None:
        library = runtime.load_dynamic_library(
            str(lljit.native_library_path()),
            spec=runtime.RuntimeSpec.from_symbols(
                "jit-runtime",
                required=["runtime_required_visible"],
            ),
        )

        with lljit.LLJIT() as jit:
            jit.add_symbols({"runtime_required_visible": 0x77})
            library.require_symbols(jit)

    def test_runtime_library_require_symbols_reports_missing_in_jit(self) -> None:
        library = runtime.load_dynamic_library(
            str(lljit.native_library_path()),
            spec=runtime.RuntimeSpec.from_symbols(
                "jit-runtime",
                required=["runtime_required_missing_in_jit"],
            ),
        )

        with lljit.LLJIT() as jit:
            with self.assertRaises(lljit.SymbolNotFoundError) as cm:
                library.require_symbols(jit)

        self.assertIn("runtime_required_missing_in_jit", str(cm.exception))

    def test_check_dynamic_library_symbols_reports_load_errors(self) -> None:
        missing_path = "/path/to/lljit/runtime/that/does/not/exist.dylib"

        report = runtime.check_dynamic_library_symbols(
            missing_path,
            required=["required_symbol"],
        )

        self.assertFalse(report.ok)
        self.assertFalse(report.loadable)
        self.assertEqual(report.missing_symbols, ["required_symbol"])
        self.assertIsNotNone(report.error)
        self.assertIn("load failed", report.format())
        library = runtime.load_dynamic_library(
            missing_path,
            spec=runtime.RuntimeSpec.from_symbols("missing-runtime", required=["required_symbol"]),
        )
        with self.assertRaises(lljit.LLVMError):
            library.require_symbols()


if __name__ == "__main__":
    unittest.main()
