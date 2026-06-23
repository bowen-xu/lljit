from __future__ import annotations

import ctypes
import unittest

import lljit
from lljit import runtime


class RuntimeTests(unittest.TestCase):
    def test_attach_symbols_report_and_callback_call(self) -> None:
        callback_type = ctypes.CFUNCTYPE(ctypes.c_int64)

        @callback_type
        def answer() -> int:
            return 42

        ir = """
        declare i64 @host_answer()

        define i64 @call_host_answer() {
        entry:
          %result = call i64 @host_answer()
          ret i64 %result
        }
        """

        with lljit.LLJIT() as jit:
            report = runtime.attach_symbols(
                jit,
                {"host_answer": runtime.address_of_ctypes_function(answer)},
                required=["host_answer"],
            )
            self.assertTrue(report.ok)
            self.assertEqual(report.to_dict()["missing"], [])
            self.assertIn("ok", report.format())

            jit.add_ir("runtime_symbols", ir)
            entry = jit.entry_function("call_host_answer", lljit.EntrySignature.i64_0())
            self.assertEqual(entry.call_or_raise(), 42)

    def test_runtime_spec_from_symbols(self) -> None:
        spec = runtime.RuntimeSpec.from_symbols(
            "demo",
            required=["personality"],
            optional=["version"],
            personality=["personality"],
            throw=["throw"],
            catch=["catch"],
        )

        self.assertEqual(spec.name, "demo")
        self.assertEqual(spec.required_symbols, ["personality"])
        self.assertEqual(spec.optional_symbols, ["version"])


if __name__ == "__main__":
    unittest.main()
