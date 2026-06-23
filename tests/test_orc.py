from __future__ import annotations

import ctypes
import unittest

from lljit import SymbolNotFoundError
from lljit import orc


class ORCTests(unittest.TestCase):
    def test_orc_builder_parse_ir_add_module_lookup(self) -> None:
        ir = """
        define i64 @answer() {
        entry:
          ret i64 42
        }
        """

        builder = orc.LLJITBuilder()
        jit = builder.create()
        try:
            jd = jit.create_jit_dylib("low_level")
            ctx = orc.ThreadSafeContext()
            module = orc.parse_ir(ctx, ir, source_name="answer.ll")
            tracker = jit.add_ir_module(jd, module)
            symbol = jit.lookup(jd, "answer")

            assert symbol.address
            assert symbol.flags.exported
            assert tracker.closed is False
            assert module.consumed is True
        finally:
            jit.close()


    def test_orc_resource_tracker_remove_unloads_symbols(self) -> None:
        ir = """
        define i64 @tracked_answer() {
        entry:
          ret i64 42
        }
        """

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("tracked")
            tracker = jd.create_resource_tracker()
            module = orc.parse_ir(orc.ThreadSafeContext(), ir, source_name="tracked.ll")
            returned_tracker = jit.add_ir_module(jd, module, tracker)

            assert returned_tracker is tracker
            assert jit.lookup(jd, "tracked_answer").address
            tracker.remove()
            assert tracker.closed
            try:
                jit.lookup(jd, "tracked_answer")
            except Exception:
                pass
            else:
                raise AssertionError("expected lookup to fail after ResourceTracker.remove")
        finally:
            jit.close()


    def test_orc_resource_tracker_transfer_to(self) -> None:
        ir = """
        define i64 @transferred_answer() {
        entry:
          ret i64 42
        }
        """

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("transfer")
            source = jd.create_resource_tracker()
            target = jd.create_resource_tracker()
            module = orc.parse_ir(orc.ThreadSafeContext(), ir, source_name="transfer.ll")
            jit.add_ir_module(jd, module, source)

            source.transfer_to(target)
            assert source.closed
            assert jit.lookup(jd, "transferred_answer").address
            target.remove()
            try:
                jit.lookup(jd, "transferred_answer")
            except Exception:
                pass
            else:
                raise AssertionError("expected lookup to fail after transferred tracker removal")
        finally:
            jit.close()


    def test_orc_define_absolute_symbol_accepts_full_flags(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("absolute_single_flags")
            flags = orc.JITSymbolFlags(
                exported=False,
                weak=True,
                callable=False,
                absolute=True,
                target_flags=0xCD,
            )

            jd.define_absolute_symbol("hidden_single_flagged", 0x123456, flags=flags)

            found = jit.lookup_flags(
                [(jd, orc.JITDylibLookupFlags.MATCH_ALL_SYMBOLS)],
                ["hidden_single_flagged"],
            )
            symbol_flags = found["hidden_single_flagged"]
            assert symbol_flags.exported is False
            assert symbol_flags.weak is True
            assert symbol_flags.callable is False
            assert symbol_flags.absolute is True
            assert symbol_flags.target_flags == 0xCD
        finally:
            jit.close()


    def test_orc_consumed_module_rejected(self) -> None:
        ir = """
        define i64 @single_use() {
        entry:
          ret i64 1
        }
        """

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("single_use")
            module = orc.parse_ir(orc.ThreadSafeContext(), ir, source_name="single-use.ll")
            jit.add_ir_module(jd, module)
            assert module.consumed
            try:
                jit.add_ir_module(jd, module)
            except Exception:
                pass
            else:
                raise AssertionError("expected consumed ThreadSafeModule reuse to fail")
        finally:
            jit.close()


    def test_orc_dynamic_library_generator_uses_predicate(self) -> None:
        seen: list[str] = []

        def predicate(name: str) -> bool:
            seen.append(name)
            return False

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("generator_predicate")
            generator = jd.add_generator(orc.generator_for_current_process(predicate=predicate))

            try:
                jit.lookup(jd, "definitely_missing_predicate_symbol")
            except SymbolNotFoundError:
                pass
            else:
                raise AssertionError("expected SymbolNotFoundError")

            assert seen
            assert any("definitely_missing_predicate_symbol" in name for name in seen)
            generator.remove()
        finally:
            jit.close()


    def test_orc_link_order_resolves_dependency_symbol(self) -> None:
        dependency_ir = """
        define i64 @dependency_value() {
        entry:
          ret i64 40
        }
        """
        user_ir = """
        declare i64 @dependency_value()

        define i64 @use_dependency() {
        entry:
          %value = call i64 @dependency_value()
          %sum = add i64 %value, 2
          ret i64 %sum
        }
        """

        jit = orc.LLJITBuilder().create()
        try:
            dependency = jit.create_jit_dylib("dependency")
            user = jit.create_jit_dylib("user")
            jit.add_ir_module(dependency, orc.parse_ir(orc.ThreadSafeContext(), dependency_ir, source_name="dep.ll"))
            user.set_link_order([dependency])
            jit.add_ir_module(user, orc.parse_ir(orc.ThreadSafeContext(), user_ir, source_name="user.ll"))

            assert user.get_link_order()[0] == "user"
            assert "dependency" in user.get_link_order()

            symbol = jit.lookup(user, "use_dependency")
            fn = ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)
            assert fn() == 42
        finally:
            jit.close()


    def test_orc_link_order_can_shadow_self_when_requested(self) -> None:
        low_ir = """
        define i64 @shadowed() {
        entry:
          ret i64 1
        }
        """
        high_ir = low_ir.replace("ret i64 1", "ret i64 42")
        caller_high_ir = """
        declare i64 @shadowed()

        define i64 @call_shadowed_high() {
        entry:
          %value = call i64 @shadowed()
          ret i64 %value
        }
        """
        caller_low_ir = caller_high_ir.replace("call_shadowed_high", "call_shadowed_low")

        jit = orc.LLJITBuilder().create()
        try:
            low = jit.create_jit_dylib("low")
            high = jit.create_jit_dylib("high")
            caller_high = jit.create_jit_dylib("caller_high")
            caller_low = jit.create_jit_dylib("caller_low")
            jit.add_ir_module(low, orc.parse_ir(orc.ThreadSafeContext(), low_ir, source_name="low.ll"))
            jit.add_ir_module(high, orc.parse_ir(orc.ThreadSafeContext(), high_ir, source_name="high.ll"))

            caller_high.set_link_order([high, low], link_against_self_first=False)
            assert caller_high.get_link_order()[:2] == ["high", "low"]
            jit.add_ir_module(caller_high, orc.parse_ir(orc.ThreadSafeContext(), caller_high_ir, source_name="caller-high.ll"))
            symbol = jit.lookup(caller_high, "call_shadowed_high")
            fn = ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)
            assert fn() == 42

            caller_low.set_link_order([low], link_against_self_first=False)
            assert caller_low.get_link_order() == ["low"]
            jit.add_ir_module(caller_low, orc.parse_ir(orc.ThreadSafeContext(), caller_low_ir, source_name="caller-low.ll"))
            symbol = jit.lookup(caller_low, "call_shadowed_low")
            fn = ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)
            assert fn() == 1

            caller_high.remove_from_link_order(high)
            assert "high" not in caller_high.get_link_order()
        finally:
            jit.close()


    def test_orc_symbol_alias_resolves_same_jitdylib_symbol(self) -> None:
        ir = """
        define i64 @real_answer() {
        entry:
          ret i64 42
        }
        """

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("alias")
            tracker = jd.create_resource_tracker()
            jit.add_ir_module(jd, orc.parse_ir(orc.ThreadSafeContext(), ir, source_name="alias.ll"))
            jd.define_alias("answer_alias", "real_answer", tracker=tracker)

            symbol = jit.lookup(jd, "answer_alias")
            fn = ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)
            assert fn() == 42

            tracker.remove()
            try:
                jit.lookup(jd, "answer_alias")
            except Exception:
                pass
            else:
                raise AssertionError("expected alias lookup to fail after tracker removal")
        finally:
            jit.close()


    def test_orc_symbol_alias_map_resolves_multiple_symbols(self) -> None:
        ir = """
        define i64 @first_real_answer() {
        entry:
          ret i64 40
        }

        define i64 @second_real_answer() {
        entry:
          ret i64 2
        }
        """

        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("alias_map")
            tracker = jd.create_resource_tracker()
            jit.add_ir_module(jd, orc.parse_ir(orc.ThreadSafeContext(), ir, source_name="alias-map.ll"))
            jd.define_aliases(
                {
                    "first_alias": "first_real_answer",
                    "second_alias": "second_real_answer",
                },
                tracker=tracker,
            )

            first = ctypes.CFUNCTYPE(ctypes.c_int64)(jit.lookup(jd, "first_alias").address)
            second = ctypes.CFUNCTYPE(ctypes.c_int64)(jit.lookup(jd, "second_alias").address)
            assert first() + second() == 42

            tracker.remove()
            try:
                jit.lookup(jd, "first_alias")
            except Exception:
                pass
            else:
                raise AssertionError("expected alias lookup to fail after tracker removal")
        finally:
            jit.close()


    def test_orc_symbol_alias_accepts_per_alias_flags(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            jd = jit.create_jit_dylib("alias_flags")
            jd.define_absolute_symbol("alias_flags_real", 0x1234)
            flags = orc.JITSymbolFlags(
                exported=False,
                weak=True,
                callable=False,
                absolute=True,
                target_flags=0xCD,
            )

            jd.define_alias("alias_flags_hidden", "alias_flags_real", flags=flags)

            found = jit.lookup_flags(
                [(jd, orc.JITDylibLookupFlags.MATCH_ALL_SYMBOLS)],
                ["alias_flags_hidden"],
            )
            alias_flags = found["alias_flags_hidden"]
            assert alias_flags.exported is False
            assert alias_flags.weak is True
            assert alias_flags.callable is False
            assert alias_flags.absolute is True
            assert alias_flags.target_flags == 0xCD
        finally:
            jit.close()


    def test_orc_reexport_resolves_source_jitdylib_symbol(self) -> None:
        ir = """
        define i64 @source_answer() {
        entry:
          ret i64 42
        }
        """

        jit = orc.LLJITBuilder().create()
        try:
            source = jit.create_jit_dylib("source")
            facade = jit.create_jit_dylib("facade")
            tracker = facade.create_resource_tracker()
            jit.add_ir_module(source, orc.parse_ir(orc.ThreadSafeContext(), ir, source_name="source.ll"))
            facade.define_reexport(source, "public_answer", "source_answer", tracker=tracker)

            symbol = jit.lookup(facade, "public_answer")
            fn = ctypes.CFUNCTYPE(ctypes.c_int64)(symbol.address)
            assert fn() == 42

            tracker.remove()
            try:
                jit.lookup(facade, "public_answer")
            except Exception:
                pass
            else:
                raise AssertionError("expected reexport lookup to fail after tracker removal")
        finally:
            jit.close()


    def test_orc_reexport_map_accepts_per_alias_flags(self) -> None:
        jit = orc.LLJITBuilder().create()
        try:
            source = jit.create_jit_dylib("reexport_flags_source")
            facade = jit.create_jit_dylib("reexport_flags_facade")
            source.define_absolute_symbol("reexport_flags_real", 0x5678)
            flags = orc.JITSymbolFlags(
                exported=False,
                weak=True,
                callable=False,
                absolute=True,
                target_flags=0xEF,
            )

            facade.define_reexports(
                source,
                {"reexport_flags_hidden": ("reexport_flags_real", flags)},
            )

            found = jit.lookup_flags(
                [(facade, orc.JITDylibLookupFlags.MATCH_ALL_SYMBOLS)],
                ["reexport_flags_hidden"],
            )
            alias_flags = found["reexport_flags_hidden"]
            assert alias_flags.exported is False
            assert alias_flags.weak is True
            assert alias_flags.callable is False
            assert alias_flags.absolute is True
            assert alias_flags.target_flags == 0xEF
        finally:
            jit.close()


    def test_orc_reexport_map_resolves_multiple_source_symbols(self) -> None:
        ir = """
        define i64 @first_source_answer() {
        entry:
          ret i64 40
        }

        define i64 @second_source_answer() {
        entry:
          ret i64 2
        }
        """

        jit = orc.LLJITBuilder().create()
        try:
            source = jit.create_jit_dylib("source_map")
            facade = jit.create_jit_dylib("facade_map")
            tracker = facade.create_resource_tracker()
            jit.add_ir_module(source, orc.parse_ir(orc.ThreadSafeContext(), ir, source_name="source-map.ll"))
            facade.define_reexports(
                source,
                {
                    "first_public_answer": "first_source_answer",
                    "second_public_answer": "second_source_answer",
                },
                tracker=tracker,
            )

            first = ctypes.CFUNCTYPE(ctypes.c_int64)(jit.lookup(facade, "first_public_answer").address)
            second = ctypes.CFUNCTYPE(ctypes.c_int64)(jit.lookup(facade, "second_public_answer").address)
            assert first() + second() == 42

            tracker.remove()
            try:
                jit.lookup(facade, "first_public_answer")
            except Exception:
                pass
            else:
                raise AssertionError("expected reexport lookup to fail after tracker removal")
        finally:
            jit.close()
