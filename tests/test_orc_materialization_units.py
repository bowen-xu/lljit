from __future__ import annotations

import ctypes
import unittest

from lljit import InvalidStateError
from lljit import LLVMError
from lljit import MaterializationError
from lljit import orc


class ORCMaterializationUnitTests(unittest.TestCase):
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
