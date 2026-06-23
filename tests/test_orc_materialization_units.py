from __future__ import annotations

import ctypes
import unittest

from lljit import InvalidStateError
from lljit import LLVMError
from lljit import MaterializationError
from lljit import orc


class ORCMaterializationUnitTests(unittest.TestCase):
    def test_materialization_unit_descriptors_expose_static_symbol_info(self) -> None:
        custom_flags = orc.JITSymbolFlags(exported=True, callable=True, absolute=True, target_flags=9)
        custom = orc.CustomMaterializationUnit(
            {"custom_info": custom_flags},
            lambda context: {},
            unit_name="custom-info-unit",
            initializer_symbol="custom_info",
            materialize_requested_only=True,
        )
        lazy = orc.LazyAbsoluteSymbolsMaterializationUnit(
            ["lazy_info"],
            lambda _name, _symbols: {},
            exported=False,
            weak=True,
            mangle=False,
        )
        absolute = orc.AbsoluteSymbolsMaterializationUnit({"absolute_info": 0x1234})

        custom_info = custom.describe()
        lazy_info = lazy.describe()
        absolute_info = absolute.describe()

        self.assertIsInstance(custom_info, orc.MaterializationUnitInfo)
        self.assertEqual(custom_info.kind, "CustomMaterializationUnit")
        self.assertEqual(custom_info.symbols, ("custom_info",))
        self.assertEqual(custom_info.unit_name, "custom-info-unit")
        self.assertEqual(custom_info.initializer_symbol, "custom_info")
        self.assertTrue(custom_info.materialize_requested_only)
        self.assertEqual(custom_info.flags_for("custom_info").target_flags, 9)
        self.assertEqual(custom_info.to_dict()["symbol_flags"]["custom_info"]["target_flags"], 9)

        self.assertEqual(lazy_info.symbols, ("lazy_info",))
        self.assertFalse(lazy_info.flags_for("lazy_info").exported)
        self.assertTrue(lazy_info.flags_for("lazy_info").weak)
        self.assertFalse(lazy_info.mangle)

        self.assertEqual(absolute_info.symbols, ("absolute_info",))
        self.assertTrue(absolute_info.flags_for("absolute_info").absolute)
        with self.assertRaises(KeyError):
            absolute_info.flags_for("missing_info")

    def test_alias_and_reexport_descriptors_expose_source_symbol_info(self) -> None:
        explicit_flags = orc.JITSymbolFlags(exported=False, weak=True, callable=True)
        alias = orc.AliasMaterializationUnit(
            {"alias_info": ("target_info", explicit_flags)},
            exported=True,
            weak=False,
        )

        jit = orc.LLJITBuilder().create()
        try:
            source = jit.create_jit_dylib("reexport_source_info")
            reexport = orc.ReexportsMaterializationUnit(
                source,
                {"reexport_info": "source_info"},
                match_all_symbols=True,
            )

            alias_info = alias.describe()
            reexport_info = reexport.describe()

            self.assertEqual(alias_info.symbols, ("alias_info",))
            self.assertEqual(alias_info.source_symbols, ("target_info",))
            self.assertFalse(alias_info.flags_for("alias_info").exported)
            self.assertTrue(alias_info.flags_for("alias_info").weak)

            self.assertEqual(reexport_info.symbols, ("reexport_info",))
            self.assertEqual(reexport_info.source_symbols, ("source_info",))
            self.assertEqual(reexport_info.source_jitdylib, "reexport_source_info")
            self.assertTrue(reexport_info.match_all_symbols)
        finally:
            jit.close()

    def test_ir_and_object_descriptors_report_unknown_static_symbols(self) -> None:
        ir = """
        define i64 @descriptor_unknown_answer() {
        entry:
          ret i64 1
        }
        """
        module = orc.parse_ir(orc.ThreadSafeContext(), ir, source_name="descriptor-unknown.ll")
        ir_unit = orc.BasicIRLayerMaterializationUnit(module)
        object_unit = orc.BasicObjectLayerMaterializationUnit(b"not-an-object", object_name="unknown.o")

        ir_info = ir_unit.describe()
        object_info = object_unit.describe()

        self.assertFalse(ir_info.has_static_symbol_info)
        self.assertEqual(ir_info.symbols, ())
        self.assertFalse(object_info.has_static_symbol_info)
        self.assertEqual(object_info.object_name, "unknown.o")

    def test_define_ir_materialization_unit_materializes_module(self) -> None:
        ir = """
        define i64 @ir_mu_answer() {
        entry:
          ret i64 86
        }
        """

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("ir_materialization_unit")
            module = orc.parse_ir(orc.ThreadSafeContext(), ir, source_name="ir-mu-answer.ll")

            tracker = jd.define_ir_materialization_unit(module)

            self.assertTrue(module.consumed)
            symbol = jit.lookup(jd, "ir_mu_answer")
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)(), 86)

            tracker.remove()
            with self.assertRaises(LLVMError):
                jit.lookup(jd, "ir_mu_answer")
        finally:
            jit.close()

    def test_basic_ir_materialization_unit_descriptor_can_be_defined(self) -> None:
        ir = """
        define i64 @ir_descriptor_answer() {
        entry:
          ret i64 87
        }
        """

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("ir_descriptor_materialization_unit")
            module = orc.parse_ir(orc.ThreadSafeContext(), ir, source_name="ir-descriptor-answer.ll")
            unit = orc.BasicIRLayerMaterializationUnit(module)

            tracker = jit.define_materialization_unit(jd, unit)

            self.assertIsInstance(tracker, orc.ResourceTracker)
            self.assertTrue(module.consumed)
            symbol = jit.lookup(jd, "ir_descriptor_answer")
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)(), 87)
        finally:
            jit.close()

    def test_custom_materialization_unit_materializes_with_context(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        host_answer = callback_type(lambda: 77)
        host_answer_address = ctypes.cast(host_answer, ctypes.c_void_p).value
        self.assertIsNotNone(host_answer_address)
        contexts: list[orc.MaterializationContext] = []

        def materialize(context: orc.MaterializationContext) -> dict[str, int]:
            contexts.append(context)
            self.assertEqual(context.unit_name, "custom-unit")
            self.assertEqual(context.target_jitdylib_name, "custom_materialization")
            self.assertEqual(context.symbols, ("custom_answer",))
            self.assertEqual(context.requested_symbols, ("custom_answer",))
            self.assertIs(context.target_jitdylib, jd)
            return {"custom_answer": int(host_answer_address)}

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("custom_materialization")
            jd.define_custom_materialization_unit(
                {"custom_answer": orc.JITSymbolFlags(exported=True, callable=True, absolute=True)},
                materialize,
                unit_name="custom-unit",
            )

            symbol = jit.lookup(jd, "custom_answer")
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)(), 77)
            self.assertEqual(len(contexts), 1)

            with self.assertRaises(InvalidStateError):
                contexts[0].define_absolute_symbol("custom_answer", int(host_answer_address))
        finally:
            jit.close()

    def test_custom_materialization_unit_descriptor_can_be_defined(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        host_answer = callback_type(lambda: 78)
        host_answer_address = ctypes.cast(host_answer, ctypes.c_void_p).value
        self.assertIsNotNone(host_answer_address)

        def materialize(context: orc.MaterializationContext) -> dict[str, int]:
            self.assertEqual(context.unit_name, "custom-descriptor-unit")
            self.assertEqual(context.symbols, ("custom_descriptor_answer",))
            return {"custom_descriptor_answer": int(host_answer_address)}

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("custom_descriptor_materialization")
            unit = orc.CustomMaterializationUnit(
                ["custom_descriptor_answer"],
                materialize,
                unit_name="custom-descriptor-unit",
            )

            tracker = jd.define_materialization_unit(unit)
            symbol = jit.lookup(jd, "custom_descriptor_answer")

            self.assertIsInstance(tracker, orc.ResourceTracker)
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)(), 78)
        finally:
            jit.close()

    def test_custom_materialization_unit_can_materialize_requested_symbol_only(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        first_answer = callback_type(lambda: 81)
        second_answer = callback_type(lambda: 82)
        first_address = ctypes.cast(first_answer, ctypes.c_void_p).value
        second_address = ctypes.cast(second_answer, ctypes.c_void_p).value
        self.assertIsNotNone(first_address)
        self.assertIsNotNone(second_address)
        calls: list[tuple[str, ...]] = []

        def materialize(context: orc.MaterializationContext) -> dict[str, int]:
            calls.append(context.requested_symbols)
            if context.requested_symbols == ("custom_first",):
                return {"custom_first": int(first_address)}
            if context.requested_symbols == ("custom_second",):
                return {"custom_second": int(second_address)}
            raise AssertionError(f"unexpected requested symbols: {context.requested_symbols!r}")

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("custom_requested_only")
            jd.define_custom_materialization_unit(
                ["custom_first", "custom_second"],
                materialize,
                unit_name="custom-requested-only",
                materialize_requested_only=True,
            )

            first_symbol = jit.lookup(jd, "custom_first")
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(first_symbol.address)(), 81)
            self.assertEqual(calls, [("custom_first",)])

            second_symbol = jit.lookup(jd, "custom_second")
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(second_symbol.address)(), 82)
            self.assertEqual(calls, [("custom_first",), ("custom_second",)])
        finally:
            jit.close()

    def test_custom_materialization_unit_can_define_materializing_symbols(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        primary_answer = callback_type(lambda: 83)
        extra_answer = callback_type(lambda: 84)
        primary_address = ctypes.cast(primary_answer, ctypes.c_void_p).value
        extra_address = ctypes.cast(extra_answer, ctypes.c_void_p).value
        self.assertIsNotNone(primary_address)
        self.assertIsNotNone(extra_address)
        contexts: list[orc.MaterializationContext] = []

        extra_flags = orc.JITSymbolFlags(exported=True, weak=False, callable=True, absolute=True)

        def materialize(context: orc.MaterializationContext) -> None:
            contexts.append(context)
            context.define_materializing_symbols({"custom_extra": extra_flags})
            context.define_absolute_symbols(
                {
                    "custom_primary": int(primary_address),
                    "custom_extra": orc.JITEvaluatedSymbol(int(extra_address), extra_flags),
                }
            )

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("custom_define_materializing")
            jd.define_custom_materialization_unit(["custom_primary"], materialize, unit_name="custom-define-materializing")

            primary_symbol = jit.lookup(jd, "custom_primary")
            extra_symbol = jit.lookup(jd, "custom_extra")

            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(primary_symbol.address)(), 83)
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(extra_symbol.address)(), 84)
            self.assertTrue(extra_symbol.flags.exported)
            self.assertTrue(extra_symbol.flags.callable)
            self.assertTrue(extra_symbol.flags.absolute)
            self.assertEqual(len(contexts), 1)
            with self.assertRaises(InvalidStateError):
                contexts[0].define_materializing_symbols(["too_late"])
        finally:
            jit.close()

    def test_lazy_absolute_symbols_materialize_on_lookup(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        host_answer = callback_type(lambda: 42)
        host_answer_address = ctypes.cast(host_answer, ctypes.c_void_p).value
        self.assertIsNotNone(host_answer_address)
        calls: list[tuple[str, tuple[str, ...]]] = []

        def materialize(unit_name: str, symbols: tuple[str, ...]) -> dict[str, int]:
            calls.append((unit_name, symbols))
            return {"lazy_answer": int(host_answer_address)}

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lazy_absolute")
            jd.define_lazy_absolute_symbols(["lazy_answer"], materialize, unit_name="lazy-unit")

            self.assertEqual(calls, [])
            symbol = jit.lookup(jd, "lazy_answer")
            fn = ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)
            self.assertEqual(fn(), 42)
            self.assertEqual(calls, [("lazy-unit", ("lazy_answer",))])
            self.assertTrue(symbol.flags.exported)
            self.assertTrue(symbol.flags.absolute)
        finally:
            jit.close()

    def test_lazy_absolute_materialization_unit_descriptor_can_be_defined(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        host_answer = callback_type(lambda: 43)
        host_answer_address = ctypes.cast(host_answer, ctypes.c_void_p).value
        self.assertIsNotNone(host_answer_address)

        def materialize(context: orc.MaterializationContext) -> dict[str, int]:
            self.assertEqual(context.unit_name, "lazy-descriptor-unit")
            self.assertEqual(context.requested_symbols, ("lazy_descriptor_answer",))
            return {"lazy_descriptor_answer": int(host_answer_address)}

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lazy_descriptor_materialization")
            unit = orc.LazyAbsoluteSymbolsMaterializationUnit(
                ["lazy_descriptor_answer"],
                materialize,
                unit_name="lazy-descriptor-unit",
                with_context=True,
            )

            tracker = jit.define_materialization_unit(jd, unit)
            symbol = jit.lookup(jd, "lazy_descriptor_answer")

            self.assertIsInstance(tracker, orc.ResourceTracker)
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)(), 43)
        finally:
            jit.close()

    def test_lazy_absolute_symbol_missing_result_fails_lookup(self) -> None:
        calls: list[tuple[str, tuple[str, ...]]] = []

        def materialize(unit_name: str, symbols: tuple[str, ...]) -> dict[str, int]:
            calls.append((unit_name, symbols))
            return {}

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lazy_absolute_missing")
            jd.define_lazy_absolute_symbols(["missing_lazy"], materialize, unit_name="missing-unit")

            with self.assertRaises(MaterializationError):
                jit.lookup(jd, "missing_lazy")
            self.assertEqual(calls, [("missing-unit", ("missing_lazy",))])
        finally:
            jit.close()

    def test_lazy_absolute_context_reports_requested_symbols(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        first_answer = callback_type(lambda: 41)
        second_answer = callback_type(lambda: 42)
        first_address = ctypes.cast(first_answer, ctypes.c_void_p).value
        second_address = ctypes.cast(second_answer, ctypes.c_void_p).value
        self.assertIsNotNone(first_address)
        self.assertIsNotNone(second_address)
        contexts: list[orc.MaterializationContext] = []

        def materialize(context: orc.MaterializationContext) -> dict[str, int]:
            contexts.append(context)
            return {
                "lazy_first": int(first_address),
                "lazy_second": int(second_address),
            }

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lazy_absolute_context")
            jd.define_lazy_absolute_symbols(
                ["lazy_first", "lazy_second"],
                materialize,
                unit_name="context-unit",
                with_context=True,
            )

            symbol = jit.lookup(jd, "lazy_first")
            fn = ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)

            self.assertEqual(fn(), 41)
            self.assertEqual(len(contexts), 1)
            self.assertEqual(contexts[0].unit_name, "context-unit")
            self.assertEqual(contexts[0].target_jitdylib_name, "lazy_absolute_context")
            self.assertIs(contexts[0].target_jitdylib, jd)
            self.assertIs(contexts[0].execution_session, jit.execution_session)
            self.assertEqual(contexts[0].execution_session.intern("lazy_first"), "lazy_first")
            self.assertEqual(set(contexts[0].symbols), {"lazy_first", "lazy_second"})
            self.assertEqual(contexts[0].requested_symbols, ("lazy_first",))
            self.assertIsNone(contexts[0].initializer_symbol)
        finally:
            jit.close()

    def test_materialization_context_exposes_symbol_flag_queries(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        host_answer = callback_type(lambda: 43)
        side_answer = callback_type(lambda: 45)
        host_answer_address = ctypes.cast(host_answer, ctypes.c_void_p).value
        side_answer_address = ctypes.cast(side_answer, ctypes.c_void_p).value
        self.assertIsNotNone(host_answer_address)
        self.assertIsNotNone(side_answer_address)
        contexts: list[orc.MaterializationContext] = []

        first_flags = orc.JITSymbolFlags(exported=True, weak=False, callable=True, absolute=True)
        second_flags = orc.JITSymbolFlags(exported=False, weak=True, callable=True, absolute=True, target_flags=7)

        def materialize(context: orc.MaterializationContext) -> dict[str, int]:
            contexts.append(context)
            self.assertTrue(context.has_symbol("lazy_flag_query_first"))
            self.assertTrue(context.has_symbol("lazy_flag_query_second"))
            self.assertFalse(context.has_symbol("lazy_flag_query_missing"))
            self.assertTrue(context.is_symbol_requested("lazy_flag_query_first"))
            self.assertFalse(context.is_symbol_requested("lazy_flag_query_second"))
            self.assertTrue(context.symbol_flags_for("lazy_flag_query_first").exported)
            self.assertFalse(context.symbol_flags_for("lazy_flag_query_second").exported)
            self.assertTrue(context.symbol_flags_for("lazy_flag_query_second").weak)
            self.assertEqual(context.symbol_flags_for("lazy_flag_query_second").target_flags, 7)
            self.assertEqual(
                context.requested_symbol_flags_for("lazy_flag_query_first"),
                context.symbol_flags_for("lazy_flag_query_first"),
            )
            with self.assertRaisesRegex(KeyError, "does not cover"):
                context.symbol_flags_for("lazy_flag_query_missing")
            with self.assertRaisesRegex(KeyError, "did not request"):
                context.requested_symbol_flags_for("lazy_flag_query_second")
            return {
                "lazy_flag_query_first": int(host_answer_address),
                "lazy_flag_query_second": int(side_answer_address),
            }

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lazy_absolute_flag_queries")
            jd.define_lazy_absolute_symbols(
                {
                    "lazy_flag_query_first": first_flags,
                    "lazy_flag_query_second": second_flags,
                },
                materialize,
                unit_name="flag-query-unit",
                with_context=True,
            )

            symbol = jit.lookup(jd, "lazy_flag_query_first")
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)(), 43)
            self.assertEqual(len(contexts), 1)
            with self.assertRaises(InvalidStateError):
                contexts[0].define_absolute_symbol("lazy_flag_query_first", int(host_answer_address))
            self.assertEqual(contexts[0].symbol_flags_for("lazy_flag_query_second").target_flags, 7)
        finally:
            jit.close()

    def test_lazy_absolute_context_reports_initializer_symbol(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        host_answer = callback_type(lambda: 44)
        host_answer_address = ctypes.cast(host_answer, ctypes.c_void_p).value
        self.assertIsNotNone(host_answer_address)
        contexts: list[orc.MaterializationContext] = []

        def materialize(context: orc.MaterializationContext) -> dict[str, int]:
            contexts.append(context)
            return {
                "lazy_initializer": 0x1111,
                "lazy_initialized_value": int(host_answer_address),
            }

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lazy_absolute_initializer")
            jd.define_lazy_absolute_symbols(
                ["lazy_initializer", "lazy_initialized_value"],
                materialize,
                unit_name="initializer-unit",
                with_context=True,
                initializer_symbol="lazy_initializer",
            )

            symbol = jit.lookup(jd, "lazy_initialized_value")

            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)(), 44)
            self.assertEqual(len(contexts), 1)
            self.assertEqual(contexts[0].initializer_symbol, "lazy_initializer")
            self.assertIn("lazy_initializer", contexts[0].symbols)
            self.assertIn("lazy_initializer", contexts[0].symbol_flags)
        finally:
            jit.close()

    def test_lazy_absolute_initializer_symbol_must_be_declared(self) -> None:
        def materialize(_unit_name: str, _symbols: tuple[str, ...]) -> dict[str, int]:
            return {"lazy_declared": 0x1111}

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lazy_absolute_bad_initializer")
            with self.assertRaisesRegex(LLVMError, "initializer symbol"):
                jd.define_lazy_absolute_symbols(
                    ["lazy_declared"],
                    materialize,
                    initializer_symbol="lazy_missing_initializer",
                )
        finally:
            jit.close()

    def test_lazy_absolute_callback_can_return_symbol_flags(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        host_answer = callback_type(lambda: 42)
        host_answer_address = ctypes.cast(host_answer, ctypes.c_void_p).value
        self.assertIsNotNone(host_answer_address)

        def materialize(context: orc.MaterializationContext) -> dict[str, int]:
            self.assertEqual(context.requested_symbols, ("lazy_flagged",))
            self.assertEqual(set(context.symbol_flags), {"lazy_flagged"})
            self.assertEqual(set(context.requested_symbol_flags), {"lazy_flagged"})
            self.assertFalse(context.symbol_flags["lazy_flagged"].exported)
            self.assertTrue(context.symbol_flags["lazy_flagged"].weak)
            self.assertTrue(context.symbol_flags["lazy_flagged"].callable)
            self.assertTrue(context.symbol_flags["lazy_flagged"].absolute)
            self.assertFalse(context.requested_symbol_flags["lazy_flagged"].exported)
            self.assertTrue(context.requested_symbol_flags["lazy_flagged"].weak)
            return {"lazy_flagged": int(host_answer_address)}

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lazy_absolute_flags")
            jd.define_lazy_absolute_symbols(
                {"lazy_flagged": orc.JITSymbolFlags(exported=False, weak=True, callable=True, absolute=True)},
                materialize,
                unit_name="flags-unit",
                with_context=True,
            )

            symbols = jit.lookup_many_ex(
                [
                    (
                        jd,
                        orc.JITDylibLookupFlags.MATCH_ALL_SYMBOLS,
                    )
                ],
                ["lazy_flagged"],
            )
            symbol = symbols["lazy_flagged"]

            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)(), 42)
            self.assertFalse(symbol.flags.exported)
            self.assertTrue(symbol.flags.weak)
            self.assertTrue(symbol.flags.callable)
            self.assertTrue(symbol.flags.absolute)
        finally:
            jit.close()

    def test_materialization_context_can_define_absolute_symbols_imperatively(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        host_answer = callback_type(lambda: 43)
        host_answer_address = ctypes.cast(host_answer, ctypes.c_void_p).value
        self.assertIsNotNone(host_answer_address)
        contexts: list[orc.MaterializationContext] = []

        def materialize(context: orc.MaterializationContext) -> None:
            contexts.append(context)
            context.define_absolute_symbol(
                "lazy_imperative",
                int(host_answer_address),
                orc.JITSymbolFlags(exported=True, weak=False, callable=True, absolute=True),
            )

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lazy_absolute_imperative")
            jd.define_lazy_absolute_symbols(["lazy_imperative"], materialize, with_context=True)

            symbol = jit.lookup(jd, "lazy_imperative")

            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)(), 43)
            self.assertTrue(symbol.flags.exported)
            self.assertTrue(symbol.flags.callable)
            self.assertTrue(symbol.flags.absolute)
            with self.assertRaises(InvalidStateError):
                contexts[0].define_absolute_symbol("too_late", 0)
        finally:
            jit.close()

    def test_materialization_context_can_define_materializing_symbols(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        primary_answer = callback_type(lambda: 45)
        extra_answer = callback_type(lambda: 46)
        primary_address = ctypes.cast(primary_answer, ctypes.c_void_p).value
        extra_address = ctypes.cast(extra_answer, ctypes.c_void_p).value
        self.assertIsNotNone(primary_address)
        self.assertIsNotNone(extra_address)
        contexts: list[orc.MaterializationContext] = []

        extra_flags = orc.JITSymbolFlags(exported=True, weak=False, callable=True, absolute=True)

        def materialize(context: orc.MaterializationContext) -> None:
            contexts.append(context)
            context.define_materializing_symbol("lazy_runtime_extra", extra_flags)
            context.define_absolute_symbols(
                {
                    "lazy_runtime_primary": int(primary_address),
                    "lazy_runtime_extra": orc.JITEvaluatedSymbol(int(extra_address), extra_flags),
                }
            )

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lazy_absolute_define_materializing")
            jd.define_lazy_absolute_symbols(["lazy_runtime_primary"], materialize, with_context=True)

            primary_symbol = jit.lookup(jd, "lazy_runtime_primary")
            extra_symbol = jit.lookup(jd, "lazy_runtime_extra")

            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(primary_symbol.address)(), 45)
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(extra_symbol.address)(), 46)
            self.assertTrue(extra_symbol.flags.exported)
            self.assertTrue(extra_symbol.flags.callable)
            self.assertTrue(extra_symbol.flags.absolute)
            with self.assertRaises(InvalidStateError):
                contexts[0].define_materializing_symbol("too_late")
        finally:
            jit.close()

    def test_materialization_context_can_add_emitted_dependencies(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        dependent_answer = callback_type(lambda: 47)
        dependent_address = ctypes.cast(dependent_answer, ctypes.c_void_p).value
        self.assertIsNotNone(dependent_address)
        contexts: list[orc.MaterializationContext] = []

        def materialize(context: orc.MaterializationContext) -> None:
            contexts.append(context)
            context.add_emitted_dependency(["lazy_dependent_value"], dependency_jd, ["dependency_anchor"])
            context.define_absolute_symbol("lazy_dependent_value", int(dependent_address))

        jit = orc.LLJITBuilder().create()
        try:
            dependency_jd = jit.create_jit_dylib("lazy_absolute_dependency_source")
            dependency_jd.define_absolute_symbol("dependency_anchor", 0x1111)
            self.assertEqual(jit.lookup(dependency_jd, "dependency_anchor").address, 0x1111)
            jd = jit.create_jit_dylib("lazy_absolute_dependency")
            jd.define_lazy_absolute_symbols(["lazy_dependent_value"], materialize, with_context=True)

            symbol = jit.lookup(jd, "lazy_dependent_value")

            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)(), 47)
            with self.assertRaises(InvalidStateError):
                contexts[0].add_emitted_dependency(["too_late"], dependency_jd, ["dependency_anchor"])
        finally:
            jit.close()

    def test_materialization_context_can_add_emitted_dependency_for_all(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        first_answer = callback_type(lambda: 69)
        second_answer = callback_type(lambda: 70)
        first_address = ctypes.cast(first_answer, ctypes.c_void_p).value
        second_address = ctypes.cast(second_answer, ctypes.c_void_p).value
        self.assertIsNotNone(first_address)
        self.assertIsNotNone(second_address)
        contexts: list[orc.MaterializationContext] = []

        def materialize(context: orc.MaterializationContext) -> None:
            contexts.append(context)
            context.add_emitted_dependency_for_all(dependency_jd, ["dependency_anchor_all"])
            context.define_absolute_symbols(
                {
                    "lazy_dependency_all_first": int(first_address),
                    "lazy_dependency_all_second": int(second_address),
                }
            )

        jit = orc.LLJITBuilder().create()
        try:
            dependency_jd = jit.create_jit_dylib("lazy_absolute_dependency_all_source")
            dependency_jd.define_absolute_symbol("dependency_anchor_all", 0x2222)
            self.assertEqual(jit.lookup(dependency_jd, "dependency_anchor_all").address, 0x2222)
            jd = jit.create_jit_dylib("lazy_absolute_dependency_all")
            jd.define_lazy_absolute_symbols(
                ["lazy_dependency_all_first", "lazy_dependency_all_second"],
                materialize,
                with_context=True,
            )

            first_symbol = jit.lookup(jd, "lazy_dependency_all_first")
            second_symbol = jit.lookup(jd, "lazy_dependency_all_second")

            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(first_symbol.address)(), 69)
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(second_symbol.address)(), 70)
            with self.assertRaises(InvalidStateError):
                contexts[0].add_emitted_dependency_for_all(dependency_jd, ["dependency_anchor_all"])
        finally:
            jit.close()

    def test_materialization_context_can_fail_imperatively(self) -> None:
        contexts: list[orc.MaterializationContext] = []

        def materialize(context: orc.MaterializationContext) -> None:
            contexts.append(context)
            context.fail("imperative failure")

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lazy_absolute_imperative_fail")
            jd.define_lazy_absolute_symbols(["lazy_failure"], materialize, with_context=True)

            with self.assertRaises(MaterializationError):
                jit.lookup(jd, "lazy_failure")
            with self.assertRaises(InvalidStateError):
                contexts[0].fail("too late")
        finally:
            jit.close()

    def test_lazy_absolute_requested_only_keeps_unrequested_symbols_lazy(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        first_answer = callback_type(lambda: 41)
        second_answer = callback_type(lambda: 42)
        first_address = ctypes.cast(first_answer, ctypes.c_void_p).value
        second_address = ctypes.cast(second_answer, ctypes.c_void_p).value
        self.assertIsNotNone(first_address)
        self.assertIsNotNone(second_address)
        contexts: list[orc.MaterializationContext] = []

        def materialize(context: orc.MaterializationContext) -> dict[str, int]:
            contexts.append(context)
            if context.requested_symbols == ("lazy_first",):
                return {"lazy_first": int(first_address)}
            if context.requested_symbols == ("lazy_second",):
                return {"lazy_second": int(second_address)}
            self.fail(f"unexpected requested symbols: {context.requested_symbols!r}")

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lazy_absolute_requested_only")
            jd.define_lazy_absolute_symbols(
                ["lazy_first", "lazy_second"],
                materialize,
                unit_name="requested-only-unit",
                with_context=True,
                materialize_requested_only=True,
            )

            first_symbol = jit.lookup(jd, "lazy_first")
            first_fn = ctypes.CFUNCTYPE(ctypes.c_int64)(first_symbol.address)
            self.assertEqual(first_fn(), 41)

            self.assertEqual(len(contexts), 1)
            self.assertEqual(contexts[0].symbols, ("lazy_first",))
            self.assertEqual(contexts[0].requested_symbols, ("lazy_first",))

            second_symbol = jit.lookup(jd, "lazy_second")
            second_fn = ctypes.CFUNCTYPE(ctypes.c_int64)(second_symbol.address)
            self.assertEqual(second_fn(), 42)

            self.assertEqual(len(contexts), 2)
            self.assertEqual(contexts[1].symbols, ("lazy_second",))
            self.assertEqual(contexts[1].requested_symbols, ("lazy_second",))
        finally:
            jit.close()

    def test_materialization_context_can_defer_unrequested_symbols(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        first_answer = callback_type(lambda: 51)
        second_answer = callback_type(lambda: 52)
        first_address = ctypes.cast(first_answer, ctypes.c_void_p).value
        second_address = ctypes.cast(second_answer, ctypes.c_void_p).value
        self.assertIsNotNone(first_address)
        self.assertIsNotNone(second_address)
        contexts: list[orc.MaterializationContext] = []

        def materialize(context: orc.MaterializationContext) -> dict[str, int]:
            contexts.append(context)
            requested = set(context.requested_symbols)
            if requested == {"lazy_defer_first"}:
                self.assertEqual(set(context.symbols), {"lazy_defer_first", "lazy_defer_second"})
                context.defer_symbols(["lazy_defer_second"])
                return {"lazy_defer_first": int(first_address)}
            if requested == {"lazy_defer_second"}:
                self.assertEqual(set(context.symbols), {"lazy_defer_second"})
                return {"lazy_defer_second": int(second_address)}
            self.fail(f"unexpected requested symbols: {context.requested_symbols!r}")

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lazy_absolute_defer")
            jd.define_lazy_absolute_symbols(
                ["lazy_defer_first", "lazy_defer_second"],
                materialize,
                unit_name="defer-unit",
                with_context=True,
            )

            first_symbol = jit.lookup(jd, "lazy_defer_first")
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(first_symbol.address)(), 51)
            self.assertEqual(len(contexts), 1)

            second_symbol = jit.lookup(jd, "lazy_defer_second")
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(second_symbol.address)(), 52)
            self.assertEqual(len(contexts), 2)
            with self.assertRaises(InvalidStateError):
                contexts[0].defer_symbols(["lazy_defer_second"])
        finally:
            jit.close()

    def test_materialization_context_can_replace_symbols_with_absolute_unit(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        primary_answer = callback_type(lambda: 53)
        replacement_answer = callback_type(lambda: 54)
        primary_address = ctypes.cast(primary_answer, ctypes.c_void_p).value
        replacement_address = ctypes.cast(replacement_answer, ctypes.c_void_p).value
        self.assertIsNotNone(primary_address)
        self.assertIsNotNone(replacement_address)
        contexts: list[orc.MaterializationContext] = []
        replacement_flags = orc.JITSymbolFlags(exported=False, weak=True, callable=True, absolute=True)

        def materialize(context: orc.MaterializationContext) -> dict[str, int]:
            contexts.append(context)
            self.assertEqual(set(context.symbols), {"lazy_replace_primary", "lazy_replace_secondary"})
            self.assertEqual(context.requested_symbols, ("lazy_replace_primary",))
            context.replace_absolute_symbol(
                "lazy_replace_secondary",
                int(replacement_address),
                replacement_flags,
            )
            return {"lazy_replace_primary": int(primary_address)}

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lazy_absolute_replace")
            jd.define_lazy_absolute_symbols(
                {
                    "lazy_replace_primary": orc.JITSymbolFlags(exported=True, callable=True, absolute=True),
                    "lazy_replace_secondary": replacement_flags,
                },
                materialize,
                unit_name="replace-unit",
                with_context=True,
            )

            primary_symbol = jit.lookup(jd, "lazy_replace_primary")
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(primary_symbol.address)(), 53)
            self.assertEqual(len(contexts), 1)

            replacement_symbol = jit.lookup_many_ex(
                [(jd, orc.JITDylibLookupFlags.MATCH_ALL_SYMBOLS)],
                ["lazy_replace_secondary"],
            )["lazy_replace_secondary"]
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(replacement_symbol.address)(), 54)
            self.assertFalse(replacement_symbol.flags.exported)
            self.assertTrue(replacement_symbol.flags.weak)
            self.assertTrue(replacement_symbol.flags.callable)
            self.assertTrue(replacement_symbol.flags.absolute)
            self.assertEqual(len(contexts), 1)
            with self.assertRaises(InvalidStateError):
                contexts[0].replace_absolute_symbol("lazy_replace_secondary", int(replacement_address))
        finally:
            jit.close()

    def test_materialization_context_can_delegate_unrequested_absolute_symbols(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        primary_answer = callback_type(lambda: 61)
        delegated_answer = callback_type(lambda: 62)
        primary_address = ctypes.cast(primary_answer, ctypes.c_void_p).value
        delegated_address = ctypes.cast(delegated_answer, ctypes.c_void_p).value
        self.assertIsNotNone(primary_address)
        self.assertIsNotNone(delegated_address)
        calls: list[tuple[str, ...]] = []
        delegated_flags = orc.JITSymbolFlags(exported=True, weak=False, callable=True, absolute=True)

        def materialize(context: orc.MaterializationContext) -> dict[str, int]:
            calls.append(context.requested_symbols)
            self.assertEqual(set(context.symbols), {"lazy_delegate_primary", "lazy_delegate_side"})
            context.delegate_absolute_symbol("lazy_delegate_side", int(delegated_address), delegated_flags)
            return {"lazy_delegate_primary": int(primary_address)}

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lazy_absolute_delegate_side")
            jd.define_lazy_absolute_symbols(
                ["lazy_delegate_primary", "lazy_delegate_side"],
                materialize,
                unit_name="delegate-side-unit",
                with_context=True,
            )

            primary_symbol = jit.lookup(jd, "lazy_delegate_primary")
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(primary_symbol.address)(), 61)

            side_symbol = jit.lookup(jd, "lazy_delegate_side")
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(side_symbol.address)(), 62)
            self.assertEqual(calls, [("lazy_delegate_primary",)])
            self.assertTrue(side_symbol.flags.callable)
            self.assertTrue(side_symbol.flags.absolute)
        finally:
            jit.close()

    def test_materialization_context_can_delegate_requested_absolute_symbol(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        delegated_answer = callback_type(lambda: 63)
        delegated_address = ctypes.cast(delegated_answer, ctypes.c_void_p).value
        self.assertIsNotNone(delegated_address)
        contexts: list[orc.MaterializationContext] = []

        def materialize(context: orc.MaterializationContext) -> None:
            contexts.append(context)
            self.assertEqual(context.requested_symbols, ("lazy_delegate_requested",))
            context.delegate_absolute_symbols({"lazy_delegate_requested": int(delegated_address)})

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lazy_absolute_delegate_requested")
            jd.define_lazy_absolute_symbols(["lazy_delegate_requested"], materialize, with_context=True)

            symbol = jit.lookup(jd, "lazy_delegate_requested")

            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)(), 63)
            self.assertEqual(len(contexts), 1)
            with self.assertRaises(InvalidStateError):
                contexts[0].delegate_absolute_symbols({"lazy_delegate_requested": int(delegated_address)})
        finally:
            jit.close()

    def test_materialization_context_can_delegate_child_responsibility(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        primary_answer = callback_type(lambda: 64)
        delegated_answer = callback_type(lambda: 65)
        primary_address = ctypes.cast(primary_answer, ctypes.c_void_p).value
        delegated_address = ctypes.cast(delegated_answer, ctypes.c_void_p).value
        self.assertIsNotNone(primary_address)
        self.assertIsNotNone(delegated_address)
        children: list[orc.MaterializationResponsibility] = []
        calls: list[tuple[str, ...]] = []
        child_keys: list[int] = []
        child_tracker_keys: list[int] = []

        def materialize(context: orc.MaterializationContext) -> dict[str, int]:
            calls.append(context.requested_symbols)
            child = context.delegate_symbols(["lazy_delegate_child_side"])
            children.append(child)
            self.assertEqual(child.symbols, ("lazy_delegate_child_side",))
            self.assertEqual(child.requested_symbols, ())
            self.assertIsNone(child.initializer_symbol)
            self.assertTrue(child.has_symbol("lazy_delegate_child_side"))
            self.assertTrue(child.symbol_flags_for("lazy_delegate_child_side").exported)
            self.assertFalse(child.is_symbol_requested("lazy_delegate_child_side"))
            with self.assertRaises(KeyError):
                child.requested_symbol_flags_for("lazy_delegate_child_side")
            self.assertEqual(child.target_jitdylib_name, context.target_jitdylib_name)
            self.assertIs(child.target_jitdylib, jd)
            self.assertIs(child.execution_session, context.execution_session)
            child_key = child.resource_key()
            child_tracker = child.resource_tracker()
            self.assertEqual(child_tracker.resource_key, child_key)
            child_keys.append(child_key)
            child_tracker_keys.append(child_tracker.resource_key)
            child.notify_resolved_absolute_symbols({"lazy_delegate_child_side": int(delegated_address)})
            child.notify_emitted()
            return {"lazy_delegate_child_primary": int(primary_address)}

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lazy_absolute_delegate_child")
            jd.define_lazy_absolute_symbols(
                ["lazy_delegate_child_primary", "lazy_delegate_child_side"],
                materialize,
                unit_name="delegate-child-unit",
                with_context=True,
            )

            primary_symbol = jit.lookup(jd, "lazy_delegate_child_primary")
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(primary_symbol.address)(), 64)

            side_symbol = jit.lookup(jd, "lazy_delegate_child_side")
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(side_symbol.address)(), 65)
            self.assertEqual(calls, [("lazy_delegate_child_primary",)])
            self.assertEqual(len(children), 1)
            self.assertEqual(len(child_keys), 1)
            self.assertEqual(child_tracker_keys, child_keys)
            self.assertGreater(child_keys[0], 0)
            self.assertTrue(children[0].closed)
            with self.assertRaises(InvalidStateError):
                children[0].notify_emitted()
        finally:
            jit.close()

    def test_delegated_child_responsibility_tracks_requested_symbol_metadata(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        delegated_answer = callback_type(lambda: 66)
        delegated_address = ctypes.cast(delegated_answer, ctypes.c_void_p).value
        self.assertIsNotNone(delegated_address)
        children: list[orc.MaterializationResponsibility] = []

        def materialize(context: orc.MaterializationContext) -> None:
            child = context.delegate_symbols(["lazy_delegate_requested_child"])
            children.append(child)
            self.assertEqual(child.requested_symbols, ("lazy_delegate_requested_child",))
            self.assertEqual(child.initializer_symbol, "lazy_delegate_requested_child")
            self.assertTrue(child.is_symbol_requested("lazy_delegate_requested_child"))
            self.assertTrue(child.requested_symbol_flags_for("lazy_delegate_requested_child").callable)
            child.notify_resolved_absolute_symbols({"lazy_delegate_requested_child": int(delegated_address)})
            child.notify_emitted()

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lazy_absolute_delegate_requested_child")
            jd.define_lazy_absolute_symbols(
                ["lazy_delegate_requested_child"],
                materialize,
                initializer_symbol="lazy_delegate_requested_child",
                with_context=True,
            )

            symbol = jit.lookup(jd, "lazy_delegate_requested_child")
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)(), 66)
            self.assertEqual(len(children), 1)
            self.assertTrue(children[0].closed)
        finally:
            jit.close()

    def test_delegated_child_responsibility_can_fail_with_message(self) -> None:
        children: list[orc.MaterializationResponsibility] = []

        def materialize(context: orc.MaterializationContext) -> None:
            child = context.delegate_symbols(["lazy_delegate_child_failure"])
            children.append(child)
            child.fail("delegated child failure")

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lazy_absolute_delegate_child_failure")
            jd.define_lazy_absolute_symbols(
                ["lazy_delegate_child_failure"],
                materialize,
                with_context=True,
            )

            with self.assertRaises(LLVMError):
                jit.lookup(jd, "lazy_delegate_child_failure")
            self.assertEqual(len(children), 1)
            self.assertTrue(children[0].closed)
            with self.assertRaises(InvalidStateError):
                children[0].notify_emitted()
        finally:
            jit.close()

    def test_delegated_child_responsibility_can_define_materializing_symbols(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        primary_answer = callback_type(lambda: 66)
        delegated_answer = callback_type(lambda: 67)
        extra_answer = callback_type(lambda: 68)
        primary_address = ctypes.cast(primary_answer, ctypes.c_void_p).value
        delegated_address = ctypes.cast(delegated_answer, ctypes.c_void_p).value
        extra_address = ctypes.cast(extra_answer, ctypes.c_void_p).value
        self.assertIsNotNone(primary_address)
        self.assertIsNotNone(delegated_address)
        self.assertIsNotNone(extra_address)
        children: list[orc.MaterializationResponsibility] = []
        extra_flags = orc.JITSymbolFlags(exported=True, weak=False, callable=True, absolute=True)

        def materialize(context: orc.MaterializationContext) -> dict[str, int]:
            child = context.delegate_symbols(["lazy_delegate_define_side"])
            children.append(child)
            child.define_materializing_symbol("lazy_delegate_define_extra", extra_flags)
            child.notify_resolved_absolute_symbols(
                {
                    "lazy_delegate_define_side": int(delegated_address),
                    "lazy_delegate_define_extra": orc.JITEvaluatedSymbol(int(extra_address), extra_flags),
                }
            )
            child.notify_emitted()
            return {"lazy_delegate_define_primary": int(primary_address)}

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lazy_absolute_delegate_define_materializing")
            jd.define_lazy_absolute_symbols(
                ["lazy_delegate_define_primary", "lazy_delegate_define_side"],
                materialize,
                unit_name="delegate-define-materializing-unit",
                with_context=True,
            )

            primary_symbol = jit.lookup(jd, "lazy_delegate_define_primary")
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(primary_symbol.address)(), 66)

            side_symbol = jit.lookup(jd, "lazy_delegate_define_side")
            extra_symbol = jit.lookup(jd, "lazy_delegate_define_extra")
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(side_symbol.address)(), 67)
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(extra_symbol.address)(), 68)
            self.assertTrue(extra_symbol.flags.exported)
            self.assertTrue(extra_symbol.flags.callable)
            self.assertTrue(extra_symbol.flags.absolute)
            self.assertEqual(len(children), 1)
            self.assertTrue(children[0].closed)
            with self.assertRaises(InvalidStateError):
                children[0].define_materializing_symbol("too_late")
        finally:
            jit.close()

    def test_delegated_child_responsibility_can_declare_emitted_dependencies(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        delegated_answer = callback_type(lambda: 67)
        dependency_answer = callback_type(lambda: 68)
        delegated_address = ctypes.cast(delegated_answer, ctypes.c_void_p).value
        dependency_address = ctypes.cast(dependency_answer, ctypes.c_void_p).value
        self.assertIsNotNone(delegated_address)
        self.assertIsNotNone(dependency_address)
        children: list[orc.MaterializationResponsibility] = []

        def materialize(context: orc.MaterializationContext) -> None:
            child = context.delegate_symbols(["lazy_delegate_dependency"])
            children.append(child)
            child.notify_resolved_absolute_symbols({"lazy_delegate_dependency": int(delegated_address)})
            child.add_emitted_dependency(
                ["lazy_delegate_dependency"],
                dependency_jd,
                ["lazy_delegate_dependency_target"],
            )
            child.notify_emitted()

        jit = orc.LLJITBuilder().create()
        try:
            dependency_jd = jit.create_jit_dylib("lazy_absolute_delegate_dependency_target")
            dependency_jd.define_absolute_symbol("lazy_delegate_dependency_target", int(dependency_address))
            jd = jit.create_jit_dylib("lazy_absolute_delegate_dependency")
            jd.define_lazy_absolute_symbols(
                ["lazy_delegate_dependency"],
                materialize,
                unit_name="delegate-dependency-unit",
                with_context=True,
            )

            symbols = jit.lookup_many(
                [jd, dependency_jd],
                ["lazy_delegate_dependency", "lazy_delegate_dependency_target"],
            )
            side_symbol = symbols["lazy_delegate_dependency"]
            dependency_symbol = symbols["lazy_delegate_dependency_target"]
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(side_symbol.address)(), 67)
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(dependency_symbol.address)(), 68)
            self.assertEqual(len(children), 1)
            self.assertTrue(children[0].closed)
        finally:
            jit.close()

    def test_delegated_child_responsibility_can_declare_emitted_dependency_for_all(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        delegated_first = callback_type(lambda: 71)
        delegated_second = callback_type(lambda: 72)
        dependency_answer = callback_type(lambda: 73)
        first_address = ctypes.cast(delegated_first, ctypes.c_void_p).value
        second_address = ctypes.cast(delegated_second, ctypes.c_void_p).value
        dependency_address = ctypes.cast(dependency_answer, ctypes.c_void_p).value
        self.assertIsNotNone(first_address)
        self.assertIsNotNone(second_address)
        self.assertIsNotNone(dependency_address)
        children: list[orc.MaterializationResponsibility] = []

        def materialize(context: orc.MaterializationContext) -> None:
            child = context.delegate_symbols(
                ["lazy_delegate_dependency_all_first", "lazy_delegate_dependency_all_second"]
            )
            children.append(child)
            child.notify_resolved_absolute_symbols(
                {
                    "lazy_delegate_dependency_all_first": int(first_address),
                    "lazy_delegate_dependency_all_second": int(second_address),
                }
            )
            child.add_emitted_dependency_for_all(
                dependency_jd,
                ["lazy_delegate_dependency_all_target"],
            )
            child.notify_emitted()

        jit = orc.LLJITBuilder().create()
        try:
            dependency_jd = jit.create_jit_dylib("lazy_absolute_delegate_dependency_all_target")
            dependency_jd.define_absolute_symbol(
                "lazy_delegate_dependency_all_target", int(dependency_address)
            )
            jd = jit.create_jit_dylib("lazy_absolute_delegate_dependency_all")
            jd.define_lazy_absolute_symbols(
                ["lazy_delegate_dependency_all_first", "lazy_delegate_dependency_all_second"],
                materialize,
                unit_name="delegate-dependency-all-unit",
                with_context=True,
            )

            symbols = jit.lookup_many(
                [jd, dependency_jd],
                [
                    "lazy_delegate_dependency_all_first",
                    "lazy_delegate_dependency_all_second",
                    "lazy_delegate_dependency_all_target",
                ],
            )
            self.assertEqual(
                ctypes.CFUNCTYPE(ctypes.c_int64)(
                    symbols["lazy_delegate_dependency_all_first"].address
                )(),
                71,
            )
            self.assertEqual(
                ctypes.CFUNCTYPE(ctypes.c_int64)(
                    symbols["lazy_delegate_dependency_all_second"].address
                )(),
                72,
            )
            self.assertEqual(
                ctypes.CFUNCTYPE(ctypes.c_int64)(
                    symbols["lazy_delegate_dependency_all_target"].address
                )(),
                73,
            )
            self.assertEqual(len(children), 1)
            self.assertTrue(children[0].closed)
            with self.assertRaises(InvalidStateError):
                children[0].add_emitted_dependency_for_all(
                    dependency_jd, ["lazy_delegate_dependency_all_target"]
                )
        finally:
            jit.close()

    def test_materialization_context_exposes_resource_tracker(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)
        host_answer = callback_type(lambda: 64)
        host_answer_address = ctypes.cast(host_answer, ctypes.c_void_p).value
        self.assertIsNotNone(host_answer_address)
        trackers: list[orc.ResourceTracker] = []
        keys: list[int] = []

        def materialize(context: orc.MaterializationContext) -> dict[str, int]:
            key = context.resource_key()
            tracker = context.resource_tracker()
            self.assertEqual(tracker.resource_key, key)
            self.assertGreater(key, 0)
            keys.append(key)
            trackers.append(tracker)
            return {"lazy_tracked": int(host_answer_address)}

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lazy_absolute_resource_tracker")
            jd.define_lazy_absolute_symbols(["lazy_tracked"], materialize, with_context=True)

            symbol = jit.lookup(jd, "lazy_tracked")
            self.assertEqual(ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)(), 64)
            self.assertEqual(len(trackers), 1)
            self.assertEqual(len(keys), 1)
            self.assertEqual(trackers[0].resource_key, keys[0])

            trackers[0].remove()
            with self.assertRaises(LLVMError):
                jit.lookup(jd, "lazy_tracked")
            with self.assertRaises(InvalidStateError):
                _ = trackers[0].resource_key
        finally:
            jit.close()

    def test_lazy_absolute_discard_callback_runs_when_symbol_is_overridden(self) -> None:
        materialize_calls: list[tuple[str, tuple[str, ...]]] = []
        discard_calls: list[tuple[str, str]] = []

        def materialize(unit_name: str, symbols: tuple[str, ...]) -> dict[str, int]:
            materialize_calls.append((unit_name, symbols))
            return {"overridden_lazy": 0x1111}

        def discard(unit_name: str, symbol: str) -> None:
            discard_calls.append((unit_name, symbol))

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("lazy_absolute_discard")
            jd.define_lazy_absolute_symbols(
                ["overridden_lazy"],
                materialize,
                unit_name="discard-unit",
                weak=True,
                discard=discard,
            )
            jd.define_absolute_symbol("overridden_lazy", 0x2222)

            symbol = jit.lookup(jd, "overridden_lazy")

            self.assertEqual(symbol.address, 0x2222)
            self.assertEqual(materialize_calls, [])
            self.assertEqual(discard_calls, [("discard-unit", "overridden_lazy")])
        finally:
            jit.close()


if __name__ == "__main__":
    unittest.main()
