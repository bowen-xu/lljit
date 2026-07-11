"""Bind JITDylib, lookup, safe-entry, and inspection APIs to their ctypes signatures."""

from __future__ import annotations

import ctypes

from lljit._loader_types import (
    AbsoluteDiscardCallback,
    AbsoluteMaterializationCallback,
    CallResultI32,
    CallResultI64,
    CallResultPtr,
    CallResultVoid,
    StringResult,
    SymbolResult,
    U64Result,
)

def bind_lookup_api(lib: ctypes.CDLL) -> None:
    """Bind JITDylib, lookup, safe-entry, and inspection APIs in declaration order."""

    lib.lljit_jitdylib_link_static_library_file.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_link_static_library_file.restype = ctypes.c_int

    lib.lljit_jitdylib_link_static_library.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_link_static_library.restype = ctypes.c_int

    lib.lljit_jitdylib_define_absolute_symbol.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_uint64,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_define_absolute_symbol.restype = ctypes.c_int

    lib.lljit_jitdylib_define_absolute_symbols.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.POINTER(ctypes.c_uint64),
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.c_uint64,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_define_absolute_symbols.restype = ctypes.c_int

    lib.lljit_jitdylib_define_lazy_absolute_symbols.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.c_uint64,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        AbsoluteMaterializationCallback,
        AbsoluteDiscardCallback,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_define_lazy_absolute_symbols.restype = ctypes.c_int

    lib.lljit_jitdylib_define_lazy_absolute_symbols_with_flags.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.c_uint64,
        ctypes.c_int,
        ctypes.c_int,
        AbsoluteMaterializationCallback,
        AbsoluteDiscardCallback,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_define_lazy_absolute_symbols_with_flags.restype = ctypes.c_int

    lib.lljit_jitdylib_define_custom_materialization_unit.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.c_uint64,
        ctypes.c_int,
        ctypes.c_int,
        AbsoluteMaterializationCallback,
        AbsoluteDiscardCallback,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_define_custom_materialization_unit.restype = ctypes.c_int

    lib.lljit_jitdylib_define_alias.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_define_alias.restype = ctypes.c_int

    lib.lljit_jitdylib_define_aliases.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.c_uint64,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_define_aliases.restype = ctypes.c_int

    lib.lljit_jitdylib_define_aliases_with_flags.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.c_uint64,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_define_aliases_with_flags.restype = ctypes.c_int

    lib.lljit_jitdylib_define_reexport.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_define_reexport.restype = ctypes.c_int

    lib.lljit_jitdylib_define_reexports.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.c_uint64,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_define_reexports.restype = ctypes.c_int

    lib.lljit_jitdylib_define_reexports_with_flags.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.c_uint64,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_define_reexports_with_flags.restype = ctypes.c_int

    lib.lljit_jitdylib_define_lazy_reexports_with_flags.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.c_uint64,
        ctypes.c_int,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_define_lazy_reexports_with_flags.restype = ctypes.c_int

    lib.lljit_jitdylib_lookup.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]

    lib.lljit_jitdylib_lookup.restype = U64Result

    lib.lljit_jitdylib_lookup_symbol.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]

    lib.lljit_jitdylib_lookup_symbol.restype = SymbolResult

    lib.lljit_engine_add_ir.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_engine_add_ir.restype = ctypes.c_int

    lib.lljit_engine_add_ir_to_jitdylib.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_engine_add_ir_to_jitdylib.restype = ctypes.c_int

    lib.lljit_lazy_engine_add_ir_to_jitdylib.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_lazy_engine_add_ir_to_jitdylib.restype = ctypes.c_int

    lib.lljit_lazy_jitdylib_add_thread_safe_module.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_lazy_jitdylib_add_thread_safe_module.restype = ctypes.c_int

    lib.lljit_lazy_engine_add_bitcode_to_jitdylib.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_lazy_engine_add_bitcode_to_jitdylib.restype = ctypes.c_int

    lib.lljit_engine_add_bitcode_to_jitdylib.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_engine_add_bitcode_to_jitdylib.restype = ctypes.c_int

    lib.lljit_engine_add_object_to_jitdylib.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_engine_add_object_to_jitdylib.restype = ctypes.c_int

    lib.lljit_engine_add_object_file_to_jitdylib.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_engine_add_object_file_to_jitdylib.restype = ctypes.c_int

    lib.lljit_engine_link_static_library_file_to_jitdylib.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_engine_link_static_library_file_to_jitdylib.restype = ctypes.c_int

    lib.lljit_engine_link_static_library_to_jitdylib.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_engine_link_static_library_to_jitdylib.restype = ctypes.c_int

    lib.lljit_engine_add_symbol_to_jitdylib.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_uint64,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_engine_add_symbol_to_jitdylib.restype = ctypes.c_int

    lib.lljit_engine_add_process_symbols_to_jitdylib.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_engine_add_process_symbols_to_jitdylib.restype = ctypes.c_int

    lib.lljit_engine_add_dynamic_library_to_jitdylib.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_engine_add_dynamic_library_to_jitdylib.restype = ctypes.c_int

    lib.lljit_engine_lookup.argtypes = [ctypes.c_void_p, ctypes.c_char_p]

    lib.lljit_engine_lookup.restype = U64Result

    lib.lljit_engine_lookup_in_jitdylib.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_int,
    ]

    lib.lljit_engine_lookup_in_jitdylib.restype = U64Result

    lib.lljit_engine_lookup_in_order.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_uint64,
        ctypes.c_char_p,
        ctypes.c_int,
    ]

    lib.lljit_engine_lookup_in_order.restype = U64Result

    lib.lljit_engine_lookup_symbol_in_order.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_uint64,
        ctypes.c_char_p,
        ctypes.c_int,
    ]

    lib.lljit_engine_lookup_symbol_in_order.restype = SymbolResult

    lib.lljit_engine_lookup_symbols_in_order.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.c_uint64,
        ctypes.c_int,
        ctypes.c_int,
    ]

    lib.lljit_engine_lookup_symbols_in_order.restype = StringResult

    lib.lljit_engine_lookup_symbols_ex.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_int),
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.POINTER(ctypes.c_int),
        ctypes.c_uint64,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
    ]

    lib.lljit_engine_lookup_symbols_ex.restype = StringResult

    lib.lljit_engine_lookup_flags_ex.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_int),
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.POINTER(ctypes.c_int),
        ctypes.c_uint64,
        ctypes.c_int,
        ctypes.c_int,
    ]

    lib.lljit_engine_lookup_flags_ex.restype = StringResult

    lib.lljit_call_void_0_catching.argtypes = [ctypes.c_uint64]

    lib.lljit_call_void_0_catching.restype = CallResultVoid

    lib.lljit_call_i32_0_catching.argtypes = [ctypes.c_uint64]

    lib.lljit_call_i32_0_catching.restype = CallResultI32

    lib.lljit_call_i64_0_catching.argtypes = [ctypes.c_uint64]

    lib.lljit_call_i64_0_catching.restype = CallResultI64

    lib.lljit_call_ptr_0_catching.argtypes = [ctypes.c_uint64]

    lib.lljit_call_ptr_0_catching.restype = CallResultPtr

    lib.lljit_call_i64_i64_catching.argtypes = [ctypes.c_uint64, ctypes.c_int64]

    lib.lljit_call_i64_i64_catching.restype = CallResultI64

    lib.lljit_call_i64_i64_i64_catching.argtypes = [
        ctypes.c_uint64,
        ctypes.c_int64,
        ctypes.c_int64,
    ]

    lib.lljit_call_i64_i64_i64_catching.restype = CallResultI64

    lib.lljit_inspect_object.argtypes = [ctypes.c_char_p, ctypes.c_uint64]

    lib.lljit_inspect_object.restype = StringResult

    lib.lljit_inspect_object_file.argtypes = [ctypes.c_char_p]

    lib.lljit_inspect_object_file.restype = StringResult
