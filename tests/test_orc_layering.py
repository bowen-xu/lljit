from __future__ import annotations

import ctypes
import unittest
from pathlib import Path

from lljit import InvalidStateError, LLVMError
from lljit import orc


class ORCLayeringTests(unittest.TestCase):
    def test_orc_module_does_not_import_facade(self) -> None:
        source = Path(orc.__file__).read_text()

        self.assertNotIn("from ..facade", source)
        self.assertNotIn("import lljit.facade", source)
        self.assertNotIn("LLJITOptions", source)

    def test_low_level_builder_owns_codegen_options(self) -> None:
        ir = """
        define i64 @builder_answer() {
        entry:
          ret i64 42
        }
        """

        builder = orc.LLJITBuilder()
        builder.set_codegen_opt_level(2)
        builder.set_platform_setup("inactive")
        builder.set_link_process_symbols_by_default(False)
        jit = builder.create()
        try:
            jd = jit.create_jit_dylib("builder_options")
            module = orc.parse_ir(orc.ThreadSafeContext(), ir, source_name="builder-options.ll")
            jit.add_ir_module(jd, module)
            symbol = jit.lookup(jd, "builder_answer")
            fn = ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)
            self.assertEqual(fn(), 42)
        finally:
            jit.close()

    def test_ir_compile_layer_notify_compiled_observes_module(self) -> None:
        ir = """
        define i64 @notify_compiled_answer() {
        entry:
          ret i64 42
        }
        """
        calls: list[tuple[str, tuple[str, ...]]] = []

        jit = orc.LLJITBuilder().create()
        try:
            jit.ir_compile_layer.set_notify_compiled(lambda module_name, symbols: calls.append((module_name, symbols)))
            jd = jit.create_jit_dylib("notify_compiled")
            module = orc.parse_ir(orc.ThreadSafeContext(), ir, source_name="notify-compiled.ll")
            jit.add_ir_module(jd, module)

            symbol = jit.lookup(jd, "notify_compiled_answer")
            fn = ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)
            self.assertEqual(fn(), 42)

            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][0], "notify-compiled.ll")
            self.assertTrue(any(symbol_name.endswith("notify_compiled_answer") for symbol_name in calls[0][1]))

            jit.ir_compile_layer.set_notify_compiled(None)
        finally:
            jit.close()

    def test_notify_compiled_rejects_non_compile_ir_layer(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            with self.assertRaisesRegex(LLVMError, "IRCompileLayer"):
                jit.ir_transform_layer.set_notify_compiled(lambda _module_name, _symbols: None)
        finally:
            jit.close()

    def test_ir_compile_layer_exposes_borrowed_compiler_handle(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            compiler = jit.ir_compile_layer.compiler

            self.assertEqual(compiler.kind, "IRCompiler")
            self.assertIsInstance(compiler.mangling_options, orc.IRManglingOptions)
            self.assertIsInstance(compiler.mangling_options.emulated_tls, bool)

            compiler.close()
            with self.assertRaises(InvalidStateError):
                _ = compiler.kind

            with self.assertRaisesRegex(LLVMError, "IRCompileLayer"):
                _ = jit.ir_transform_layer.compiler
        finally:
            jit.close()

    def test_ir_compiler_handle_closes_with_owner_engine(self) -> None:
        jit = orc.LLJITBuilder().create()
        compiler = jit.ir_compile_layer.compiler

        jit.close()

        self.assertTrue(compiler.closed)
        with self.assertRaises(InvalidStateError):
            _ = compiler.mangling_options

    def test_layer_describe_returns_stable_diagnostic_snapshots(self) -> None:
        builder = orc.LLJITBuilder()
        builder.set_jit_link_enabled(True)
        jit = builder.create()
        try:
            ir_info = jit.ir_compile_layer.describe()
            self.assertIsInstance(ir_info, orc.IRLayerInfo)
            self.assertEqual(ir_info.kind, "IRCompileLayer")
            self.assertIsInstance(ir_info.clone_to_new_context_on_emit, bool)
            self.assertEqual(ir_info.compiler_kind, "IRCompiler")
            self.assertIsInstance(ir_info.compiler_mangling_options, orc.IRManglingOptions)
            self.assertEqual(ir_info.to_dict()["compiler_kind"], "IRCompiler")
            self.assertIn("emulated_tls", ir_info.to_dict()["compiler_mangling_options"])

            transform_info = jit.ir_transform_layer.describe()
            self.assertEqual(transform_info.kind, "IRTransformLayer")
            self.assertIsNone(transform_info.compiler_kind)
            self.assertIsNone(transform_info.compiler_mangling_options)

            object_info = jit.object_linking_layer.describe()
            self.assertIsInstance(object_info, orc.ObjectLayerInfo)
            self.assertEqual(object_info.kind, "ObjectLayer")
            self.assertIsInstance(object_info.is_jitlink, bool)
            self.assertIsInstance(object_info.plugin_capabilities, orc.ObjectLayerPluginCapabilities)
            self.assertEqual(
                object_info.to_dict()["plugin_capabilities"]["is_object_linking_layer"],
                object_info.plugin_capabilities.is_object_linking_layer,
            )
        finally:
            jit.close()

    def test_ir_transform_callback_can_observe_module_ir(self) -> None:
        ir = """
        define i64 @observed_answer() {
        entry:
          ret i64 7
        }
        """
        calls: list[tuple[str, bytes]] = []

        def transform(name: str, module_ir: bytes) -> None:
            calls.append((name, module_ir))
            return None

        jit = orc.LLJITBuilder().create()
        try:
            jit.set_ir_transform(transform)
            jd = jit.create_jit_dylib("ir_transform_observe")
            module = orc.parse_ir(orc.ThreadSafeContext(), ir, source_name="observe-ir.ll")
            jit.add_ir_module(jd, module)

            symbol = jit.lookup(jd, "observed_answer")
            fn = ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)
            self.assertEqual(fn(), 7)
            self.assertTrue(calls)
            self.assertTrue(any(name == "observe-ir.ll" for name, _module_ir in calls))
            self.assertTrue(any(b"define i64 @observed_answer" in module_ir for _name, module_ir in calls))
        finally:
            jit.close()

    def test_builder_ir_transform_callback_can_replace_module_ir(self) -> None:
        ir = """
        define i64 @rewritten_answer() {
        entry:
          ret i64 1
        }
        """
        calls: list[str] = []

        def transform(name: str, module_ir: bytes) -> bytes:
            calls.append(name)
            return module_ir.replace(b"ret i64 1", b"ret i64 42")

        builder = orc.LLJITBuilder()
        builder.set_ir_transform(transform)
        jit = builder.create()
        try:
            jd = jit.create_jit_dylib("ir_transform_rewrite")
            module = orc.parse_ir(orc.ThreadSafeContext(), ir, source_name="rewrite-ir.ll")
            jit.add_ir_module(jd, module)

            symbol = jit.lookup(jd, "rewritten_answer")
            fn = ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)
            self.assertEqual(fn(), 42)
            self.assertIn("rewrite-ir.ll", calls)
        finally:
            jit.close()

    def test_builder_object_cache_can_reuse_compiled_object(self) -> None:
        compile_ir = """
        define i64 @cached_answer() {
        entry:
          ret i64 42
        }
        """
        stale_ir = compile_ir.replace("ret i64 42", "ret i64 1")

        class MemoryObjectCache:
            def __init__(self) -> None:
                self.objects: dict[str, bytes] = {}
                self.get_calls: list[tuple[str, bytes]] = []
                self.notify_calls: list[tuple[str, bytes, int]] = []

            def get_object(self, name: str, module_ir: bytes) -> bytes | None:
                self.get_calls.append((name, module_ir))
                return self.objects.get(name)

            def notify_object_compiled(self, name: str, module_ir: bytes, object_bytes: bytes) -> None:
                self.notify_calls.append((name, module_ir, len(object_bytes)))
                self.objects[name] = object_bytes

        cache = MemoryObjectCache()

        first_builder = orc.LLJITBuilder()
        first_builder.set_object_cache(cache)
        first_jit = first_builder.create()
        try:
            jd = first_jit.create_jit_dylib("object_cache_first")
            module = orc.parse_ir(orc.ThreadSafeContext(), compile_ir, source_name="cached-answer.ll")
            first_jit.add_ir_module(jd, module)
            symbol = first_jit.lookup(jd, "cached_answer")
            fn = ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)
            self.assertEqual(fn(), 42)
            self.assertIn("cached-answer.ll", cache.objects)
            self.assertTrue(cache.notify_calls)
        finally:
            first_jit.close()

        second_builder = orc.LLJITBuilder()
        second_builder.set_object_cache(cache)
        second_jit = second_builder.create()
        try:
            jd = second_jit.create_jit_dylib("object_cache_second")
            module = orc.parse_ir(orc.ThreadSafeContext(), stale_ir, source_name="cached-answer.ll")
            second_jit.add_ir_module(jd, module)
            symbol = second_jit.lookup(jd, "cached_answer")
            fn = ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)
            self.assertEqual(fn(), 42)
            self.assertGreaterEqual(len(cache.get_calls), 2)
        finally:
            second_jit.close()

    def test_lazy_builder_object_cache_can_reuse_compiled_object(self) -> None:
        compile_ir = """
        define i64 @lazy_cached_answer() {
        entry:
          ret i64 52
        }
        """
        stale_ir = compile_ir.replace("ret i64 52", "ret i64 2")

        class MemoryObjectCache:
            def __init__(self) -> None:
                self.objects: dict[str, bytes] = {}
                self.get_calls: list[tuple[str, bytes]] = []
                self.notify_calls: list[tuple[str, bytes, int]] = []

            def get_object(self, name: str, module_ir: bytes) -> bytes | None:
                self.get_calls.append((name, module_ir))
                return self.objects.get(name)

            def notify_object_compiled(self, name: str, module_ir: bytes, object_bytes: bytes) -> None:
                self.notify_calls.append((name, module_ir, len(object_bytes)))
                self.objects[name] = object_bytes

        cache = MemoryObjectCache()

        first_builder = orc.LLLazyJITBuilder().set_lazy_partition_function("compile-whole-module")
        first_builder.set_object_cache(cache)
        first_jit = first_builder.create()
        try:
            jd = first_jit.create_jit_dylib("lazy_object_cache_first")
            first_jit.add_lazy_ir(jd, compile_ir, source_name="lazy-cached-answer.ll")
            symbol = first_jit.lookup(jd, "lazy_cached_answer")
            fn = ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)
            self.assertEqual(fn(), 52)
            self.assertIn("lazy-cached-answer.ll", cache.objects)
            self.assertTrue(cache.notify_calls)
        finally:
            first_jit.close()

        second_builder = orc.LLLazyJITBuilder().set_lazy_partition_function("compile-whole-module")
        second_builder.set_object_cache(cache)
        second_jit = second_builder.create()
        try:
            jd = second_jit.create_jit_dylib("lazy_object_cache_second")
            second_jit.add_lazy_ir(jd, stale_ir, source_name="lazy-cached-answer.ll")
            symbol = second_jit.lookup(jd, "lazy_cached_answer")
            fn = ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)
            self.assertEqual(fn(), 52)
            self.assertGreaterEqual(len(cache.get_calls), 2)
        finally:
            second_jit.close()


if __name__ == "__main__":
    unittest.main()
