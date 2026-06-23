from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import lljit
from lljit import diagnostics


LLVM_AS = Path("/opt/homebrew/opt/llvm/bin/llvm-as")
LLC = Path("/opt/homebrew/opt/llvm/bin/llc")

OBJECT_IR = """
define i64 @compiled_add(i64 %a, i64 %b) {
entry:
  %sum = add i64 %a, %b
  ret i64 %sum
}
"""

RELOCATION_IR = """
declare i64 @external_value()

define i64 @call_external() {
entry:
  %value = call i64 @external_value()
  ret i64 %value
}
"""


def _require_llvm_tools() -> tuple[Path, Path]:
    llvm_as = LLVM_AS if LLVM_AS.exists() else shutil.which("llvm-as")
    llc = LLC if LLC.exists() else shutil.which("llc")
    if llvm_as is None or llc is None:
        raise unittest.SkipTest("llvm-as and llc are required for diagnostics integration tests")
    return Path(llvm_as), Path(llc)


def _build_object(tmp_path: Path, ir: str, stem: str) -> tuple[Path, bytes]:
    llvm_as, llc = _require_llvm_tools()
    ir_path = tmp_path / f"{stem}.ll"
    bitcode_path = tmp_path / f"{stem}.bc"
    object_path = tmp_path / f"{stem}.o"
    ir_path.write_text(ir)
    subprocess.run([str(llvm_as), str(ir_path), "-o", str(bitcode_path)], check=True)
    subprocess.run([str(llc), "-filetype=obj", str(bitcode_path), "-o", str(object_path)], check=True)
    return object_path, object_path.read_bytes()


class DiagnosticsTests(unittest.TestCase):
    def test_inspect_object_file_reports_sections_and_symbols(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            object_path, _object_bytes = _build_object(Path(tmp), OBJECT_IR, "compiled_add")

            inspection = diagnostics.inspect_object_file(object_path)

        self.assertTrue(inspection.relocatable)
        self.assertTrue(inspection.sections)
        self.assertTrue(any(symbol.name.endswith("compiled_add") for symbol in inspection.symbols))
        self.assertIn("symbols=", inspection.format_summary())

    def test_inspect_object_bytes_matches_file_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            object_path, object_bytes = _build_object(Path(tmp), OBJECT_IR, "compiled_add")

            by_file = lljit.inspect_object_file(object_path)
            by_bytes = lljit.inspect_object(object_bytes)

        self.assertEqual(by_bytes.format, by_file.format)
        self.assertEqual(by_bytes.arch, by_file.arch)
        self.assertTrue(any(symbol.name.endswith("compiled_add") for symbol in by_bytes.symbols))
        self.assertIs(by_bytes.to_dict()["relocatable"], True)

    def test_inspect_object_reports_relocations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            object_path, _object_bytes = _build_object(Path(tmp), RELOCATION_IR, "call_external")

            inspection = diagnostics.inspect_object_file(object_path)

        self.assertTrue(inspection.relocations)
        self.assertTrue(any(relocation.symbol.endswith("external_value") for relocation in inspection.relocations))

    def test_probe_eh_reports_jit_landingpad_catch_when_supported(self) -> None:
        report = diagnostics.probe_eh()
        if not report.ok:
            raise unittest.SkipTest(report.error or report.message)

        self.assertTrue(report.jitlink_enabled)
        self.assertTrue(report.jit_landingpad_caught)
        self.assertTrue(report.safe_entry_ok)
        self.assertFalse(report.safe_entry_uncaught_exception)
        self.assertTrue(report.safe_entry_caught_uncaught_exception)
        self.assertIsNotNone(report.uncaught_error)
        self.assertTrue(report.cleanup_ran)
        self.assertGreaterEqual(report.cleanup_count, 1)
        self.assertTrue(report.cleanup_resume_caught_by_safe_entry)
        self.assertIsNotNone(report.cleanup_error)
        self.assertTrue(report.rethrow_caught_by_safe_entry)
        self.assertTrue(report.rethrow_cleanup_ran)
        self.assertGreaterEqual(report.rethrow_cleanup_count, 1)
        self.assertIsNotNone(report.rethrow_error)
        self.assertEqual(report.return_value, 42)
        self.assertIn("cleanup=True", report.format_summary())
        self.assertIn("rethrow=True", report.format_summary())
        self.assertIs(report.to_dict()["ok"], True)

    def test_explain_eh_capabilities_returns_validated_report_when_supported(self) -> None:
        report = diagnostics.explain_eh_capabilities()
        if not report.ok:
            raise unittest.SkipTest(report.probe.error or report.probe.message)

        self.assertTrue(report.validated_capabilities.supports_native_throw_through_jit)
        self.assertTrue(report.validated_capabilities.supports_eh_frame_registration)
        self.assertEqual(report.missing, ())
        self.assertTrue(report.to_dict()["validated_capabilities"]["supports_platform_unwind"])
        self.assertIn("missing=none", report.format_summary())
        self.assertTrue(diagnostics.require_eh().supports_native_throw_through_jit)

    def test_explain_eh_capabilities_reports_non_jitlink_engine(self) -> None:
        with lljit.LLJIT(use_jitlink=False) as jit:
            report = diagnostics.explain_eh_capabilities(jit)

            self.assertFalse(report.ok)
            self.assertIsNone(report.validated_capabilities)
            self.assertIn("jitlink", report.missing)
            self.assertFalse(report.probe.jitlink_enabled)
            self.assertFalse(report.probe.safe_entry_caught_uncaught_exception)
            self.assertFalse(report.probe.cleanup_resume_caught_by_safe_entry)
            self.assertFalse(report.probe.rethrow_caught_by_safe_entry)
            with self.assertRaises(lljit.LLVMError):
                diagnostics.require_eh(jit)


if __name__ == "__main__":
    unittest.main()
