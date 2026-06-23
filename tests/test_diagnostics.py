from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import lljit
from lljit import diagnostics
from lljit import orc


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


def _expected_target_from_triple(triple: str) -> str | None:
    normalized = triple.lower()
    if normalized.startswith(("arm64", "aarch64")):
        return "aarch64"
    if normalized.startswith(("x86_64", "i386", "i686")):
        return "x86"
    if normalized.startswith("riscv"):
        return "riscv"
    if normalized.startswith("wasm"):
        return "wasm"
    return None


class DiagnosticsTests(unittest.TestCase):
    def test_build_info_reports_loaded_native_library(self) -> None:
        info = diagnostics.build_info()

        self.assertIsInstance(info, lljit.BuildInfo)
        self.assertEqual(info.native_library_path, diagnostics.native_library_path())
        self.assertTrue(Path(info.native_library_path).exists())
        self.assertEqual(info.llvm_version, diagnostics.llvm_version())
        self.assertEqual(info.lljit_version, diagnostics.native_package_version())
        self.assertGreaterEqual(info.native_abi_version, 1)
        self.assertEqual(info.llvm_config_path, diagnostics.llvm_config_path())
        if info.llvm_config_path is not None:
            self.assertTrue(Path(info.llvm_config_path).exists())
        self.assertEqual(info.build_type, diagnostics.native_build_type())
        self.assertIsNotNone(info.build_type)
        self.assertEqual(info.compiler_id, diagnostics.native_compiler_id())
        self.assertIsNotNone(info.compiler_id)
        self.assertEqual(info.compiler_version, diagnostics.native_compiler_version())
        self.assertIsNotNone(info.compiler_version)
        self.assertEqual(info.to_dict()["native_library_path"], info.native_library_path)
        self.assertEqual(info.to_dict()["compiler_id"], info.compiler_id)
        self.assertTrue(callable(lljit.build_info))
        self.assertTrue(callable(lljit.llvm_config_path))
        self.assertTrue(callable(lljit.native_build_type))
        self.assertTrue(callable(lljit.native_compiler_id))
        self.assertTrue(callable(lljit.native_compiler_version))
        self.assertTrue(callable(lljit.native_library_path))

    def test_host_target_info_reports_target_machine_details(self) -> None:
        info = diagnostics.host_target_info()

        self.assertEqual(info.triple, diagnostics.default_triple())
        self.assertTrue(info.cpu or info.object_format != "unknown")
        self.assertTrue(info.data_layout)
        self.assertIn(info.object_format, {"mach-o", "elf", "coff", "wasm", "unknown"})
        self.assertEqual(info.llvm_version, diagnostics.llvm_version())
        self.assertEqual(info.to_dict()["data_layout"], info.data_layout)
        self.assertIs(lljit.host_target_info, diagnostics.host_target_info)

    def test_supported_targets_reports_registered_llvm_targets(self) -> None:
        targets = diagnostics.supported_targets()

        self.assertTrue(targets)
        self.assertEqual(targets, sorted(set(targets)))
        expected = _expected_target_from_triple(diagnostics.default_triple())
        if expected is not None:
            self.assertIn(expected, targets)
        self.assertIs(lljit.supported_targets, diagnostics.supported_targets)

    def test_list_libraries_reports_facade_library_state(self) -> None:
        with lljit.LLJIT() as jit:
            active = jit.create_library("diagnostic_active")
            closed = jit.create_library("diagnostic_closed")
            closed.unload()

            reports = diagnostics.list_libraries(jit)

        by_name = {report.name: report for report in reports}
        self.assertIn(active.name, by_name)
        self.assertIn("diagnostic_closed", by_name)
        self.assertFalse(by_name[active.name].closed)
        self.assertTrue(by_name["diagnostic_closed"].closed)
        self.assertIsNone(by_name[active.name].symbol_count)
        self.assertEqual(by_name[active.name].to_dict()["name"], active.name)
        self.assertIs(lljit.LibraryInfo, diagnostics.LibraryInfo)
        self.assertTrue(callable(lljit.list_libraries))

    def test_list_registered_symbols_reports_facade_absolute_symbols(self) -> None:
        with lljit.LLJIT() as jit:
            library = jit.create_library("registered_facade")
            library.add_symbol("registered_exported", 0x1010)
            library.add_symbol("registered_hidden", 0x2020, exported=False)

            reports = diagnostics.list_registered_symbols(jit)

        by_name = {report.name: report for report in reports}
        self.assertEqual(by_name["registered_exported"].address, 0x1010)
        self.assertEqual(by_name["registered_exported"].library, "registered_facade")
        self.assertTrue(by_name["registered_exported"].exported)
        self.assertFalse(by_name["registered_hidden"].exported)
        self.assertEqual(by_name["registered_exported"].source, "absolute")
        self.assertEqual(by_name["registered_exported"].to_dict()["name"], "registered_exported")
        self.assertIs(lljit.RegisteredSymbolInfo, diagnostics.RegisteredSymbolInfo)
        self.assertTrue(callable(lljit.list_registered_symbols))

    def test_list_registered_symbols_reports_low_level_absolute_symbols(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("registered_orc")
            tracker = jd.define_absolute_symbol("registered_orc_value", 0x3030)
            jd.define_absolute_symbols(
                {
                    "registered_orc_hidden": orc.JITEvaluatedSymbol(
                        0x4040,
                        orc.JITSymbolFlags(exported=False, callable=True, absolute=True),
                    )
                }
            )

            reports = diagnostics.list_registered_symbols(jit)
            by_name = {report.name: report for report in reports}
            self.assertEqual(by_name["registered_orc_value"].address, 0x3030)
            self.assertEqual(by_name["registered_orc_value"].library, "registered_orc")
            self.assertTrue(by_name["registered_orc_value"].exported)
            self.assertFalse(by_name["registered_orc_hidden"].exported)

            tracker.remove()
            reports_after_remove = diagnostics.list_registered_symbols(jit)
            names_after_remove = {report.name for report in reports_after_remove}
            self.assertNotIn("registered_orc_value", names_after_remove)
            self.assertIn("registered_orc_hidden", names_after_remove)
        finally:
            jit.close()

    def test_explain_lookup_failure_reports_missing_symbols_and_dumps(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lookup_explain")
            jd.define_absolute_symbol("present_lookup_symbol", 0x1234)

            report = diagnostics.explain_lookup_failure(
                jit,
                jd,
                ["present_lookup_symbol", "missing_lookup_symbol"],
            )

            self.assertFalse(report.ok)
            self.assertEqual(report.requested, ("present_lookup_symbol", "missing_lookup_symbol"))
            self.assertEqual(report.found, ("present_lookup_symbol",))
            self.assertEqual(report.missing, ("missing_lookup_symbol",))
            self.assertEqual(report.searched_jitdylibs, ("lookup_explain",))
            self.assertIsNone(report.lookup_error)
            self.assertIn("lookup_explain", report.session_dump)
            self.assertIn("present_lookup_symbol", report.jitdylib_dumps["lookup_explain"])
            self.assertIn("missing=missing_lookup_symbol", report.format_summary())
            self.assertIn("similar=", report.format_summary())
            self.assertIn("runtime=", report.format_summary())
            self.assertEqual(report.format(), report.format_summary())
            self.assertEqual(
                report.to_dict()["missing"],
                ["missing_lookup_symbol"],
            )
            self.assertTrue(callable(lljit.explain_lookup_failure))
            self.assertIs(lljit.LookupFailureReport, diagnostics.LookupFailureReport)
        finally:
            jit.close()

    def test_explain_lookup_failure_supports_stable_facade_libraries(self) -> None:
        with lljit.LLJIT() as jit:
            library = jit.create_library("facade_lookup_explain")
            library.add_symbol("facade_present_symbol", 0x4321)

            report = diagnostics.explain_lookup_failure(
                jit,
                ["facade_present_symbol", "facade_missing_symbol"],
                library=library,
            )

        self.assertFalse(report.ok)
        self.assertEqual(report.requested, ("facade_present_symbol", "facade_missing_symbol"))
        self.assertEqual(report.found, ("facade_present_symbol",))
        self.assertEqual(report.missing, ("facade_missing_symbol",))
        self.assertEqual(report.searched_jitdylibs, ("facade_lookup_explain",))
        self.assertIsNone(report.lookup_error)
        self.assertEqual(report.session_dump, "")
        self.assertEqual(report.jitdylib_dumps, {})
        self.assertIn("searched=facade_lookup_explain", report.format_summary())

    def test_explain_lookup_failure_reports_runtime_symbol_candidates(self) -> None:
        with lljit.LLJIT() as jit:
            library = jit.create_library("lookup_runtime_candidates")

            report = diagnostics.explain_lookup_failure(
                jit,
                ["__gxx_personality_v0", "ordinary_missing_symbol"],
                library=library,
            )

        self.assertEqual(report.missing, ("__gxx_personality_v0", "ordinary_missing_symbol"))
        self.assertEqual(report.missing_runtime_candidates, ("__gxx_personality_v0",))
        self.assertEqual(report.to_dict()["missing_runtime_candidates"], ["__gxx_personality_v0"])
        self.assertIn("runtime=__gxx_personality_v0", report.format_summary())

    def test_explain_lookup_failure_reports_similar_registered_symbols(self) -> None:
        with lljit.LLJIT() as jit:
            library = jit.create_library("lookup_similar")
            library.add_symbol("runtime_personality_v0", 0x5151)

            report = diagnostics.explain_lookup_failure(
                jit,
                ["runtime_personalty_v0"],
                library=library,
            )

        self.assertFalse(report.ok)
        self.assertEqual(report.missing, ("runtime_personalty_v0",))
        self.assertEqual(report.available_similar_symbols, ("runtime_personality_v0",))
        self.assertEqual(report.to_dict()["available_similar_symbols"], ["runtime_personality_v0"])
        self.assertIn("similar=runtime_personality_v0", report.format_summary())

    def test_explain_lookup_failure_reports_low_level_similar_registered_symbols(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lookup_similar_orc")
            jd.define_absolute_symbol("orc_runtime_personality_v0", 0x6161)

            report = diagnostics.explain_lookup_failure(
                jit,
                jd,
                ["orc_runtime_personalty_v0"],
            )

            self.assertEqual(report.available_similar_symbols, ("orc_runtime_personality_v0",))
            self.assertIn("orc_runtime_personality_v0", report.format_summary())
        finally:
            jit.close()

    def test_check_required_symbols_reports_facade_missing_symbols(self) -> None:
        with lljit.LLJIT() as jit:
            library = jit.create_library("required_facade")
            library.add_symbol("required_present_symbol", 0x55)

            report = diagnostics.check_required_symbols(
                jit,
                ["required_present_symbol", "required_missing_symbol"],
                library=library,
            )

        self.assertIsInstance(report, lljit.SymbolCheckReport)
        self.assertFalse(report.ok)
        self.assertEqual(report.found, {"required_present_symbol": 0x55})
        self.assertEqual(report.missing, ["required_missing_symbol"])
        self.assertEqual(report.library, "required_facade")
        self.assertIn("required_missing_symbol", report.format())
        self.assertTrue(callable(lljit.check_required_symbols))

    def test_check_required_symbols_supports_low_level_orc_lookup(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("required_orc")
            jd.define_absolute_symbol("required_orc_present", 0x66)

            report = diagnostics.check_required_symbols(
                jit,
                ["required_orc_present", "required_orc_missing"],
                library=jd,
            )

            self.assertFalse(report.ok)
            self.assertEqual(report.found["required_orc_present"], 0x66)
            self.assertEqual(report.missing, ["required_orc_missing"])
            self.assertEqual(report.library, "required_orc")
            self.assertEqual(report.to_dict()["library"], "required_orc")
        finally:
            jit.close()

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

    def test_dump_helpers_accept_object_bytes_and_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            object_path, object_bytes = _build_object(Path(tmp), RELOCATION_IR, "call_external")

            file_symbols = diagnostics.dump_symbols(object_path)
            byte_symbols = diagnostics.dump_symbols(object_bytes)
            file_sections = diagnostics.dump_sections(object_path)
            byte_sections = diagnostics.dump_sections(object_bytes)
            file_relocations = diagnostics.dump_relocations(object_path)
            byte_relocations = diagnostics.dump_relocations(object_bytes)

        self.assertEqual([symbol.name for symbol in byte_symbols], [symbol.name for symbol in file_symbols])
        self.assertEqual([section.name for section in byte_sections], [section.name for section in file_sections])
        self.assertEqual(
            [relocation.symbol for relocation in byte_relocations],
            [relocation.symbol for relocation in file_relocations],
        )
        self.assertTrue(any(symbol.name.endswith("call_external") for symbol in byte_symbols))
        self.assertTrue(byte_sections)
        self.assertTrue(any(relocation.symbol.endswith("external_value") for relocation in byte_relocations))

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
        self.assertTrue(report.nested_jit_landingpad_caught)
        self.assertEqual(report.nested_return_value, 84)
        self.assertIsNone(report.nested_error)
        self.assertTrue(report.cleanup_ran)
        self.assertGreaterEqual(report.cleanup_count, 1)
        self.assertTrue(report.cleanup_resume_caught_by_safe_entry)
        self.assertIsNotNone(report.cleanup_error)
        self.assertTrue(report.rethrow_caught_by_safe_entry)
        self.assertTrue(report.rethrow_cleanup_ran)
        self.assertGreaterEqual(report.rethrow_cleanup_count, 1)
        self.assertIsNotNone(report.rethrow_error)
        self.assertEqual(report.return_value, 42)
        self.assertIn("nested=True", report.format_summary())
        self.assertIn("cleanup=True", report.format_summary())
        self.assertIn("rethrow=True", report.format_summary())
        self.assertEqual(report.format(), report.format_summary())
        self.assertIs(report.to_dict()["ok"], True)
        self.assertIs(report.to_dict()["nested_jit_landingpad_caught"], True)

    def test_explain_eh_capabilities_returns_validated_report_when_supported(self) -> None:
        report = diagnostics.explain_eh_capabilities()
        if not report.ok:
            raise unittest.SkipTest(report.probe.error or report.probe.message)

        self.assertTrue(report.validated_capabilities.supports_native_throw_through_jit)
        self.assertTrue(report.validated_capabilities.supports_eh_frame_registration)
        self.assertEqual(report.missing, ())
        self.assertTrue(report.to_dict()["validated_capabilities"]["supports_platform_unwind"])
        self.assertIn("missing=none", report.format_summary())
        self.assertEqual(report.format(), report.format_summary())
        self.assertTrue(report.require().supports_native_throw_through_jit)
        self.assertTrue(diagnostics.require_eh().supports_native_throw_through_jit)

    def test_explain_eh_capabilities_reports_non_jitlink_engine(self) -> None:
        with lljit.LLJIT(use_jitlink=False) as jit:
            report = diagnostics.explain_eh_capabilities(jit)

            self.assertFalse(report.ok)
            self.assertIsNone(report.validated_capabilities)
            self.assertIn("jitlink", report.missing)
            self.assertFalse(report.probe.jitlink_enabled)
            self.assertFalse(report.probe.safe_entry_caught_uncaught_exception)
            self.assertFalse(report.probe.nested_jit_landingpad_caught)
            self.assertFalse(report.probe.cleanup_resume_caught_by_safe_entry)
            self.assertFalse(report.probe.rethrow_caught_by_safe_entry)
            with self.assertRaisesRegex(lljit.LLVMError, "missing=jitlink"):
                report.require()
            with self.assertRaisesRegex(lljit.LLVMError, "missing=jitlink"):
                diagnostics.require_eh(jit)


if __name__ == "__main__":
    unittest.main()
