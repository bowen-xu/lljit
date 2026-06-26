from __future__ import annotations

import re
import hashlib
import tempfile
import types
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

import lljit
from lljit import backend


CONSTANT_FOLD_IR = """
define i64 @fold_constants() {
entry:
  %value = add i64 40, 2
  ret i64 %value
}
"""

DEPENDENCY_IR = """
define i64 @dependency_answer() {
entry:
  ret i64 42
}
"""

SUPPORT_ALLOC_IR = """
declare ptr @cy_alloc(i64, i64)
declare void @cy_dealloc(ptr)

define i64 @call_support_alloc() {
entry:
  %ptr = call ptr @cy_alloc(i64 8, i64 1)
  call void @cy_dealloc(ptr %ptr)
  ret i64 42
}
"""

USER_IR = """
declare i64 @dependency_answer()

define i64 @call_dependency_answer() {
entry:
  %answer = call i64 @dependency_answer()
  ret i64 %answer
}
"""

MAIN_IR = """
define i64 @main() {
entry:
  ret i64 42
}
"""


class RecordingProfiler:
    def __init__(self) -> None:
        self.stages: list[tuple[str, dict]] = []
        self.events: list[tuple[str, dict]] = []

    @contextmanager
    def stage(self, name: str, **meta):
        self.stages.append((name, meta))
        yield

    def event(self, name: str, **meta) -> None:
        self.events.append((name, meta))


class BackendTests(unittest.TestCase):
    def test_verify_ir_accepts_valid_ir(self) -> None:
        verified = lljit.verify_ir(CONSTANT_FOLD_IR, module_name="verify_constant_fold")

        self.assertIn("define i64 @fold_constants()", verified)

    def test_verify_ir_reports_parse_errors(self) -> None:
        with self.assertRaises(RuntimeError):
            lljit.verify_ir("not llvm ir", module_name="bad_verify")

    def test_optimize_ir_o0_preserves_input_text(self) -> None:
        self.assertEqual(lljit.optimize_ir(CONSTANT_FOLD_IR, opt_level=0), CONSTANT_FOLD_IR)

    def test_optimize_ir_runs_native_pass_pipeline(self) -> None:
        optimized = lljit.optimize_ir(CONSTANT_FOLD_IR, opt_level=2, module_name="constant_fold")

        self.assertIn("ret i64 42", optimized)
        self.assertNotIn(" add i64 ", optimized)

    def test_optimize_ir_rejects_invalid_level(self) -> None:
        with self.assertRaises(ValueError):
            lljit.optimize_ir(CONSTANT_FOLD_IR, opt_level=4)

    def test_optimize_ir_reports_parse_errors(self) -> None:
        with self.assertRaises(RuntimeError):
            lljit.optimize_ir("not llvm ir", opt_level=2)

    def test_link_ir_modules_resolves_cross_module_calls(self) -> None:
        linked = lljit.link_ir_modules(USER_IR, [DEPENDENCY_IR], module_name="link_dependency")

        self.assertIn("define i64 @dependency_answer()", linked)
        self.assertIn("define i64 @call_dependency_answer()", linked)

    def test_link_ir_modules_can_optimize_linked_module(self) -> None:
        linked = lljit.link_ir_modules(USER_IR, [DEPENDENCY_IR], opt_level=2, module_name="link_opt")

        self.assertIn("ret i64 42", linked)
        self.assertNotIn("call i64 @dependency_answer", linked)

    def test_link_ir_modules_reports_bad_dependency(self) -> None:
        with self.assertRaises(RuntimeError):
            lljit.link_ir_modules(USER_IR, ["not llvm ir"], module_name="bad_dependency")

    def test_emit_object_returns_inspectable_relocatable_object(self) -> None:
        object_bytes = lljit.emit_object(CONSTANT_FOLD_IR, opt_level=2, module_name="emit_object")

        inspection = lljit.inspect_object(object_bytes)
        self.assertTrue(inspection.relocatable)
        self.assertTrue(any(symbol.name.endswith("fold_constants") for symbol in inspection.symbols))

    def test_emit_object_file_writes_inspectable_object(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            object_path = Path(tmp) / "fold_constants.o"

            lljit.emit_object_file(CONSTANT_FOLD_IR, object_path, opt_level=2, module_name="emit_object_file")
            inspection = lljit.inspect_object_file(object_path)

        self.assertTrue(inspection.relocatable)
        self.assertTrue(any(symbol.name.endswith("fold_constants") for symbol in inspection.symbols))

    def test_emit_object_reports_parse_errors(self) -> None:
        with self.assertRaises(RuntimeError):
            lljit.emit_object("not llvm ir", opt_level=2)

    def test_cy_ir_builder_probe_uses_native_cpp_irbuilder(self) -> None:
        probe_ir = lljit.cy_ir_builder_probe()

        self.assertIn('source_filename = "cy_ir_builder_probe"', probe_ir)
        self.assertIn("define i64 @main()", probe_ir)
        self.assertIn("ret i64 42", probe_ir)

    def test_create_static_archive_writes_loadable_archive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            object_path = Path(tmp) / "dependency_answer.o"
            archive_path = Path(tmp) / "libdependency_answer.a"
            lljit.emit_object_file(DEPENDENCY_IR, object_path, opt_level=2, module_name="archive_member")

            archive_size = lljit.create_static_archive(archive_path, [object_path])

            self.assertGreater(archive_size, 0)
            self.assertTrue(archive_path.read_bytes().startswith(b"!<arch>\n"))
            with lljit.LLJIT() as jit:
                lib = jit.create_library("backend_archive")
                lib.link_static_library(str(archive_path))
                lib.add_ir(USER_IR)
                fn = lib.function("call_dependency_answer", int, [])
                self.assertEqual(fn(), 42)

    def test_create_static_archive_rejects_empty_input(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "at least one object"):
                lljit.create_static_archive(Path(tmp) / "empty.a", [])

    def test_executable_linker_capabilities_report_in_process_linker_state(self) -> None:
        report = lljit.executable_linker_capabilities()

        self.assertIsInstance(report, backend.CyExecutableLinkerReport)
        self.assertEqual(report.backend, "lljit")
        self.assertTrue(report.strict_no_external_linker)
        self.assertIn("lld_config_found", report.details)
        self.assertIn("lld_headers_found", report.details)
        self.assertIn("lld_link_libraries_found", report.details)
        self.assertIn("lld_root", report.details)
        self.assertIn("lld_library_dir", report.details)
        self.assertIn("macho_lld_linker_found", report.details)
        self.assertIn("darwin_arch", report.details)
        self.assertIn("macos_sysroot", report.details)
        self.assertIn("macos_min_version", report.details)
        self.assertEqual(report.details["cxx_standard_library"], "c++")
        self.assertIn("clang_rt_osx_library", report.details)
        self.assertIsInstance(report.details["lld_headers_found"], bool)
        self.assertIsInstance(report.details["macho_lld_linker_found"], bool)
        if report.available:
            self.assertEqual(report.missing, ())
            self.assertIn("in-process Mach-O executable linking is available", report.message)
        else:
            self.assertIn("link_executable", report.missing)
            self.assertIn("in_process_lld", report.missing)
            self.assertIn("external clang++/c++ linking is disabled", report.message)

    def test_link_executable_reports_native_failure_without_external_fallback(self) -> None:
        expected = (
            "cannot open main.o|undefined symbol"
            if lljit.executable_linker_capabilities().available
            else "in-process Mach-O LLD linker is unavailable|not compiled"
        )
        with self.assertRaisesRegex(RuntimeError, expected):
            lljit.link_executable("main.o", "program")

    def test_link_executable_uses_native_argument_validation(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "primary object path"):
            lljit.link_executable("", "program")

    def test_planned_executable_linker_args_are_available_without_lld(self) -> None:
        args = lljit.planned_executable_linker_args("main.o", "program", extra_objects=["dep.o"])

        self.assertEqual(args[0], "ld64.lld")
        self.assertIn("-arch", args)
        self.assertIn("-platform_version", args)
        self.assertIn("-syslibroot", args)
        self.assertIn("-o", args)
        self.assertIn("program", args)
        self.assertIn("main.o", args)
        self.assertIn("dep.o", args)
        self.assertIn("-lc++", args)
        self.assertIn("-lSystem", args)
        compiler_runtime = lljit.executable_linker_capabilities().details.get("clang_rt_osx_library")
        if compiler_runtime:
            self.assertIn(str(compiler_runtime), args)

    def test_shared_library_linker_capabilities_report_in_process_linker_state(self) -> None:
        report = lljit.shared_library_linker_capabilities()

        self.assertIsInstance(report, backend.CyExecutableLinkerReport)
        self.assertEqual(report.backend, "lljit")
        self.assertTrue(report.strict_no_external_linker)
        self.assertIn("lld_config_found", report.details)
        self.assertIn("lld_headers_found", report.details)
        self.assertIn("lld_link_libraries_found", report.details)
        self.assertIn("lld_root", report.details)
        self.assertIn("lld_library_dir", report.details)
        self.assertIn("macho_lld_linker_found", report.details)
        self.assertIn("darwin_arch", report.details)
        self.assertIn("macos_sysroot", report.details)
        self.assertIn("macos_min_version", report.details)
        self.assertEqual(report.details["cxx_standard_library"], "c++")
        self.assertIn("clang_rt_osx_library", report.details)
        self.assertIsInstance(report.details["lld_headers_found"], bool)
        self.assertIsInstance(report.details["macho_lld_linker_found"], bool)
        if report.available:
            self.assertEqual(report.missing, ())
            self.assertIn("in-process Mach-O shared-library linking is available", report.message)
        else:
            self.assertIn("link_shared_library", report.missing)
            self.assertIn("in_process_lld", report.missing)
            self.assertIn("external clang++/c++ linking is disabled", report.message)

    def test_link_shared_library_reports_native_failure_without_external_fallback(self) -> None:
        expected = (
            "cannot open main.o"
            if lljit.shared_library_linker_capabilities().available
            else "in-process Mach-O LLD linker is unavailable|not compiled"
        )
        with self.assertRaisesRegex(RuntimeError, expected):
            lljit.link_shared_library("main.o", "libmain.dylib")

    def test_link_shared_library_uses_native_argument_validation(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "primary object path"):
            lljit.link_shared_library("", "libmain.dylib")

    def test_planned_shared_library_linker_args_include_dylib_mode(self) -> None:
        args = lljit.planned_shared_library_linker_args("main.o", "libmain.dylib")

        self.assertIn("-dylib", args)
        self.assertIn("-install_name", args)
        install_name_index = args.index("-install_name")
        self.assertEqual(args[install_name_index + 1], "libmain.dylib")
        self.assertIn("-lc++", args)
        self.assertIn("-lSystem", args)

    def test_run_ir_executes_i64_main_through_cy_backend(self) -> None:
        if not lljit.cy_support_runtime_symbols():
            self.skipTest("lljit native library was not built with Cy support runtime")

        self.assertEqual(lljit.run_ir(MAIN_IR, opt_level=2, module_name="run_ir_main"), 42)

    def test_run_ir_emits_cy_profiler_stages(self) -> None:
        if not lljit.cy_support_runtime_symbols():
            self.skipTest("lljit native library was not built with Cy support runtime")

        profiler = RecordingProfiler()
        self.assertEqual(
            lljit.run_ir(MAIN_IR, opt_level=2, module_name="profiled_run_ir", profiler=profiler),
            42,
        )

        stage_names = [name for name, _meta in profiler.stages]
        self.assertEqual(
            stage_names,
            [
                "support.lljit.create_engine",
                "support.lljit.attach_runtime",
                "support.lljit.parse_verify_ir",
                "support.lljit.add_module",
                "support.lljit.lookup_entry",
                "support.lljit.run_entry",
                "support.lljit.destroy_engine",
            ],
        )
        self.assertIn(
            "support.lljit.runtime_symbols",
            [name for name, _meta in profiler.events],
        )

    def test_run_ir_verifies_ir_before_add_module(self) -> None:
        if not lljit.cy_support_runtime_symbols():
            self.skipTest("lljit native library was not built with Cy support runtime")

        profiler = RecordingProfiler()
        with self.assertRaisesRegex(RuntimeError, "expected top-level entity"):
            lljit.run_ir("not llvm ir", module_name="bad_run_ir", profiler=profiler)

        stage_names = [name for name, _meta in profiler.stages]
        self.assertIn("support.lljit.parse_verify_ir", stage_names)
        self.assertNotIn("support.lljit.add_module", stage_names)
        self.assertEqual(stage_names[-1], "support.lljit.destroy_engine")

    def test_run_ir_reports_missing_entry_symbol_and_destroys_engine(self) -> None:
        if not lljit.cy_support_runtime_symbols():
            self.skipTest("lljit native library was not built with Cy support runtime")

        profiler = RecordingProfiler()
        no_main_ir = """
define i64 @not_main() {
entry:
  ret i64 42
}
"""

        with self.assertRaisesRegex(lljit.SymbolNotFoundError, "_main"):
            lljit.run_ir(no_main_ir, module_name="missing_main_run_ir", profiler=profiler)

        stage_names = [name for name, _meta in profiler.stages]
        self.assertIn("support.lljit.add_module", stage_names)
        self.assertIn("support.lljit.lookup_entry", stage_names)
        self.assertNotIn("support.lljit.run_entry", stage_names)
        self.assertEqual(stage_names[-1], "support.lljit.destroy_engine")

    def test_probe_cy_eh_support_maps_diagnostics_report(self) -> None:
        diagnostics_report = types.SimpleNamespace(
            ok=True,
            message="validated",
            validated_capabilities=types.SimpleNamespace(
                jitlink_enabled=True,
                supports_eh_frame_registration=True,
                supports_platform_unwind=True,
            ),
            reported_capabilities=None,
            probe=types.SimpleNamespace(safe_entry_caught_uncaught_exception=True),
        )

        with mock.patch("lljit.diagnostics.explain_eh_capabilities", return_value=diagnostics_report):
            with mock.patch("lljit.backend.cy_support_runtime_symbols", return_value={"cy_throw": 1}):
                with mock.patch("lljit.backend.run_ir", return_value=42) as run_ir:
                    report = lljit.probe_cy_eh_support()

        self.assertIsInstance(report, backend.CyEHSupportReport)
        self.assertTrue(report.supported)
        self.assertTrue(report.jitlink)
        self.assertTrue(report.eh_frame_registration)
        self.assertTrue(report.platform_unwind)
        self.assertTrue(report.safe_entry)
        self.assertTrue(report.runtime_symbols)
        self.assertTrue(report.cy_runtime_eh)
        self.assertIn("validated", report.message)
        self.assertIn("Cy runtime EH validated", report.message)
        run_ir.assert_called_once()

    def test_probe_cy_eh_support_requires_cy_runtime_symbols(self) -> None:
        diagnostics_report = types.SimpleNamespace(
            ok=True,
            message="validated",
            validated_capabilities=types.SimpleNamespace(
                jitlink_enabled=True,
                supports_eh_frame_registration=True,
                supports_platform_unwind=True,
            ),
            reported_capabilities=None,
            probe=types.SimpleNamespace(safe_entry_caught_uncaught_exception=True),
        )

        with mock.patch("lljit.diagnostics.explain_eh_capabilities", return_value=diagnostics_report):
            with mock.patch("lljit.backend.cy_support_runtime_symbols", return_value={}):
                report = lljit.probe_cy_eh_support()

        self.assertFalse(report.supported)
        self.assertTrue(report.jitlink)
        self.assertFalse(report.runtime_symbols)
        self.assertFalse(report.cy_runtime_eh)
        self.assertIn("Cy support runtime symbols", report.message)

    def test_probe_cy_eh_support_reports_failures_as_compact_report(self) -> None:
        with mock.patch("lljit.diagnostics.explain_eh_capabilities", side_effect=RuntimeError("boom")):
            report = lljit.probe_cy_eh_support()

        self.assertFalse(report.supported)
        self.assertFalse(report.jitlink)
        self.assertFalse(report.safe_entry)
        self.assertIn("RuntimeError: boom", report.message)

    def test_cy_support_runtime_symbols_can_be_attached_and_called(self) -> None:
        symbols = lljit.cy_support_runtime_symbols()
        if not symbols:
            self.skipTest("lljit native library was not built with Cy support runtime")
        expected_symbols = {
            "cy_alloc",
            "cy_dealloc",
            "cy_list_create",
            "cy_list_free",
            "cy_dict_create",
            "cy_dict_free",
            "cy_set_create",
            "cy_set_free",
            "cy_make_vref",
            "cy_type_object_owned_result_alloc",
            "cy_type_object_owned_result_destroy",
            "cy_throw",
            "cy_begin_catch",
            "cy_end_catch",
            "cy_caught_exception_type_id",
            "__cy_personality_v0",
            "_print",
            "_int64_to_str",
            "_uint64_to_str",
            "_bool_to_str",
            "_str_to_str",
        }
        self.assertTrue(expected_symbols.issubset(symbols.keys()))

        with lljit.LLJIT(lljit.LLJITOptions(use_jitlink=True)) as jit:
            attached = lljit.attach_cy_support_runtime(jit)
            self.assertIn("cy_alloc", attached)
            jit.add_ir("support_alloc", SUPPORT_ALLOC_IR)
            entry = jit.entry_function("call_support_alloc", lljit.EntrySignature.i64_0())

            self.assertEqual(entry.call_or_raise(), 42)

    def test_cy_support_runtime_symbols_cover_public_support_abi(self) -> None:
        symbols = lljit.cy_support_runtime_symbols()
        if not symbols:
            self.skipTest("lljit native library was not built with Cy support runtime")

        support_dir = Path(__file__).resolve().parents[2] / "support"
        if not support_dir.exists():
            self.skipTest("cy-lang support runtime sources are not available")

        expected = set()
        declaration_re = re.compile(
            r"^\s*(?:const\s+)?(?:[A-Za-z_][\w:<>]*\s+|\*|\s)+([A-Za-z_]\w*)\s*\([^;]*\)\s*;"
        )
        for header_name in ("memory.hpp", "list.hpp", "hash_table.hpp", "vref.hpp"):
            for line in (support_dir / header_name).read_text(encoding="utf-8").splitlines():
                if line.strip().startswith("typedef "):
                    continue
                match = declaration_re.match(line)
                if match:
                    expected.add(match.group(1))

        expected.update(
            {
                "_print",
                "_time",
                "_int8_to_str",
                "_int16_to_str",
                "_int32_to_str",
                "_int64_to_str",
                "_uint8_to_str",
                "_uint16_to_str",
                "_uint32_to_str",
                "_uint64_to_str",
                "_float32_to_str",
                "_float64_to_str",
                "_bool_to_str",
                "_str_to_str",
                "cy_throw",
                "cy_rethrow",
                "cy_begin_catch",
                "cy_end_catch",
                "cy_caught_exception_type_id",
                "cy_caught_exception_message_ptr",
                "cy_caught_exception_message_len",
                "cy_caught_exception_payload",
                "__cy_personality_v0",
                "__cy_typeinfo_BaseException",
                "__cy_typeinfo_Exception",
                "__cy_typeinfo_ValueError",
                "__cy_typeinfo_StopIteration",
            }
        )

        missing = expected.difference(symbols)
        self.assertFalse(missing, f"missing Cy support runtime symbols: {sorted(missing)}")

    def test_cy_support_runtime_info_reports_sources_and_symbol_count(self) -> None:
        info = lljit.cy_support_runtime_info()
        symbols = lljit.cy_support_runtime_symbols()

        self.assertEqual(info.available, bool(symbols))
        self.assertEqual(info.symbol_count, len(symbols))
        if not symbols:
            self.assertEqual(info.sources, ())
            self.assertEqual(info.source_count, 0)
            self.assertEqual(info.source_hash, "")
            return
        self.assertEqual(info.source_count, len(info.sources))
        self.assertIn("support/memory.cpp", info.sources)
        self.assertIn("support/eh.cpp", info.sources)
        self.assertRegex(info.source_hash, r"^[0-9a-f]{64}$")
        self.assertEqual(info.source_hash, _expected_cy_support_runtime_source_hash(info.sources))

    def test_cy_support_runtime_archive_path_reports_package_built_archive(self) -> None:
        symbols = lljit.cy_support_runtime_symbols()
        archive_path = lljit.cy_support_runtime_archive_path()
        artifacts = lljit.cy_support_runtime_link_artifacts()
        if not symbols:
            self.assertIsNone(archive_path)
            self.assertEqual(artifacts, ())
            return

        self.assertIsNotNone(archive_path)
        archive = Path(str(archive_path))
        self.assertTrue(archive.is_file(), archive)
        self.assertIn(archive.name, {"liblljit_cy_support_runtime.a", "lljit_cy_support_runtime.lib"})
        self.assertEqual(artifacts, (str(archive),))


def _expected_cy_support_runtime_source_hash(sources: tuple[str, ...]) -> str:
    root = Path(__file__).resolve().parents[2]
    manifest = ""
    for source in sorted(sources):
        digest = hashlib.sha256((root / source).read_bytes()).hexdigest()
        manifest += f"{source}:{digest}\n"
    return hashlib.sha256(manifest.encode("utf-8")).hexdigest()


if __name__ == "__main__":
    unittest.main()
