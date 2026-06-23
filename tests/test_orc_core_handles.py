from __future__ import annotations

import ctypes
import unittest
from dataclasses import replace

from lljit import InvalidStateError
from lljit import LLVMError
from lljit import SymbolNotFoundError
from lljit import orc


class ORCCoreHandleTests(unittest.TestCase):
    def test_lljit_exposes_borrowed_layer_handles(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            ir_compile = jit.ir_compile_layer
            ir_transform = jit.ir_transform_layer
            object_transform = jit.object_transform_layer
            object_linking = jit.object_linking_layer

            self.assertEqual(ir_compile.kind, "IRCompileLayer")
            self.assertEqual(ir_transform.kind, "IRTransformLayer")
            self.assertEqual(object_transform.kind, "ObjectTransformLayer")
            self.assertEqual(object_linking.kind, "ObjectLayer")
            self.assertFalse(object_transform.is_jitlink)
            self.assertTrue(object_linking.is_jitlink)

            self.assertFalse(ir_compile.clone_to_new_context_on_emit)
            ir_compile.set_clone_to_new_context_on_emit(True)
            self.assertTrue(ir_compile.clone_to_new_context_on_emit)
            ir_compile.set_clone_to_new_context_on_emit(False)
            self.assertFalse(ir_compile.clone_to_new_context_on_emit)

            ir_transform.set_clone_to_new_context_on_emit(True)
            self.assertTrue(ir_transform.clone_to_new_context_on_emit)

            object_linking.set_override_object_flags_with_responsibility_flags(True)
            object_linking.set_override_object_flags_with_responsibility_flags(False)
            object_linking.set_auto_claim_responsibility_for_object_symbols(True)
            object_linking.set_auto_claim_responsibility_for_object_symbols(False)
            eh_frame_plugin = object_linking.add_eh_frame_registration_plugin()
            self.assertEqual(eh_frame_plugin.kind, "EHFrameRegistrationPlugin")
            eh_frame_plugin.remove()
            self.assertTrue(eh_frame_plugin.closed)
            with self.assertRaises(InvalidStateError):
                _ = eh_frame_plugin.kind

            unwind_plugin = object_linking.add_unwind_info_registration_plugin()
            self.assertEqual(unwind_plugin.kind, "UnwindInfoRegistrationPlugin")
            unwind_plugin.remove()
            self.assertTrue(unwind_plugin.closed)

            with self.assertRaisesRegex(LLVMError, "ObjectLinkingLayer"):
                object_transform.set_auto_claim_responsibility_for_object_symbols(True)
            with self.assertRaisesRegex(LLVMError, "ObjectLinkingLayer"):
                object_transform.add_eh_frame_registration_plugin()
            with self.assertRaisesRegex(LLVMError, "ObjectLinkingLayer"):
                object_transform.add_unwind_info_registration_plugin()

            object_transform.close()
            with self.assertRaises(InvalidStateError):
                _ = object_transform.kind
        finally:
            jit.close()

    def test_borrowed_layer_handles_close_with_owner_engine(self) -> None:
        jit = orc.LLJITBuilder().create()
        ir_compile = jit.ir_compile_layer
        object_linking = jit.object_linking_layer

        jit.close()

        self.assertTrue(ir_compile.closed)
        self.assertTrue(object_linking.closed)
        with self.assertRaises(InvalidStateError):
            _ = ir_compile.kind
        with self.assertRaises(InvalidStateError):
            _ = object_linking.kind

    def test_lljit_initialize_and_deinitialize_are_platform_support_guarded(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("init_deinit")
            self.assertIsInstance(jit.has_platform_support, bool)
            if jit.has_platform_support:
                jit.initialize(jd)
                jd.deinitialize()
            else:
                with self.assertRaisesRegex(LLVMError, "PlatformSupport"):
                    jit.initialize(jd)
                with self.assertRaisesRegex(LLVMError, "PlatformSupport"):
                    jd.deinitialize()
        finally:
            jit.close()

    def test_lljit_exposes_process_and_platform_jitdylib_handles(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            process_symbols = jit.process_symbols_jit_dylib
            platform = jit.platform_jit_dylib

            self.assertTrue(process_symbols.name)
            self.assertTrue(platform.name)
            self.assertEqual(jit.get_jit_dylib_by_name(process_symbols.name).name, process_symbols.name)
            self.assertEqual(jit.get_jit_dylib_by_name(platform.name).name, platform.name)
        finally:
            jit.close()

    def test_lljit_load_platform_dynamic_library_reports_normal_error_for_missing_path(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            with self.assertRaises(LLVMError):
                jit.load_platform_dynamic_library("/definitely/not/a/real/liblljit_missing.dylib")
        finally:
            jit.close()

    def test_local_cxx_runtime_overrides_enable_runtime_symbols(self) -> None:
        jit = orc.LLJITBuilder().create()
        overrides = orc.LocalCXXRuntimeOverrides()
        try:
            jd = jit.execution_session.create_bare_jit_dylib("cxx_runtime_overrides")
            overrides.enable(jd)

            self.assertTrue(jit.lookup(jd, "__cxa_atexit").address)
            self.assertTrue(jit.lookup(jd, "__dso_handle").address)
            overrides.run_destructors()

            overrides.close()
            with self.assertRaises(InvalidStateError):
                overrides.run_destructors()
        finally:
            overrides.close()
            jit.close()

    def test_ctor_dtor_runner_runs_module_constructors(self) -> None:
        jit = orc.LLJITBuilder().create()
        runner = None
        try:
            jd = jit.create_jit_dylib("ctor_runner")
            module = orc.parse_ir(
                orc.ThreadSafeContext(),
                """
                @ctor_value = global i64 0
                @llvm.global_ctors = appending global [1 x { i32, ptr, ptr }] [
                  { i32, ptr, ptr } { i32 65535, ptr @init_ctor, ptr null }
                ]

                define void @init_ctor() {
                entry:
                  store i64 42, ptr @ctor_value
                  ret void
                }

                define i64 @read_ctor_value() {
                entry:
                  %value = load i64, ptr @ctor_value
                  ret i64 %value
                }
                """,
                source_name="ctor-runner.ll",
            )
            runner = orc.CtorDtorRunner(jd)
            runner.add_constructors(module)
            jit.add_ir_module(jd, module)

            read_value = ctypes.CFUNCTYPE(ctypes.c_int64)(jit.lookup(jd, "read_ctor_value").address)
            self.assertEqual(read_value(), 0)

            runner.run()
            self.assertEqual(read_value(), 42)

            with self.assertRaises(InvalidStateError):
                runner.add_constructors(module)

            runner.close()
            with self.assertRaises(InvalidStateError):
                runner.run()
        finally:
            if runner is not None:
                runner.close()
            jit.close()

    def test_ctor_dtor_runner_runs_module_destructors(self) -> None:
        jit = orc.LLJITBuilder().create()
        runner = None
        try:
            jd = jit.create_jit_dylib("dtor_runner")
            module = orc.parse_ir(
                orc.ThreadSafeContext(),
                """
                @dtor_value = global i64 0
                @llvm.global_dtors = appending global [1 x { i32, ptr, ptr }] [
                  { i32, ptr, ptr } { i32 65535, ptr @finish_dtor, ptr null }
                ]

                define void @finish_dtor() {
                entry:
                  store i64 99, ptr @dtor_value
                  ret void
                }

                define i64 @read_dtor_value() {
                entry:
                  %value = load i64, ptr @dtor_value
                  ret i64 %value
                }
                """,
                source_name="dtor-runner.ll",
            )
            runner = orc.CtorDtorRunner(jd)
            runner.add_destructors(module)
            jit.add_ir_module(jd, module)

            read_value = ctypes.CFUNCTYPE(ctypes.c_int64)(jit.lookup(jd, "read_dtor_value").address)
            self.assertEqual(read_value(), 0)

            runner.run()
            self.assertEqual(read_value(), 99)
        finally:
            if runner is not None:
                runner.close()
            jit.close()

    def test_definition_generator_can_be_removed(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("removable_generator")
            generator = jd.add_generator(orc.generator_for_current_process())

            self.assertFalse(generator.closed)

            jd.remove_generator(generator)

            self.assertTrue(generator.closed)
            with self.assertRaises(InvalidStateError):
                generator.remove()
        finally:
            jit.close()

    def test_jtmb_detect_host_exposes_target_properties(self) -> None:
        jtmb = orc.JITTargetMachineBuilder.detect_host()
        try:
            self.assertTrue(jtmb.target_triple)
            self.assertTrue(jtmb.default_data_layout)
            jtmb.set_codegen_opt_level(2)
            jtmb.create_target_machine()
        finally:
            jtmb.close()

    def test_jtmb_accepts_relocation_and_code_model_options(self) -> None:
        jtmb = orc.JITTargetMachineBuilder.detect_host()
        try:
            jtmb.set_relocation_model("pic")
            jtmb.set_code_model("small")

            self.assertEqual(jtmb.relocation_model, "pic")
            self.assertEqual(jtmb.code_model, "small")

            jtmb.create_target_machine()

            jtmb.set_relocation_model(None)
            jtmb.set_code_model(None)
            self.assertIsNone(jtmb.relocation_model)
            self.assertIsNone(jtmb.code_model)
        finally:
            jtmb.close()

    def test_jtmb_adds_feature_vector_and_rejects_unknown_models(self) -> None:
        jtmb = orc.JITTargetMachineBuilder.detect_host()
        try:
            feature = "+sse2" if "x86" in jtmb.target_triple else "+neon"
            jtmb.add_features([feature])
            self.assertIn(feature.lstrip("+"), jtmb.features)

            with self.assertRaises(LLVMError):
                jtmb.set_relocation_model("not-a-relocation-model")
            with self.assertRaises(LLVMError):
                jtmb.set_code_model("not-a-code-model")
            with self.assertRaises(ValueError):
                jtmb.add_features([])
        finally:
            jtmb.close()

    def test_jtmb_target_options_round_trip_scalar_fields(self) -> None:
        jtmb = orc.JITTargetMachineBuilder.detect_host()
        try:
            options = jtmb.target_options
            updated = replace(
                options,
                enable_fast_isel=True,
                function_sections=True,
                data_sections=True,
                trap_unreachable=True,
                tls_size=32,
                allow_fp_op_fusion="strict",
                thread_model="single",
                exception_model="dwarf-cfi",
                stack_usage_output="stack-usage.su",
                object_filename_for_debug="jit-object.o",
            )

            jtmb.set_target_options(updated)
            reread = jtmb.target_options

            self.assertTrue(reread.enable_fast_isel)
            self.assertTrue(reread.function_sections)
            self.assertTrue(reread.data_sections)
            self.assertTrue(reread.trap_unreachable)
            self.assertEqual(reread.tls_size, 32)
            self.assertEqual(reread.allow_fp_op_fusion, "strict")
            self.assertEqual(reread.thread_model, "single")
            self.assertEqual(reread.exception_model, "dwarf-cfi")
            self.assertEqual(reread.stack_usage_output, "stack-usage.su")
            self.assertEqual(reread.object_filename_for_debug, "jit-object.o")
            jtmb.create_target_machine()
        finally:
            jtmb.close()

    def test_jtmb_target_options_round_trip_mc_options_and_bb_sections_buffer(self) -> None:
        jtmb = orc.JITTargetMachineBuilder.detect_host()
        try:
            options = jtmb.target_options
            mc_options = replace(
                options.mc_options,
                asm_verbose=True,
                preserve_asm_comments=True,
                output_asm_variant=1,
                emit_dwarf_unwind="always",
                mc_use_dwarf_directory="enable",
                abi_name="lljit-abi",
                assembly_language="lljit-asm",
                argv0="lljit-test",
                commandline_args="-lljit-test",
                ias_search_paths=("include/a", "include/b"),
                inst_printer_options=("markup",),
            )
            updated = replace(
                options,
                bb_sections="list",
                bb_sections_func_list="function_name\n",
                mc_options=mc_options,
            )

            jtmb.set_target_options(updated)
            reread = jtmb.target_options

            self.assertEqual(reread.bb_sections, "list")
            self.assertEqual(reread.bb_sections_func_list, "function_name\n")
            self.assertTrue(reread.mc_options.asm_verbose)
            self.assertTrue(reread.mc_options.preserve_asm_comments)
            self.assertEqual(reread.mc_options.output_asm_variant, 1)
            self.assertEqual(reread.mc_options.emit_dwarf_unwind, "always")
            self.assertEqual(reread.mc_options.mc_use_dwarf_directory, "enable")
            self.assertEqual(reread.mc_options.abi_name, "lljit-abi")
            self.assertEqual(reread.mc_options.assembly_language, "lljit-asm")
            self.assertEqual(reread.mc_options.argv0, "lljit-test")
            self.assertEqual(reread.mc_options.commandline_args, "-lljit-test")
            self.assertEqual(reread.mc_options.ias_search_paths, ("include/a", "include/b"))
            self.assertEqual(reread.mc_options.inst_printer_options, ("markup",))
            jtmb.create_target_machine()
        finally:
            jtmb.close()

    def test_jtmb_target_options_validate_python_inputs(self) -> None:
        options = orc.TargetOptions()

        with self.assertRaises(ValueError):
            options.__class__(tls_size=256)._to_native()
        with self.assertRaises(ValueError):
            replace(options, allow_fp_op_fusion="unknown")._to_native()
        with self.assertRaises(ValueError):
            replace(options, exception_model="unknown")._to_native()
        with self.assertRaises(ValueError):
            orc.MCTargetOptions(output_asm_variant=-1)._to_native()
        with self.assertRaises(ValueError):
            replace(options.mc_options, emit_dwarf_unwind="unknown")._to_native()

    def test_lljit_builder_accepts_native_jtmb(self) -> None:
        ir = """
        define i64 @jtmb_answer() {
        entry:
          ret i64 42
        }
        """

        jtmb = orc.JITTargetMachineBuilder.detect_host()
        builder = orc.LLJITBuilder()
        builder.set_jit_target_machine_builder(jtmb)
        jit = builder.create()
        try:
            jd = jit.create_jit_dylib("with_jtmb")
            module = orc.parse_ir(orc.ThreadSafeContext(), ir, source_name="jtmb-answer.ll")
            jit.add_ir_module(jd, module)
            symbol = jit.lookup(jd, "jtmb_answer")
            fn = ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)
            self.assertEqual(fn(), 42)
        finally:
            jit.close()
            jtmb.close()

    def test_lljit_builder_accepts_concurrent_compile_settings(self) -> None:
        ir = """
        define i64 @concurrent_answer() {
        entry:
          ret i64 42
        }
        """

        builder = orc.LLJITBuilder()
        builder.set_num_compile_threads(1)
        builder.set_support_concurrent_compilation(True)
        jit = builder.create()
        try:
            jd = jit.create_jit_dylib("concurrent_builder")
            module = orc.parse_ir(orc.ThreadSafeContext(), ir, source_name="concurrent-builder.ll")
            jit.add_ir_module(jd, module)
            symbol = jit.lookup(jd, "concurrent_answer")
            fn = ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)
            self.assertEqual(fn(), 42)
        finally:
            jit.close()

        builder = orc.LLJITBuilder()
        with self.assertRaises(ValueError):
            builder.set_num_compile_threads(-1)

    def test_execution_session_interns_symbols(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            session = jit.execution_session
            self.assertTrue(session.target_triple)
            self.assertGreater(session.page_size, 0)
            self.assertEqual(session.intern("plain_symbol"), "plain_symbol")
            self.assertFalse(session.symbol_pool_empty)
        finally:
            jit.close()

    def test_execution_session_resource_manager_observes_remove_and_transfer(self) -> None:
        remove_events: list[tuple[str, int]] = []
        transfer_events: list[tuple[str, int, int]] = []

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("resource_manager_events")
            manager = jit.execution_session.register_resource_manager(
                on_remove=lambda jd_name, key: remove_events.append((jd_name, key)),
                on_transfer=lambda jd_name, dst_key, src_key: transfer_events.append((jd_name, dst_key, src_key)),
            )

            source = jd.create_resource_tracker()
            target = jd.create_resource_tracker()
            source_key = source.resource_key
            target_key = target.resource_key

            source.transfer_to(target)

            self.assertEqual(transfer_events, [("resource_manager_events", target_key, source_key)])
            self.assertEqual(remove_events, [])

            jd.define_absolute_symbol("resource_managed_value", 0x4444, tracker=target)
            target.remove()

            self.assertEqual(remove_events, [("resource_manager_events", target_key)])
            manager.unregister()
            self.assertTrue(manager.closed)
        finally:
            jit.close()

    def test_execution_session_resource_manager_can_fail_remove(self) -> None:
        remove_events: list[tuple[str, int]] = []

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("resource_manager_fail_remove")
            manager = jit.execution_session.register_resource_manager(
                on_remove=lambda jd_name, key: remove_events.append((jd_name, key)) is None and False,
            )

            tracker = jd.create_resource_tracker()
            tracker_key = tracker.resource_key
            jd.define_absolute_symbol("resource_manager_blocked_value", 0x5555, tracker=tracker)

            with self.assertRaisesRegex(LLVMError, "ResourceManager remove callback failed"):
                tracker.remove()
            self.assertEqual(remove_events, [("resource_manager_fail_remove", tracker_key)])

            manager.unregister()
        finally:
            jit.close()

    def test_execution_session_creates_bare_jitdylib(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            session = jit.execution_session
            jd = session.create_bare_jit_dylib("bare_session_jd")
            self.assertEqual(jd.name, "bare_session_jd")
            self.assertEqual(session.get_jit_dylib_by_name("bare_session_jd").name, "bare_session_jd")
            self.assertIsNone(session.get_jit_dylib_by_name("missing_bare_session_jd"))

            jd.define_absolute_symbol("bare_session_value", 0xFEED)
            symbol = jit.lookup(jd, "bare_session_value")
            self.assertEqual(symbol.address, 0xFEED)
            self.assertIn("bare_session_jd", session.dump())

            with self.assertRaisesRegex(LLVMError, "already exists"):
                session.create_bare_jit_dylib("bare_session_jd")
        finally:
            jit.close()

    def test_execution_session_removes_jitdylib(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            session = jit.execution_session
            jd = jit.create_jit_dylib("session_remove_me")
            duplicate = session.get_jit_dylib_by_name("session_remove_me")
            self.assertIsNotNone(duplicate)
            jd.define_absolute_symbol("removed_value", 0x1234)
            self.assertEqual(jit.lookup(jd, "removed_value").address, 0x1234)

            session.remove_jit_dylib(jd)

            self.assertTrue(jd.closed)
            self.assertTrue(duplicate.closed)
            self.assertIsNone(session.get_jit_dylib_by_name("session_remove_me"))
            with self.assertRaises(InvalidStateError):
                jit.lookup(jd, "removed_value")

            recreated = jit.create_jit_dylib("session_remove_me")
            recreated.define_absolute_symbol("recreated_value", 0x5678)
            self.assertEqual(jit.lookup(recreated, "recreated_value").address, 0x5678)
        finally:
            jit.close()

    def test_execution_session_removes_jitdylibs_in_batch(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            session = jit.execution_session
            first = jit.create_jit_dylib("session_remove_batch_first")
            second = jit.create_jit_dylib("session_remove_batch_second")
            first.define_absolute_symbol("batch_first_value", 0x1111)
            second.define_absolute_symbol("batch_second_value", 0x2222)
            self.assertEqual(jit.lookup(first, "batch_first_value").address, 0x1111)
            self.assertEqual(jit.lookup(second, "batch_second_value").address, 0x2222)

            session.remove_jit_dylibs([first, second])

            self.assertTrue(first.closed)
            self.assertTrue(second.closed)
            self.assertIsNone(session.get_jit_dylib_by_name("session_remove_batch_first"))
            self.assertIsNone(session.get_jit_dylib_by_name("session_remove_batch_second"))
            self.assertEqual(jit.create_jit_dylib("session_remove_batch_first").name, "session_remove_batch_first")
            self.assertEqual(jit.create_jit_dylib("session_remove_batch_second").name, "session_remove_batch_second")

            with self.assertRaises(ValueError):
                session.remove_jit_dylibs([])
        finally:
            jit.close()

    def test_execution_session_dump_returns_diagnostic_text(self) -> None:
        ir = """
        define i64 @session_dumped_answer() {
        entry:
          ret i64 42
        }
        """

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("session_dump_me")
            module = orc.parse_ir(orc.ThreadSafeContext(), ir, source_name="session-dumped-answer.ll")
            jit.add_ir_module(jd, module)
            dump = jit.execution_session.dump()

            self.assertIn("session_dump_me", dump)
            self.assertIn("session_dumped_answer", dump)
        finally:
            jit.close()

    def test_mangle_and_interner_returns_linker_symbol(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            mangler = orc.MangleAndInterner.for_lljit(jit)
            try:
                mangled = mangler.mangle("plain_symbol")
                self.assertTrue(mangled.endswith("plain_symbol"))
                self.assertNotEqual(mangled, "")
            finally:
                mangler.close()
        finally:
            jit.close()

    def test_lookup_accepts_jitdylib_search_order(self) -> None:
        ir = """
        define i64 @ordered_answer() {
        entry:
          ret i64 42
        }
        """

        jit = orc.LLJITBuilder().create()
        try:
            first = jit.create_jit_dylib("first")
            second = jit.create_jit_dylib("second")
            jit.add_ir_module(second, orc.parse_ir(orc.ThreadSafeContext(), ir, source_name="ordered-answer.ll"))

            symbol = jit.lookup([first, second], "ordered_answer")
            self.assertTrue(symbol.flags.exported)
            self.assertTrue(symbol.flags.callable)
            self.assertNotEqual(symbol.flags.raw, 0)
            fn = ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)
            self.assertEqual(fn(), 42)
        finally:
            jit.close()

    def test_lookup_many_returns_symbols_and_flags(self) -> None:
        ir = """
        define i64 @first_answer() {
        entry:
          ret i64 40
        }

        define i64 @second_answer() {
        entry:
          ret i64 2
        }
        """

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("many")
            jit.add_ir_module(jd, orc.parse_ir(orc.ThreadSafeContext(), ir, source_name="many.ll"))

            symbols = jit.lookup_many(jd, ["first_answer", "second_answer"])

            self.assertEqual(set(symbols), {"first_answer", "second_answer"})
            self.assertTrue(symbols["first_answer"].flags.exported)
            self.assertTrue(symbols["first_answer"].flags.callable)
            first_fn = ctypes.CFUNCTYPE(ctypes.c_int64)(symbols["first_answer"].address)
            second_fn = ctypes.CFUNCTYPE(ctypes.c_int64)(symbols["second_answer"].address)
            self.assertEqual(first_fn() + second_fn(), 42)
        finally:
            jit.close()

    def test_lookup_many_reports_missing_required_symbol(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("many_missing")
            with self.assertRaises(SymbolNotFoundError):
                jit.lookup_many(jd, ["missing"])
        finally:
            jit.close()

    def test_lookup_many_weak_missing_symbol_is_absent(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("many_weak_missing")
            self.assertEqual(jit.lookup_many(jd, ["missing"], weakly_referenced=True), {})
        finally:
            jit.close()

    def test_define_absolute_symbol_map_uses_one_native_symbol_map(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("absolute_symbol_map")
            jd.define_absolute_symbol_map(
                {
                    "public_batch_value": 0x1111,
                    "hidden_batch_value": orc.JITEvaluatedSymbol(
                        0x2222,
                        orc.JITSymbolFlags(exported=False, weak=True, callable=True, absolute=True),
                    ),
                }
            )

            public = jit.lookup(jd, "public_batch_value")
            self.assertEqual(public.address, 0x1111)
            self.assertTrue(public.flags.exported)
            self.assertTrue(public.flags.absolute)

            with self.assertRaises(SymbolNotFoundError):
                jit.lookup(jd, "hidden_batch_value")
            hidden = jit.lookup_many_ex(
                [(jd, orc.JITDylibLookupFlags.MATCH_ALL_SYMBOLS)],
                ["hidden_batch_value"],
            )["hidden_batch_value"]
            self.assertEqual(hidden.address, 0x2222)
            self.assertFalse(hidden.flags.exported)
            self.assertTrue(hidden.flags.weak)
            self.assertTrue(hidden.flags.absolute)
        finally:
            jit.close()

    def test_lookup_many_ex_supports_per_symbol_flags(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("many_ex_per_symbol")
            jd.define_absolute_symbol("present", 0x1234)

            symbols = jit.lookup_many_ex(
                jd,
                [
                    ("present", orc.SymbolLookupFlags.REQUIRED),
                    ("missing", orc.SymbolLookupFlags.WEAKLY_REFERENCED),
                ],
            )

            self.assertEqual(set(symbols), {"present"})
            self.assertEqual(symbols["present"].address, 0x1234)
        finally:
            jit.close()

    def test_lookup_many_ex_supports_per_jitdylib_flags_for_hidden_symbols(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("many_ex_hidden")
            jd.define_absolute_symbol("hidden_value", 0x4567, exported=False)

            with self.assertRaises(SymbolNotFoundError):
                jit.lookup_many_ex(jd, ["hidden_value"])

            symbols = jit.lookup_many_ex(
                [(jd, orc.JITDylibLookupFlags.MATCH_ALL_SYMBOLS)],
                ["hidden_value"],
            )

            self.assertEqual(symbols["hidden_value"].address, 0x4567)
            self.assertFalse(symbols["hidden_value"].flags.exported)
            self.assertTrue(symbols["hidden_value"].flags.absolute)
        finally:
            jit.close()

    def test_lookup_many_ex_accepts_lookup_kind_and_required_state(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("many_ex_state")
            jd.define_absolute_symbol("state_value", 0x789A)

            symbols = jit.lookup_many_ex(
                jd,
                ["state_value"],
                lookup_kind=orc.LookupKind.DLSYM,
                required_state=orc.SymbolState.RESOLVED,
            )

            self.assertEqual(symbols["state_value"].address, 0x789A)
        finally:
            jit.close()

    def test_lookup_flags_reads_lazy_symbol_flags_without_materializing(self) -> None:
        calls: list[tuple[str, tuple[str, ...]]] = []

        def materialize(unit_name: str, symbols: tuple[str, ...]) -> dict[str, int]:
            calls.append((unit_name, symbols))
            return {"lazy_flagged": 0x1234}

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lookup_flags_lazy")
            jd.define_lazy_absolute_symbols(["lazy_flagged"], materialize, unit_name="flags-unit")

            flags = jit.lookup_flags(jd, ["lazy_flagged"])

            self.assertEqual(calls, [])
            self.assertTrue(flags["lazy_flagged"].exported)
            self.assertTrue(flags["lazy_flagged"].absolute)
        finally:
            jit.close()

    def test_lookup_flags_supports_hidden_symbols_and_weak_missing(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lookup_flags_hidden")
            jd.define_absolute_symbol("hidden_flagged", 0x5678, exported=False)

            with self.assertRaises(SymbolNotFoundError):
                jit.lookup_flags(jd, ["hidden_flagged"])

            flags = jit.lookup_flags(
                [(jd, orc.JITDylibLookupFlags.MATCH_ALL_SYMBOLS)],
                [
                    ("hidden_flagged", orc.SymbolLookupFlags.REQUIRED),
                    ("missing_flagged", orc.SymbolLookupFlags.WEAKLY_REFERENCED),
                ],
            )

            self.assertEqual(set(flags), {"hidden_flagged"})
            self.assertFalse(flags["hidden_flagged"].exported)
            self.assertTrue(flags["hidden_flagged"].absolute)
        finally:
            jit.close()

    def test_lookup_search_order_accepts_linker_mangled_name(self) -> None:
        ir = """
        define i64 @linker_named() {
        entry:
          ret i64 42
        }
        """

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("linker_names")
            jit.add_ir_module(jd, orc.parse_ir(orc.ThreadSafeContext(), ir, source_name="linker-named.ll"))
            mangler = orc.MangleAndInterner.for_lljit(jit)
            try:
                symbol = jit.lookup([jd], mangler.mangle("linker_named"), mangle=False)
            finally:
                mangler.close()

            fn = ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)
            self.assertEqual(fn(), 42)
        finally:
            jit.close()

    def test_lookup_search_order_rejects_empty_order(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            with self.assertRaises(ValueError):
                jit.lookup([], "missing")
        finally:
            jit.close()

    def test_lookup_search_order_reports_missing_symbol(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("missing_symbol")
            with self.assertRaises(SymbolNotFoundError):
                jit.lookup([jd], "missing")
        finally:
            jit.close()

    def test_jitdylib_remove_symbols_unloads_explicit_symbol(self) -> None:
        ir = """
        define i64 @temporary_answer() {
        entry:
          ret i64 42
        }
        """

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("remove_symbols")
            module = orc.parse_ir(orc.ThreadSafeContext(), ir, source_name="remove-symbols.ll")
            jit.add_ir_module(jd, module)
            self.assertTrue(jit.lookup(jd, "temporary_answer").address)

            jd.remove_symbols(["temporary_answer"])

            with self.assertRaises(SymbolNotFoundError):
                jit.lookup(jd, "temporary_answer")
        finally:
            jit.close()

    def test_jitdylib_remove_symbols_reports_missing_symbol(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("remove_missing_symbol")

            with self.assertRaises(SymbolNotFoundError):
                jd.remove_symbols(["missing_symbol"])
        finally:
            jit.close()

    def test_jitdylib_reports_dfs_and_reverse_dfs_link_order(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            root = jit.create_jit_dylib("dfs_root")
            middle = jit.create_jit_dylib("dfs_middle")
            leaf = jit.create_jit_dylib("dfs_leaf")

            root.add_to_link_order(middle)
            middle.add_to_link_order(leaf)

            dfs_order = root.get_dfs_link_order()
            reverse_order = root.get_reverse_dfs_link_order()

            self.assertEqual(dfs_order[0], "dfs_root")
            self.assertIn("dfs_middle", dfs_order)
            self.assertIn("dfs_leaf", dfs_order)
            self.assertEqual(reverse_order[-1], "dfs_root")
        finally:
            jit.close()

    def test_jitdylib_replaces_link_order_entry(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            root = jit.create_jit_dylib("replace_link_root")
            first = jit.create_jit_dylib("replace_link_first")
            second = jit.create_jit_dylib("replace_link_second")
            first.define_absolute_symbol("replacement_value", 0x1111)
            second.define_absolute_symbol("replacement_value", 0x2222)

            root.add_to_link_order(first)
            self.assertIn("replace_link_first", root.get_link_order())

            root.replace_in_link_order(first, second)

            link_order = root.get_link_order()
            self.assertNotIn("replace_link_first", link_order)
            self.assertIn("replace_link_second", link_order)
        finally:
            jit.close()

    def test_jitdylib_dump_returns_diagnostic_text(self) -> None:
        ir = """
        define i64 @dumped_answer() {
        entry:
          ret i64 42
        }
        """

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("dump_me")
            module = orc.parse_ir(orc.ThreadSafeContext(), ir, source_name="dumped-answer.ll")
            jit.add_ir_module(jd, module)
            dump = jd.dump()

            self.assertIn("dump_me", dump)
            self.assertIn("dumped_answer", dump)
        finally:
            jit.close()


if __name__ == "__main__":
    unittest.main()
