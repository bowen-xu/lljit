from __future__ import annotations

import ctypes
from importlib import metadata
import unittest

import lljit


class SmokeTests(unittest.TestCase):
    def test_public_package_version_matches_distribution_and_native_metadata(self) -> None:
        try:
            installed_version = metadata.version("lljit")
        except metadata.PackageNotFoundError:
            installed_version = None
        if installed_version is not None:
            self.assertEqual(lljit.__version__, installed_version)
        self.assertEqual(lljit.__version__, lljit.native_package_version())

    def test_llvm_version_tuple_matches_string_prefix(self) -> None:
        version = lljit.llvm_version()
        major, minor, _patch = lljit.llvm_version_tuple()
        self.assertTrue(version.startswith(f"{major}.{minor}"))

    def test_default_triple_is_nonempty(self) -> None:
        self.assertTrue(lljit.default_triple())

    def test_native_library_path_exists(self) -> None:
        self.assertTrue(lljit.native_library_path())

    def test_verify_smoke(self) -> None:
        result = lljit.verify_smoke()
        self.assertTrue(result.ok)
        self.assertGreaterEqual(result.native_abi_version, 1)
        self.assertTrue(result.default_triple)

    def test_minimal_lljit_add_ir_lookup_and_call(self) -> None:
        ir = """
        define i64 @add_i64(i64 %a, i64 %b) {
        entry:
          %sum = add i64 %a, %b
          ret i64 %sum
        }
        """
        with lljit.LLJIT() as jit:
            jit.add_ir("add_module", ir)
            add_i64 = jit.function("add_i64", ctypes.c_int64, [ctypes.c_int64, ctypes.c_int64])
            self.assertEqual(add_i64(19, 23), 42)


if __name__ == "__main__":
    unittest.main()
