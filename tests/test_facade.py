from __future__ import annotations

import ctypes
import unittest

import lljit


ADD_IR = """
define i64 @add_i64(i64 %a, i64 %b) {
entry:
  %sum = add i64 %a, %b
  ret i64 %sum
}
"""

DEPENDENCY_IR = """
define i64 @dependency_answer() {
entry:
  ret i64 42
}
"""

USER_IR = """
declare i64 @dependency_answer()

define i64 @call_dependency_answer() {
entry:
  %result = call i64 @dependency_answer()
  ret i64 %result
}
"""

PTR_IR = """
define ptr @return_constant_ptr() {
entry:
  ret ptr inttoptr (i64 305419896 to ptr)
}
"""


class FacadeTests(unittest.TestCase):
    def test_engine_reports_target_and_data_layout(self) -> None:
        with lljit.LLJIT() as jit:
            self.assertTrue(jit.target_triple)
            self.assertTrue(jit.data_layout)
            self.assertTrue(jit.main_library.name)
            caps = jit.eh_capabilities()
            self.assertTrue(caps.platform_abi)

    def test_constructor_keywords_override_lljit_options_boolean_fields(self) -> None:
        options = lljit.LLJITOptions(process_symbols=True, auto_mangle=False)

        with lljit.LLJIT(options, process_symbols=False, auto_mangle=True) as jit:
            self.assertFalse(jit.options.process_symbols)
            self.assertTrue(jit.options.auto_mangle)

    def test_named_library_lookup_and_lookup_many(self) -> None:
        with lljit.LLJIT() as jit:
            lib = jit.create_library("math")
            self.assertEqual(lib.name, "math")
            lib.add_ir(ADD_IR)

            self.assertEqual(lib.lookup("add_i64"), jit.lookup("add_i64", library=lib))
            self.assertIn("add_i64", lib.lookup_many(["add_i64"]))
            self.assertIsNone(jit.find_symbol("missing_symbol"))

            add_i64 = lib.function("add_i64", ctypes.c_int64, [ctypes.c_int64, ctypes.c_int64])
            self.assertEqual(add_i64(20, 22), 42)

    def test_create_library_link_against_resolves_dependency_symbols(self) -> None:
        with lljit.LLJIT() as jit:
            dependency = jit.create_library("facade_dependency")
            dependency.add_ir(DEPENDENCY_IR)

            user = jit.create_library("facade_user", link_against=[dependency])
            user.add_ir(USER_IR)

            self.assertEqual(user.get_link_order()[:2], ["facade_user", "facade_dependency"])
            call_dependency = user.function("call_dependency_answer", ctypes.c_int64, [])
            self.assertEqual(call_dependency(), 42)

    def test_library_set_link_order_accepts_library_names(self) -> None:
        with lljit.LLJIT() as jit:
            dependency = jit.create_library("facade_dependency_by_name")
            user = jit.create_library("facade_user_by_name")

            user.set_link_order([dependency.name], link_against_self_first=False)

            self.assertEqual(user.get_link_order(), ["facade_dependency_by_name"])

    def test_duplicate_library_rejected(self) -> None:
        with lljit.LLJIT() as jit:
            jit.create_library("dupe")
            with self.assertRaises(lljit.InvalidStateError):
                jit.create_library("dupe")

    def test_library_replace_reuses_cleared_jitdylib(self) -> None:
        with lljit.LLJIT() as jit:
            old = jit.create_library("replaceable")
            old.add_ir(ADD_IR)
            self.assertTrue(old.lookup("add_i64"))

            new = jit.create_library("replaceable", replace=True)
            self.assertTrue(old.closed)
            self.assertFalse(new.closed)
            self.assertIsNone(new.find_symbol("add_i64"))
            new.add_ir(ADD_IR)
            self.assertEqual(new.function("add_i64", ctypes.c_int64, [ctypes.c_int64, ctypes.c_int64])(1, 2), 3)

    def test_library_unload_marks_library_closed(self) -> None:
        with lljit.LLJIT() as jit:
            lib = jit.create_library("temporary")
            lib.add_ir(ADD_IR)
            self.assertTrue(lib.lookup("add_i64"))
            lib.unload()
            self.assertTrue(lib.closed)
            self.assertIsNone(jit.find_symbol("add_i64"))
            with self.assertRaises(lljit.InvalidStateError):
                lib.lookup("add_i64")

    def test_jit_function_rejects_call_after_library_unload(self) -> None:
        with lljit.LLJIT() as jit:
            lib = jit.create_library("function_owner")
            lib.add_ir(ADD_IR)
            add_i64 = lib.function("add_i64", ctypes.c_int64, [ctypes.c_int64, ctypes.c_int64])

            lib.unload()

            with self.assertRaises(lljit.InvalidStateError):
                add_i64(20, 22)

    def test_entry_function_rejects_call_after_library_unload(self) -> None:
        with lljit.LLJIT() as jit:
            lib = jit.create_library("entry_owner")
            lib.add_ir(ADD_IR)
            entry = lib.entry_function("add_i64", lljit.EntrySignature.i64_i64_i64())

            lib.unload()

            with self.assertRaises(lljit.InvalidStateError):
                entry(20, 22)

    def test_library_tracker_owns_absolute_symbols(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64, ctypes.c_int64)

        @callback_type
        def host_double(value: int) -> int:
            return value * 2

        ir = """
        declare i64 @host_double(i64)

        define i64 @call_host_double(i64 %x) {
        entry:
          %result = call i64 @host_double(i64 %x)
          ret i64 %result
        }
        """

        with lljit.LLJIT() as jit:
            lib = jit.create_library("absolute_owner")
            lib.add_symbol("host_double", ctypes.cast(host_double, ctypes.c_void_p).value)
            lib.add_ir(ir)
            self.assertEqual(lib.function("call_host_double", ctypes.c_int64, [ctypes.c_int64])(21), 42)

            replacement = jit.create_library("absolute_owner", replace=True)
            replacement.add_ir(ir)
            with self.assertRaises(lljit.MaterializationError):
                replacement.lookup("call_host_double")

    def test_safe_entry_i64_i64_i64(self) -> None:
        with lljit.LLJIT() as jit:
            jit.add_ir("entry_module", ADD_IR)
            entry = jit.entry_function("add_i64", lljit.EntrySignature.i64_i64_i64())
            result = entry(19, 23)
            self.assertTrue(result.ok)
            self.assertEqual(result.unwrap(), 42)

    def test_safe_entry_ptr_0(self) -> None:
        with lljit.LLJIT() as jit:
            jit.add_ir("ptr_entry_module", PTR_IR)
            entry = jit.entry_function("return_constant_ptr", lljit.EntrySignature.ptr_0())
            result = entry()

            self.assertTrue(result.ok)
            self.assertEqual(result.unwrap(), 0x12345678)

    def test_absolute_symbol_registration_with_ctypes_callback(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64, ctypes.c_int64)

        @callback_type
        def host_double(value: int) -> int:
            return value * 2

        ir = """
        declare i64 @host_double(i64)

        define i64 @call_host_double(i64 %x) {
        entry:
          %result = call i64 @host_double(i64 %x)
          ret i64 %result
        }
        """

        with lljit.LLJIT() as jit:
            jit.add_symbol("host_double", ctypes.cast(host_double, ctypes.c_void_p).value)
            jit.add_ir("callback_module", ir)
            call_host_double = jit.function("call_host_double", ctypes.c_int64, [ctypes.c_int64])
            self.assertEqual(call_host_double(21), 42)


if __name__ == "__main__":
    unittest.main()
