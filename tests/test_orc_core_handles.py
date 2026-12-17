from __future__ import annotations

import ctypes
import gc
import unittest
from dataclasses import replace

from lljit import InvalidStateError
from lljit import LLVMError
from lljit import SymbolNotFoundError
from lljit import build_info
from lljit import native_library_path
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
            transform_capabilities = object_transform.plugin_capabilities()
            linking_capabilities = object_linking.plugin_capabilities()
            self.assertIsInstance(transform_capabilities, orc.ObjectLayerPluginCapabilities)
            self.assertFalse(transform_capabilities.is_object_linking_layer)
            self.assertFalse(transform_capabilities.supports_eh_frame_registration)
            self.assertFalse(transform_capabilities.supports_unwind_info_registration)
            self.assertIn("ObjectLinkingLayer", transform_capabilities.eh_frame_message)
            self.assertTrue(linking_capabilities.is_object_linking_layer)
            self.assertTrue(linking_capabilities.supports_eh_frame_registration)
            self.assertTrue(linking_capabilities.supports_unwind_info_registration)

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

    def test_builder_can_request_jitlink_object_layer(self) -> None:
        builder = orc.LLJITBuilder()
        builder.set_jit_link_enabled(True)
        jit = builder.create()
        try:
            object_linking = jit.object_linking_layer
            capabilities = object_linking.plugin_capabilities()

            self.assertTrue(object_linking.is_jitlink)
            self.assertTrue(capabilities.is_object_linking_layer)
            self.assertTrue(capabilities.supports_eh_frame_registration)
            self.assertTrue(capabilities.supports_unwind_info_registration)
        finally:
            jit.close()

    def test_lljit_builder_setters_are_chainable(self) -> None:
        jit = (
            orc.LLJITBuilder()
            .set_jit_link_enabled(True)
            .set_link_process_symbols_by_default(False)
            .set_process_symbols_jitdylib_setup(None)
            .set_num_compile_threads(0)
            .set_support_concurrent_compilation(None)
            .set_compile_function_creator("default")
            .set_platform_setup("inactive")
            .create()
        )
        try:
            self.assertTrue(jit.object_linking_layer.is_jitlink)
        finally:
            jit.close()

    def test_lljit_builder_can_explicitly_disable_default_process_symbols_link_order(self) -> None:
        jit = (
            orc.LLJITBuilder()
            .set_platform_setup("inactive")
            .set_link_process_symbols_by_default(False)
            .create()
        )
        try:
            self.assertEqual(jit.main_jit_dylib.get_link_order(), [jit.main_jit_dylib.name])
            with self.assertRaisesRegex(LLVMError, "ProcessSymbols"):
                _ = jit.process_symbols_jit_dylib
        finally:
            jit.close()

    def test_lljit_builder_default_platform_requires_process_symbols_when_link_order_disabled(self) -> None:
        with self.assertRaisesRegex(LLVMError, "Native platforms require a process symbols JITDylib"):
            orc.LLJITBuilder().set_link_process_symbols_by_default(False).create()

    def test_lljit_builder_default_preserves_llvm_process_symbols_link_order(self) -> None:
        builder = orc.LLJITBuilder()
        self.assertIsNone(builder.describe().link_process_symbols_by_default)

        jit = builder.create()
        try:
            process_symbols_name = jit.process_symbols_jit_dylib.name
            self.assertIn(process_symbols_name, jit.main_jit_dylib.get_link_order())
        finally:
            jit.close()

    def test_lljit_builder_describe_reports_pending_configuration(self) -> None:
        class EmptyCache:
            pass

        builder = (
            orc.LLJITBuilder()
            .set_cpu("generic")
            .set_features("+neon")
            .set_codegen_opt_level(2)
            .set_jit_link_enabled(True)
            .set_link_process_symbols_by_default(True)
            .set_process_symbols_jitdylib_setup("disabled")
            .set_num_compile_threads(1)
            .set_support_concurrent_compilation(True)
            .set_platform_setup("generic")
            .set_compile_function_creator("concurrent")
            .set_pre_platform_object_linking_plugins(
                eh_frame_registration=True,
                unwind_info_registration=True,
            )
            .set_object_cache(EmptyCache())
            .set_ir_transform(lambda _name, _ir: None)
            .set_object_transform(lambda _name, data: data)
            .set_notify_created(lambda _info: None)
        )

        info = builder.describe()

        self.assertIsInstance(info, orc.LLJITBuilderInfo)
        self.assertEqual(info.cpu, "generic")
        self.assertEqual(info.features, "+neon")
        self.assertEqual(info.codegen_opt_level, 2)
        self.assertTrue(info.use_jitlink)
        self.assertTrue(info.link_process_symbols_by_default)
        self.assertEqual(info.process_symbols_jitdylib_setup, "disabled")
        self.assertEqual(info.num_compile_threads, 1)
        self.assertTrue(info.support_concurrent_compilation)
        self.assertEqual(info.platform_setup, "generic")
        self.assertEqual(info.compile_function_creator, "concurrent")
        self.assertTrue(info.pre_platform_eh_frame_registration_plugin)
        self.assertTrue(info.pre_platform_unwind_info_registration_plugin)
        self.assertTrue(info.has_object_cache)
        self.assertTrue(info.has_ir_transform)
        self.assertTrue(info.has_object_transform)
        self.assertTrue(info.has_notify_created_callback)
        self.assertEqual(info.to_dict()["platform_setup"], "generic")
        self.assertEqual(info.to_dict()["compile_function_creator"], "concurrent")
        self.assertEqual(info.to_dict()["process_symbols_jitdylib_setup"], "disabled")
        self.assertTrue(info.to_dict()["pre_platform_eh_frame_registration_plugin"])
        self.assertTrue(info.to_dict()["pre_platform_unwind_info_registration_plugin"])
        self.assertTrue(info.to_dict()["has_object_cache"])
        self.assertTrue(info.to_dict()["has_notify_created_callback"])

    def test_lljit_builder_can_disable_process_symbols_jitdylib_setup(self) -> None:
        jit = (
            orc.LLJITBuilder()
            .set_platform_setup("inactive")
            .set_process_symbols_jitdylib_setup("disabled")
            .create()
        )
        try:
            with self.assertRaisesRegex(LLVMError, "ProcessSymbols"):
                _ = jit.process_symbols_jit_dylib
        finally:
            jit.close()

    def test_lljit_builder_can_set_data_layout(self) -> None:
        jtmb = orc.JITTargetMachineBuilder.detect_host()
        try:
            data_layout = jtmb.default_data_layout
            builder = orc.LLJITBuilder().set_data_layout(data_layout)
            self.assertEqual(builder.describe().data_layout, str(data_layout))
            self.assertEqual(builder.describe().to_dict()["data_layout"], str(data_layout))

            jit = builder.create()
            try:
                self.assertEqual(jit.data_layout, data_layout)
            finally:
                jit.close()
        finally:
            jtmb.close()

    def test_lljit_builder_notify_created_observes_created_engine(self) -> None:
        calls = []

        def notify(info: orc.LLJITNotifyCreatedInfo) -> None:
            self.assertIsInstance(info, orc.LLJITNotifyCreatedInfo)
            self.assertTrue(info.target_triple)
            self.assertTrue(info.data_layout)
            self.assertTrue(info.main_jitdylib_name)
            self.assertEqual(info.to_dict()["main_jitdylib_name"], info.main_jitdylib_name)
            calls.append(info)

        builder = orc.LLJITBuilder().set_notify_created(notify)
        self.assertTrue(builder.describe().has_notify_created_callback)

        jit = builder.create()
        try:
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0].target_triple, jit.execution_session.target_triple)
            self.assertEqual(calls[0].data_layout, jit.data_layout)
            self.assertEqual(calls[0].main_jitdylib_name, jit.main_jit_dylib.name)
        finally:
            jit.close()

    def test_lljit_builder_notify_created_failure_aborts_create(self) -> None:
        def notify(_info: orc.LLJITNotifyCreatedInfo) -> bool:
            raise RuntimeError("notify boom")

        with self.assertRaisesRegex(LLVMError, "notify boom"):
            orc.LLJITBuilder().set_notify_created(notify).create()

    def test_lllazyjit_builder_adds_lazy_ir(self) -> None:
        builder = (
            orc.LLLazyJITBuilder()
            .set_lazy_compile_failure_addr(0x1234)
            .set_lazy_partition_function("compile-whole-module")
        )
        self.assertEqual(builder.describe().lazy_compile_failure_addr, 0x1234)
        self.assertEqual(builder.describe().lazy_partition_function, "compile-whole-module")
        self.assertEqual(builder.describe().to_dict()["lazy_compile_failure_addr"], 0x1234)
        self.assertEqual(builder.describe().to_dict()["lazy_partition_function"], "compile-whole-module")
        with self.assertRaises(ValueError):
            orc.LLLazyJITBuilder().set_lazy_compile_failure_addr(-1)
        with self.assertRaises(ValueError):
            orc.LLLazyJITBuilder().set_lazy_partition_function("not-a-partition-policy")

        jit = builder.create()
        try:
            self.assertIsInstance(jit, orc.LLLazyJIT)
            jd = jit.create_jit_dylib("lazy_ir")

            jit.add_lazy_ir(
                jd,
                """
                define i64 @lazy_ir_answer() {
                entry:
                  ret i64 126
                }
                """,
                source_name="lazy-ir-answer.ll",
            )

            symbol = jit.lookup(jd, "lazy_ir_answer")
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)(), 126)
        finally:
            jit.close()

    def test_lllazyjit_adds_lazy_thread_safe_module(self) -> None:
        module = orc.parse_ir(
            orc.ThreadSafeContext(),
            """
            define i64 @lazy_module_answer() {
            entry:
              ret i64 127
            }
            """,
            source_name="lazy-module-answer.ll",
        )
        jit = orc.LLLazyJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lazy_module")

            jit.add_lazy_ir_module(jd, module)

            self.assertTrue(module.consumed)
            symbol = jit.lookup(jd, "lazy_module_answer")
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)(), 127)
        finally:
            jit.close()

    def test_local_indirect_stubs_manager_dispatches_and_updates_pointer(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        first = callback_type(lambda: 131)
        second = callback_type(lambda: 132)
        first_address = ctypes.cast(first, ctypes.c_void_p).value
        second_address = ctypes.cast(second, ctypes.c_void_p).value
        self.assertIsNotNone(first_address)
        self.assertIsNotNone(second_address)

        manager = orc.LocalIndirectStubsManager()
        try:
            manager.create_stub("indirect_dispatch", int(first_address))
            stub = manager.find_stub("indirect_dispatch")
            pointer = manager.find_pointer("indirect_dispatch")
            stub_callable = callback_type(stub.address)

            self.assertNotEqual(stub.address, first_address)
            self.assertEqual(ctypes.c_void_p.from_address(pointer.address).value, first_address)
            self.assertEqual(stub_callable(), 131)

            manager.update_pointer("indirect_dispatch", int(second_address))

            self.assertEqual(ctypes.c_void_p.from_address(pointer.address).value, second_address)
            self.assertEqual(stub_callable(), 132)
        finally:
            manager.close()

        self.assertTrue(manager.closed)
        with self.assertRaises(InvalidStateError):
            manager.find_stub("indirect_dispatch")

    def test_local_indirect_stubs_manager_bulk_create_and_export_filter(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        visible = callback_type(lambda: 141)
        hidden = callback_type(lambda: 142)
        visible_address = ctypes.cast(visible, ctypes.c_void_p).value
        hidden_address = ctypes.cast(hidden, ctypes.c_void_p).value
        self.assertIsNotNone(visible_address)
        self.assertIsNotNone(hidden_address)

        manager = orc.LocalIndirectStubsManager()
        try:
            with self.assertRaises(ValueError):
                manager.create_stubs({})

            manager.create_stubs(
                {
                    "visible_indirect_stub": orc.JITEvaluatedSymbol(
                        int(visible_address),
                        orc.JITSymbolFlags(exported=True, callable=True),
                    ),
                    "hidden_indirect_stub": orc.JITEvaluatedSymbol(
                        int(hidden_address),
                        orc.JITSymbolFlags(exported=False, callable=True),
                    ),
                }
            )

            visible_stub = manager.find_stub("visible_indirect_stub")
            hidden_stub = manager.find_stub("hidden_indirect_stub", exported_stubs_only=False)

            self.assertEqual(callback_type(visible_stub.address)(), 141)
            self.assertEqual(callback_type(hidden_stub.address)(), 142)
            with self.assertRaises(SymbolNotFoundError):
                manager.find_stub("hidden_indirect_stub")
        finally:
            manager.close()

    def test_local_lazy_call_through_manager_resolves_and_dispatches_trampoline(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        target = callback_type(lambda: 151)
        target_address = ctypes.cast(target, ctypes.c_void_p).value
        self.assertIsNotNone(target_address)

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lazy_callthrough_source")
            jd.define_absolute_symbol("lazy_callthrough_target", int(target_address))
            manager = jit.create_local_lazy_call_through_manager()
            try:
                self.assertIsInstance(manager, orc.LocalLazyCallThroughManager)
                self.assertEqual(manager.last_resolved_address, 0)
                resolved_events: list[int] = []

                trampoline = manager.get_trampoline(
                    jd,
                    "lazy_callthrough_target",
                    notify_resolved=resolved_events.append,
                )
                trampoline_callable = callback_type(trampoline)

                self.assertNotEqual(trampoline, target_address)
                self.assertEqual(resolved_events, [])
                self.assertEqual(trampoline_callable(), 151)
                self.assertEqual(manager.last_resolved_address, target_address)
                self.assertEqual(resolved_events, [target_address])
            finally:
                manager.close()

            self.assertTrue(manager.closed)
            with self.assertRaises(InvalidStateError):
                manager.get_trampoline(jd, "lazy_callthrough_target")
        finally:
            jit.close()

    def test_lazy_reexports_materialization_unit_dispatches_to_source_symbol(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        source_fn = callback_type(lambda: 161)
        source_address = ctypes.cast(source_fn, ctypes.c_void_p).value
        self.assertIsNotNone(source_address)

        jit = orc.LLJITBuilder().create()
        try:
            source = jit.create_jit_dylib("lazy_reexports_source")
            target = jit.create_jit_dylib("lazy_reexports_target")
            source.define_absolute_symbol("lazy_reexports_body", int(source_address))
            call_through = jit.create_local_lazy_call_through_manager()
            stubs = orc.LocalIndirectStubsManager()
            try:
                tracker = target.define_lazy_reexports(
                    source,
                    {"lazy_reexports_entry": "lazy_reexports_body"},
                    call_through,
                    stubs,
                )

                symbol = jit.lookup(target, "lazy_reexports_entry")
                reexported = callback_type(symbol.address)

                self.assertIsInstance(tracker, orc.ResourceTracker)
                self.assertNotEqual(symbol.address, source_address)
                self.assertEqual(reexported(), 161)
            finally:
                stubs.close()
                call_through.close()
        finally:
            jit.close()

    def test_lazy_reexports_materialization_unit_descriptor_can_be_defined(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        source_fn = callback_type(lambda: 162)
        source_address = ctypes.cast(source_fn, ctypes.c_void_p).value
        self.assertIsNotNone(source_address)

        jit = orc.LLJITBuilder().create()
        try:
            source = jit.create_jit_dylib("lazy_reexports_descriptor_source")
            target = jit.create_jit_dylib("lazy_reexports_descriptor_target")
            source.define_absolute_symbol("lazy_reexports_descriptor_body", int(source_address))
            call_through = jit.create_local_lazy_call_through_manager()
            stubs = orc.LocalIndirectStubsManager()
            unit = orc.LazyReexportsMaterializationUnit(
                source,
                {"lazy_reexports_descriptor_entry": "lazy_reexports_descriptor_body"},
                call_through,
                stubs,
            )
            try:
                info = unit.describe()
                tracker = target.define_materialization_unit(unit)

                symbol = jit.lookup(target, "lazy_reexports_descriptor_entry")

                self.assertEqual(info.kind, "LazyReexportsMaterializationUnit")
                self.assertEqual(info.source_jitdylib, "lazy_reexports_descriptor_source")
                self.assertEqual(callback_type(symbol.address)(), 162)

                tracker.remove()
                with self.assertRaises(SymbolNotFoundError):
                    jit.lookup(target, "lazy_reexports_descriptor_entry")
            finally:
                stubs.close()
                call_through.close()
        finally:
            jit.close()

    def test_lljit_builder_can_install_pre_platform_object_linking_plugins(self) -> None:
        jit = (
            orc.LLJITBuilder()
            .set_jit_link_enabled(True)
            .set_pre_platform_object_linking_plugins(
                eh_frame_registration=True,
                unwind_info_registration=True,
            )
            .create()
        )
        try:
            object_linking = jit.object_linking_layer
            capabilities = object_linking.plugin_capabilities()

            self.assertTrue(object_linking.is_jitlink)
            self.assertTrue(capabilities.is_object_linking_layer)
            self.assertTrue(capabilities.supports_eh_frame_registration)
            self.assertTrue(capabilities.supports_unwind_info_registration)
        finally:
            jit.close()

    def test_lljit_builder_can_select_simple_compile_function_creator(self) -> None:
        ir = """
        define i64 @simple_compile_creator_answer() {
        entry:
          ret i64 42
        }
        """

        jit = orc.LLJITBuilder().set_compile_function_creator("simple").create()
        try:
            jd = jit.create_jit_dylib("simple_compile_creator")
            module = orc.parse_ir(orc.ThreadSafeContext(), ir, source_name="simple-compile-creator.ll")
            jit.add_ir_module(jd, module)

            symbol = jit.lookup(jd, "simple_compile_creator_answer")
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)(), 42)
        finally:
            jit.close()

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

    def test_builder_can_select_platform_setup_policy(self) -> None:
        generic_builder = orc.LLJITBuilder()
        generic_builder.set_platform_setup("generic")
        generic = generic_builder.create()
        try:
            self.assertTrue(generic.has_platform_support)
            self.assertEqual(generic.platform_jit_dylib.name, "<Platform>")
        finally:
            generic.close()

        inactive_builder = orc.LLJITBuilder()
        inactive_builder.set_platform_setup("inactive")
        inactive = inactive_builder.create()
        try:
            self.assertTrue(inactive.has_platform_support)
            with self.assertRaisesRegex(LLVMError, "Platform JITDylib"):
                _ = inactive.platform_jit_dylib
            inactive.initialize()
            inactive.deinitialize()
        finally:
            inactive.close()

        reset_builder = orc.LLJITBuilder()
        reset_builder.set_platform_setup("inactive")
        reset_builder.set_platform_setup(None)
        reset = reset_builder.create()
        try:
            self.assertTrue(reset.has_platform_support)
        finally:
            reset.close()

        with self.assertRaises(ValueError):
            orc.LLJITBuilder().set_platform_setup("platform-that-does-not-exist")

    def test_lljit_initialize_and_deinitialize_run_global_ctors_and_dtors(self) -> None:
        ir = """
        @lifecycle_value = global i64 0
        @llvm.global_ctors = appending global [1 x { i32, ptr, ptr }] [
          { i32, ptr, ptr } { i32 65535, ptr @init_lifecycle, ptr null }
        ]
        @llvm.global_dtors = appending global [1 x { i32, ptr, ptr }] [
          { i32, ptr, ptr } { i32 65535, ptr @finish_lifecycle, ptr null }
        ]

        define void @init_lifecycle() {
        entry:
          store i64 42, ptr @lifecycle_value
          ret void
        }

        define void @finish_lifecycle() {
        entry:
          store i64 99, ptr @lifecycle_value
          ret void
        }

        define i64 @read_lifecycle_value() {
        entry:
          %value = load i64, ptr @lifecycle_value
          ret i64 %value
        }
        """
        builder = orc.LLJITBuilder()
        builder.set_platform_setup("generic")
        jit = builder.create()
        try:
            jd = jit.create_jit_dylib("init_deinit_lifecycle")
            module = orc.parse_ir(orc.ThreadSafeContext(), ir, source_name="init-deinit-lifecycle.ll")
            jit.add_ir_module(jd, module)

            read_value = ctypes.CFUNCTYPE(ctypes.c_int64)(jit.lookup(jd, "read_lifecycle_value").address)
            self.assertEqual(read_value(), 0)

            jit.initialize(jd)
            self.assertEqual(read_value(), 42)

            jd.deinitialize()
            self.assertEqual(read_value(), 99)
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

    def test_lljit_load_platform_dynamic_library_loads_native_library_symbols(self) -> None:
        builder = orc.LLJITBuilder()
        builder.set_platform_setup("generic")
        jit = builder.create()
        try:
            jd = jit.load_platform_dynamic_library(native_library_path())
            symbol = jit.lookup(jd, "lljit_native_abi_version")

            self.assertEqual(jd.name, native_library_path())
            self.assertGreaterEqual(ctypes.CFUNCTYPE(ctypes.c_uint32)(symbol.address)(), 2)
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

    def test_custom_definition_generator_can_define_requested_symbol(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        host_answer = callback_type(lambda: 123)
        host_answer_address = ctypes.cast(host_answer, ctypes.c_void_p).value
        self.assertIsNotNone(host_answer_address)
        calls: list[orc.DefinitionGeneratorContext] = []

        def generate(context: orc.DefinitionGeneratorContext):
            calls.append(context)
            self.assertEqual(context.lookup_kind, orc.LookupKind.STATIC)
            self.assertEqual(context.jitdylib_lookup_flags, orc.JITDylibLookupFlags.MATCH_EXPORTED_SYMBOLS_ONLY)
            self.assertFalse(context.is_weakly_referenced(context.symbols[0]))
            self.assertEqual(context.required_symbols, context.symbols)
            self.assertEqual(context.weakly_referenced_symbols, ())
            self.assertEqual(context.to_dict()["jitdylib"], "custom_generator")
            self.assertEqual(context.to_dict()["required_symbols"], context.symbols)
            self.assertEqual(context.to_dict()["lookup_kind"], orc.LookupKind.STATIC)
            return {context.symbols[0]: int(host_answer_address)}

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("custom_generator")
            generator = jd.add_generator(orc.generator_from_callback(generate))

            symbol = jit.lookup(jd, "generated_by_callback")
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)(), 123)
            self.assertEqual(len(calls), 1)
            self.assertIs(calls[0].jitdylib, jd)
            self.assertTrue(calls[0].symbols)

            second_symbol = jit.lookup(jd, "generated_by_callback")
            self.assertEqual(second_symbol.address, symbol.address)
            self.assertEqual(len(calls), 1)

            generator.remove()
            self.assertTrue(generator.closed)
        finally:
            jit.close()

    def test_custom_definition_generator_context_can_define_absolute_symbols(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        host_answer = callback_type(lambda: 124)
        host_answer_address = ctypes.cast(host_answer, ctypes.c_void_p).value
        self.assertIsNotNone(host_answer_address)
        trackers: list[orc.ResourceTracker] = []

        def generate(context: orc.DefinitionGeneratorContext):
            requested_symbol = context.symbols[0]
            self.assertTrue(context.is_required(requested_symbol))
            self.assertFalse(context.is_weakly_referenced(requested_symbol))
            tracker = context.define_absolute_symbol(
                requested_symbol,
                int(host_answer_address),
                orc.JITSymbolFlags(exported=True, callable=True, absolute=True),
            )
            trackers.append(tracker)

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("custom_generator_context_helper")
            jd.add_generator(orc.generator_from_callback(generate))

            symbol = jit.lookup(jd, "generated_by_context_helper")

            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)(), 124)
            self.assertEqual(len(trackers), 1)
            self.assertIsInstance(trackers[0], orc.ResourceTracker)
        finally:
            jit.close()

    def test_custom_definition_generator_can_continue_lookup_to_later_generator(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        host_answer = callback_type(lambda: 125)
        host_answer_address = ctypes.cast(host_answer, ctypes.c_void_p).value
        self.assertIsNotNone(host_answer_address)
        calls: list[tuple[str, tuple[str, ...]]] = []

        def skip(context: orc.DefinitionGeneratorContext):
            calls.append(("skip", context.symbols))
            return context.continue_lookup()

        def generate(context: orc.DefinitionGeneratorContext):
            calls.append(("generate", context.symbols))
            return {context.symbols[0]: int(host_answer_address)}

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("custom_generator_continue_lookup")
            jd.add_generator(orc.generator_from_callback(skip))
            jd.add_generator(orc.generator_from_callback(generate))

            symbol = jit.lookup(jd, "continued_to_later_generator")

            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)(), 125)
            self.assertEqual([name for name, _symbols in calls], ["skip", "generate"])
            self.assertEqual(calls[0][1], calls[1][1])
            self.assertEqual(len(calls[0][1]), 1)
            self.assertTrue(calls[0][1][0].endswith("continued_to_later_generator"))
        finally:
            jit.close()

    def test_custom_definition_generator_reports_callback_errors(self) -> None:
        def generate(_context: orc.DefinitionGeneratorContext):
            raise RuntimeError("generator failed deliberately")

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("custom_generator_error")
            jd.add_generator(orc.generator_from_callback(generate))

            with self.assertRaisesRegex(LLVMError, "generator failed deliberately"):
                jit.lookup(jd, "missing_from_failing_generator")
        finally:
            jit.close()

    def test_jitdylib_keeps_attached_custom_generator_callbacks_alive(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        host_answer = callback_type(lambda: 126)
        host_answer_address = ctypes.cast(host_answer, ctypes.c_void_p).value
        self.assertIsNotNone(host_answer_address)

        def attach_temporary_generator(jd: orc.JITDylib) -> None:
            def generate(context: orc.DefinitionGeneratorContext):
                return {context.symbols[0]: int(host_answer_address)}

            jd.add_generator(orc.generator_from_callback(generate))

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("custom_generator_keepalive")
            attach_temporary_generator(jd)
            gc.collect()

            symbol = jit.lookup(jd, "kept_alive_generator_symbol")

            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)(), 126)
        finally:
            jit.close()

    def test_reexports_generator_lazily_reexports_source_symbols(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            source = jit.create_jit_dylib("reexports_generator_source")
            target = jit.create_jit_dylib("reexports_generator_target")
            source.define_absolute_symbol("reexports_generator_value", 0x1357)
            generator = target.add_generator(orc.generator_for_reexports(source))

            symbol = jit.lookup(target, "reexports_generator_value")

            self.assertIsInstance(generator, orc.ReexportsGenerator)
            self.assertEqual(symbol.address, 0x1357)
            generator.remove()
        finally:
            jit.close()

    def test_reexports_generator_predicate_filters_symbols(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            source = jit.create_jit_dylib("reexports_generator_predicate_source")
            target = jit.create_jit_dylib("reexports_generator_predicate_target")
            source.define_absolute_symbols(
                {
                    "reexports_generator_allowed": 0x2468,
                    "reexports_generator_denied": 0x3579,
                }
            )
            target.add_generator(
                orc.generator_for_reexports(
                    source,
                    predicate=lambda symbol: symbol.endswith("allowed"),
                )
            )

            allowed = jit.lookup(target, "reexports_generator_allowed")

            self.assertEqual(allowed.address, 0x2468)
            with self.assertRaises(SymbolNotFoundError):
                jit.lookup(target, "reexports_generator_denied")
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
            llvm_major = int(build_info().llvm_version.split(".", 1)[0])
            expected_stack_usage = "" if llvm_major >= 23 else "stack-usage.su"
            self.assertEqual(reread.stack_usage_output, expected_stack_usage)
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

    def test_execution_session_resource_manager_can_use_context_callbacks(self) -> None:
        remove_events: list[orc.ResourceRemoveContext] = []
        transfer_events: list[orc.ResourceTransferContext] = []

        jit = orc.LLJITBuilder().create()
        try:
            session = jit.execution_session
            jd = jit.create_jit_dylib("resource_manager_context_events")
            manager = session.register_resource_manager(
                on_remove=remove_events.append,
                on_transfer=transfer_events.append,
                with_context=True,
            )

            source = jd.create_resource_tracker()
            target = jd.create_resource_tracker()
            source_key = source.resource_key
            target_key = target.resource_key

            source.transfer_to(target)
            jd.define_absolute_symbol("resource_managed_context_value", 0x4445, tracker=target)
            target.remove()

            self.assertEqual(len(transfer_events), 1)
            self.assertEqual(transfer_events[0].execution_session, session)
            self.assertEqual(transfer_events[0].jitdylib_name, "resource_manager_context_events")
            self.assertIsNotNone(transfer_events[0].jitdylib)
            self.assertEqual(transfer_events[0].jitdylib.name, "resource_manager_context_events")
            self.assertEqual(transfer_events[0].destination_resource_key, target_key)
            self.assertEqual(transfer_events[0].source_resource_key, source_key)

            self.assertEqual(len(remove_events), 1)
            self.assertEqual(remove_events[0].execution_session, session)
            self.assertEqual(remove_events[0].jitdylib_name, "resource_manager_context_events")
            self.assertIsNotNone(remove_events[0].jitdylib)
            self.assertEqual(remove_events[0].jitdylib.name, "resource_manager_context_events")
            self.assertEqual(remove_events[0].resource_key, target_key)
            manager.unregister()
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

    def test_execution_session_creates_jitdylib_with_platform_setup_path(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            session = jit.execution_session
            jd = session.create_jit_dylib("session_created_jd")

            self.assertEqual(jd.name, "session_created_jd")
            self.assertEqual(session.get_jit_dylib_by_name("session_created_jd").name, "session_created_jd")

            jd.define_absolute_symbol("session_created_value", 0xABBA)
            symbol = jit.lookup(jd, "session_created_value")
            self.assertEqual(symbol.address, 0xABBA)
            self.assertIn("session_created_jd", session.dump())

            with self.assertRaisesRegex(LLVMError, "already exists"):
                session.create_jit_dylib("session_created_jd")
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

    def test_execution_session_error_reporter_receives_reported_errors(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            session = jit.execution_session
            messages: list[str] = []

            session.set_error_reporter(messages.append)
            session.report_error("captured session error")

            self.assertEqual(messages, ["captured session error"])

            replacement_messages: list[str] = []
            session.set_error_reporter(replacement_messages.append)
            session.report_error("replacement session error")

            self.assertEqual(messages, ["captured session error"])
            self.assertEqual(replacement_messages, ["replacement session error"])

            session.clear_error_reporter()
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

    def test_jit_symbol_flags_raw_and_dict_round_trip(self) -> None:
        flags = orc.JITSymbolFlags(
            exported=True,
            weak=True,
            callable=True,
            materialization_side_effects_only=True,
            common=True,
            absolute=True,
            has_error=True,
            target_flags=0xAA,
        )

        raw = flags.to_raw()
        self.assertEqual(raw, 0x7F)

        from_raw = orc.JITSymbolFlags.from_raw(raw, flags.target_flags)
        self.assertTrue(from_raw.exported)
        self.assertTrue(from_raw.weak)
        self.assertTrue(from_raw.callable)
        self.assertTrue(from_raw.materialization_side_effects_only)
        self.assertTrue(from_raw.common)
        self.assertTrue(from_raw.absolute)
        self.assertTrue(from_raw.has_error)
        self.assertEqual(from_raw.target_flags, 0xAA)

        serialized = flags.to_dict()
        self.assertEqual(serialized["raw"], raw)
        self.assertEqual(serialized["target_flags"], 0xAA)
        from_dict = orc.JITSymbolFlags.from_dict(serialized)
        self.assertEqual(from_dict.to_raw(), raw)
        self.assertEqual(from_dict.target_flags, 0xAA)

    def test_absolute_symbols_materialization_unit_descriptor_can_be_defined(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("absolute_descriptor")
            flags = orc.JITSymbolFlags(exported=False, weak=True, callable=True, absolute=True, target_flags=0xAA)
            unit = orc.AbsoluteSymbolsMaterializationUnit(
                {
                    "absolute_descriptor_public": 0x1111,
                    "absolute_descriptor_hidden": orc.JITEvaluatedSymbol(0x2222, flags),
                }
            )

            tracker = jd.define_materialization_unit(unit)

            public = jit.lookup(jd, "absolute_descriptor_public")
            hidden_flags = jit.lookup_flags(
                [(jd, orc.JITDylibLookupFlags.MATCH_ALL_SYMBOLS)],
                ["absolute_descriptor_hidden"],
            )["absolute_descriptor_hidden"]
            self.assertIsInstance(tracker, orc.ResourceTracker)
            self.assertEqual(public.address, 0x1111)
            self.assertFalse(hidden_flags.exported)
            self.assertTrue(hidden_flags.weak)
            self.assertTrue(hidden_flags.callable)
            self.assertTrue(hidden_flags.absolute)
            self.assertEqual(hidden_flags.target_flags, 0xAA)

            tracker.remove()
            with self.assertRaises(SymbolNotFoundError):
                jit.lookup(jd, "absolute_descriptor_public")
        finally:
            jit.close()

    def test_alias_materialization_unit_descriptor_can_be_defined(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("alias_descriptor")
            jd.define_absolute_symbol("alias_descriptor_target", 0xABCD)
            unit = orc.AliasMaterializationUnit({"alias_descriptor_public": "alias_descriptor_target"})

            tracker = jd.define_materialization_unit(unit)

            symbol = jit.lookup(jd, "alias_descriptor_public")
            self.assertIsInstance(tracker, orc.ResourceTracker)
            self.assertEqual(symbol.address, 0xABCD)

            tracker.remove()
            with self.assertRaises(SymbolNotFoundError):
                jit.lookup(jd, "alias_descriptor_public")
            self.assertEqual(jit.lookup(jd, "alias_descriptor_target").address, 0xABCD)
        finally:
            jit.close()

    def test_reexports_materialization_unit_descriptor_can_be_defined(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            source = jit.create_jit_dylib("reexport_descriptor_source")
            target = jit.create_jit_dylib("reexport_descriptor_target")
            source.define_absolute_symbol("reexport_descriptor_source_value", 0xDCBA)
            unit = orc.ReexportsMaterializationUnit(
                source,
                {"reexport_descriptor_public": "reexport_descriptor_source_value"},
            )

            tracker = target.define_materialization_unit(unit)

            symbol = jit.lookup(target, "reexport_descriptor_public")
            self.assertIsInstance(tracker, orc.ResourceTracker)
            self.assertEqual(symbol.address, 0xDCBA)

            tracker.remove()
            with self.assertRaises(SymbolNotFoundError):
                jit.lookup(target, "reexport_descriptor_public")
            self.assertEqual(jit.lookup(source, "reexport_descriptor_source_value").address, 0xDCBA)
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
