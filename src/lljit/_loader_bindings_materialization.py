"""Bind linking and materialization APIs to their ctypes signatures."""

from __future__ import annotations

import ctypes

from lljit._loader_types import (
    LazyCallThroughNotifyResolvedCallback,
    StringResult,
    SymbolResult,
    U64Result,
)

def bind_materialization_api(lib: ctypes.CDLL) -> None:
    """Bind linking and materialization APIs in declaration order."""

    lib.lljit_create_static_archive.argtypes = [
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.c_uint64,
    ]

    lib.lljit_create_static_archive.restype = U64Result

    lib.lljit_executable_linker_capabilities.restype = StringResult

    lib.lljit_executable_linker_arguments.argtypes = [
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.c_uint64,
    ]

    lib.lljit_executable_linker_arguments.restype = StringResult

    lib.lljit_link_executable.argtypes = [
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.c_uint64,
    ]

    lib.lljit_link_executable.restype = U64Result

    lib.lljit_shared_library_linker_capabilities.restype = StringResult

    lib.lljit_shared_library_linker_arguments.argtypes = [
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.c_uint64,
    ]

    lib.lljit_shared_library_linker_arguments.restype = StringResult

    lib.lljit_link_shared_library.argtypes = [
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.c_uint64,
    ]

    lib.lljit_link_shared_library.restype = U64Result

    lib.lljit_eh_test_throw_i64_address.restype = ctypes.c_uint64

    lib.lljit_eh_test_personality_address.restype = ctypes.c_uint64

    lib.lljit_eh_test_cxa_begin_catch_address.restype = ctypes.c_uint64

    lib.lljit_eh_test_cxa_end_catch_address.restype = ctypes.c_uint64

    lib.lljit_eh_test_cxa_rethrow_address.restype = ctypes.c_uint64

    lib.lljit_eh_test_cleanup_marker_address.restype = ctypes.c_uint64

    lib.lljit_eh_test_cleanup_counter_reset.restype = None

    lib.lljit_eh_test_cleanup_counter_value.restype = ctypes.c_uint64

    lib.lljit_error_message.argtypes = [ctypes.c_void_p]

    lib.lljit_error_message.restype = ctypes.c_char_p

    lib.lljit_error_kind.argtypes = [ctypes.c_void_p]

    lib.lljit_error_kind.restype = ctypes.c_uint32

    lib.lljit_error_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_error_destroy.restype = None

    lib.lljit_string_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_string_destroy.restype = None

    lib.lljit_transform_output_set_bytes.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint64]

    lib.lljit_transform_output_set_bytes.restype = None

    lib.lljit_transform_output_set_error.argtypes = [ctypes.c_void_p, ctypes.c_char_p]

    lib.lljit_transform_output_set_error.restype = None

    lib.lljit_local_indirect_stubs_manager_create.argtypes = [
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_local_indirect_stubs_manager_create.restype = ctypes.c_void_p

    lib.lljit_indirect_stubs_manager_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_indirect_stubs_manager_destroy.restype = None

    lib.lljit_indirect_stubs_manager_is_closed.argtypes = [ctypes.c_void_p]

    lib.lljit_indirect_stubs_manager_is_closed.restype = ctypes.c_int

    lib.lljit_indirect_stubs_manager_create_stub.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_uint64,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_indirect_stubs_manager_create_stub.restype = ctypes.c_int

    lib.lljit_indirect_stubs_manager_create_stubs.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.POINTER(ctypes.c_uint64),
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_indirect_stubs_manager_create_stubs.restype = ctypes.c_int

    lib.lljit_indirect_stubs_manager_find_stub.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_int,
    ]

    lib.lljit_indirect_stubs_manager_find_stub.restype = SymbolResult

    lib.lljit_indirect_stubs_manager_find_pointer.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
    ]

    lib.lljit_indirect_stubs_manager_find_pointer.restype = SymbolResult

    lib.lljit_indirect_stubs_manager_update_pointer.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_indirect_stubs_manager_update_pointer.restype = ctypes.c_int

    lib.lljit_local_lazy_call_through_manager_create.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_local_lazy_call_through_manager_create.restype = ctypes.c_void_p

    lib.lljit_lazy_call_through_manager_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_lazy_call_through_manager_destroy.restype = None

    lib.lljit_lazy_call_through_manager_is_closed.argtypes = [ctypes.c_void_p]

    lib.lljit_lazy_call_through_manager_is_closed.restype = ctypes.c_int

    lib.lljit_lazy_call_through_manager_get_trampoline.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_int,
    ]

    lib.lljit_lazy_call_through_manager_get_trampoline.restype = U64Result

    lib.lljit_lazy_call_through_manager_get_trampoline_with_notify.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_int,
        LazyCallThroughNotifyResolvedCallback,
        ctypes.c_void_p,
    ]

    lib.lljit_lazy_call_through_manager_get_trampoline_with_notify.restype = U64Result

    lib.lljit_lazy_call_through_manager_last_resolved_address.argtypes = [ctypes.c_void_p]

    lib.lljit_lazy_call_through_manager_last_resolved_address.restype = ctypes.c_uint64

    lib.lljit_materialization_result_set_error.argtypes = [ctypes.c_void_p, ctypes.c_char_p]

    lib.lljit_materialization_result_set_error.restype = None

    lib.lljit_materialization_result_set_absolute_symbol.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_uint64,
    ]

    lib.lljit_materialization_result_set_absolute_symbol.restype = None

    lib.lljit_materialization_result_set_absolute_symbol_with_flags.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_uint64,
        ctypes.c_uint32,
        ctypes.c_uint32,
    ]

    lib.lljit_materialization_result_set_absolute_symbol_with_flags.restype = None

    lib.lljit_materialization_result_define_materializing_symbol.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
    ]

    lib.lljit_materialization_result_define_materializing_symbol.restype = None

    lib.lljit_materialization_result_defer_symbols.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.c_uint64,
    ]

    lib.lljit_materialization_result_defer_symbols.restype = None

    lib.lljit_materialization_result_replace_absolute_symbol.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_uint64,
    ]

    lib.lljit_materialization_result_replace_absolute_symbol.restype = None

    lib.lljit_materialization_result_replace_absolute_symbol_with_flags.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_uint64,
        ctypes.c_uint32,
        ctypes.c_uint32,
    ]

    lib.lljit_materialization_result_replace_absolute_symbol_with_flags.restype = None

    lib.lljit_materialization_result_delegate_absolute_symbol.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_uint64,
    ]

    lib.lljit_materialization_result_delegate_absolute_symbol.restype = None

    lib.lljit_materialization_result_delegate_absolute_symbol_with_flags.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_uint64,
        ctypes.c_uint32,
        ctypes.c_uint32,
    ]

    lib.lljit_materialization_result_delegate_absolute_symbol_with_flags.restype = None

    lib.lljit_materialization_result_delegate_symbols.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_materialization_result_delegate_symbols.restype = ctypes.c_void_p

    lib.lljit_materialization_responsibility_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_materialization_responsibility_destroy.restype = None

    lib.lljit_materialization_responsibility_is_closed.argtypes = [ctypes.c_void_p]

    lib.lljit_materialization_responsibility_is_closed.restype = ctypes.c_int

    lib.lljit_materialization_responsibility_target_jitdylib_name.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_materialization_responsibility_target_jitdylib_name.restype = ctypes.c_char_p

    lib.lljit_materialization_responsibility_resource_tracker.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_materialization_responsibility_resource_tracker.restype = ctypes.c_void_p

    lib.lljit_materialization_responsibility_resource_key.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_materialization_responsibility_resource_key.restype = ctypes.c_uint64

    lib.lljit_materialization_responsibility_notify_resolved_absolute_symbols.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.POINTER(ctypes.c_uint64),
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_materialization_responsibility_notify_resolved_absolute_symbols.restype = ctypes.c_int

    lib.lljit_materialization_responsibility_define_materializing_symbols.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.POINTER(ctypes.c_uint32),
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_materialization_responsibility_define_materializing_symbols.restype = ctypes.c_int

    lib.lljit_materialization_responsibility_add_emitted_dependency.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.c_uint64,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.c_uint64,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_materialization_responsibility_add_emitted_dependency.restype = ctypes.c_int

    lib.lljit_materialization_responsibility_notify_emitted.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_materialization_responsibility_notify_emitted.restype = ctypes.c_int

    lib.lljit_materialization_responsibility_fail.argtypes = [ctypes.c_void_p]

    lib.lljit_materialization_responsibility_fail.restype = None

    lib.lljit_materialization_responsibility_fail_with_message.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
    ]

    lib.lljit_materialization_responsibility_fail_with_message.restype = None

    lib.lljit_materialization_result_resource_tracker.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_materialization_result_resource_tracker.restype = ctypes.c_void_p

    lib.lljit_materialization_result_resource_key.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_materialization_result_resource_key.restype = ctypes.c_uint64

    lib.lljit_materialization_result_add_emitted_dependency.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.c_uint64,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.c_uint64,
        ctypes.c_int,
    ]

    lib.lljit_materialization_result_add_emitted_dependency.restype = None

    lib.lljit_materialization_result_unit_name.argtypes = [ctypes.c_void_p]

    lib.lljit_materialization_result_unit_name.restype = ctypes.c_char_p

    lib.lljit_materialization_result_target_jitdylib_name.argtypes = [ctypes.c_void_p]

    lib.lljit_materialization_result_target_jitdylib_name.restype = ctypes.c_char_p

    lib.lljit_materialization_result_responsible_symbol_count.argtypes = [ctypes.c_void_p]

    lib.lljit_materialization_result_responsible_symbol_count.restype = ctypes.c_uint64

    lib.lljit_materialization_result_responsible_symbol.argtypes = [ctypes.c_void_p, ctypes.c_uint64]

    lib.lljit_materialization_result_responsible_symbol.restype = ctypes.c_char_p

    lib.lljit_materialization_result_responsible_symbol_flags.argtypes = [ctypes.c_void_p, ctypes.c_uint64]

    lib.lljit_materialization_result_responsible_symbol_flags.restype = ctypes.c_uint32

    lib.lljit_materialization_result_responsible_symbol_target_flags.argtypes = [ctypes.c_void_p, ctypes.c_uint64]

    lib.lljit_materialization_result_responsible_symbol_target_flags.restype = ctypes.c_uint32

    lib.lljit_materialization_result_requested_symbol_count.argtypes = [ctypes.c_void_p]

    lib.lljit_materialization_result_requested_symbol_count.restype = ctypes.c_uint64

    lib.lljit_materialization_result_requested_symbol.argtypes = [ctypes.c_void_p, ctypes.c_uint64]

    lib.lljit_materialization_result_requested_symbol.restype = ctypes.c_char_p

    lib.lljit_materialization_result_requested_symbol_flags.argtypes = [ctypes.c_void_p, ctypes.c_uint64]

    lib.lljit_materialization_result_requested_symbol_flags.restype = ctypes.c_uint32

    lib.lljit_materialization_result_requested_symbol_target_flags.argtypes = [ctypes.c_void_p, ctypes.c_uint64]

    lib.lljit_materialization_result_requested_symbol_target_flags.restype = ctypes.c_uint32

    lib.lljit_materialization_result_initializer_symbol.argtypes = [ctypes.c_void_p]

    lib.lljit_materialization_result_initializer_symbol.restype = ctypes.c_char_p
