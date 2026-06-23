from __future__ import annotations

import lljit
import ctypes


def test_llvm_version_tuple_matches_string_prefix() -> None:
    version = lljit.llvm_version()
    major, minor, _patch = lljit.llvm_version_tuple()
    assert version.startswith(f"{major}.{minor}")


def test_default_triple_is_nonempty() -> None:
    assert lljit.default_triple()


def test_native_library_path_exists() -> None:
    assert lljit.native_library_path()


def test_verify_smoke() -> None:
    result = lljit.verify_smoke()
    assert result.ok
    assert result.native_abi_version >= 1
    assert result.default_triple


def test_minimal_lljit_add_ir_lookup_and_call() -> None:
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
        assert add_i64(19, 23) == 42
