"""Bind session, resource, and target APIs to their ctypes signatures."""

from __future__ import annotations

import ctypes

from lljit._loader_types import (
    ErrorReporterCallback,
    NativeTargetOptions,
    ResourceManagerRemoveCallback,
    ResourceManagerTransferCallback,
    StringResult,
)

def bind_session_api(lib: ctypes.CDLL) -> None:
    """Bind session, resource, and target APIs in declaration order."""

    lib.lljit_jitdylib_create_resource_tracker.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_create_resource_tracker.restype = ctypes.c_void_p

    lib.lljit_jitdylib_default_resource_tracker.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_default_resource_tracker.restype = ctypes.c_void_p

    lib.lljit_resource_tracker_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_resource_tracker_destroy.restype = None

    lib.lljit_resource_tracker_remove.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]

    lib.lljit_resource_tracker_remove.restype = ctypes.c_int

    lib.lljit_resource_tracker_transfer_to.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_resource_tracker_transfer_to.restype = ctypes.c_int

    lib.lljit_resource_tracker_is_closed.argtypes = [ctypes.c_void_p]

    lib.lljit_resource_tracker_is_closed.restype = ctypes.c_int

    lib.lljit_resource_tracker_resource_key.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_resource_tracker_resource_key.restype = ctypes.c_uint64

    lib.lljit_thread_safe_context_create.argtypes = [ctypes.POINTER(ctypes.c_void_p)]

    lib.lljit_thread_safe_context_create.restype = ctypes.c_void_p

    lib.lljit_thread_safe_context_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_thread_safe_context_destroy.restype = None

    lib.lljit_thread_safe_context_is_closed.argtypes = [ctypes.c_void_p]

    lib.lljit_thread_safe_context_is_closed.restype = ctypes.c_int

    lib.lljit_execution_session_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_execution_session_destroy.restype = None

    lib.lljit_execution_session_target_triple.argtypes = [ctypes.c_void_p]

    lib.lljit_execution_session_target_triple.restype = ctypes.c_char_p

    lib.lljit_execution_session_page_size.argtypes = [ctypes.c_void_p]

    lib.lljit_execution_session_page_size.restype = ctypes.c_uint64

    lib.lljit_execution_session_dump.argtypes = [ctypes.c_void_p]

    lib.lljit_execution_session_dump.restype = StringResult

    lib.lljit_execution_session_create_jitdylib.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_execution_session_create_jitdylib.restype = ctypes.c_void_p

    lib.lljit_execution_session_create_bare_jitdylib.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_execution_session_create_bare_jitdylib.restype = ctypes.c_void_p

    lib.lljit_execution_session_get_jitdylib_by_name.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_execution_session_get_jitdylib_by_name.restype = ctypes.c_void_p

    lib.lljit_execution_session_remove_jitdylib.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_execution_session_remove_jitdylib.restype = ctypes.c_int

    lib.lljit_execution_session_remove_jitdylibs.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_execution_session_remove_jitdylibs.restype = ctypes.c_int

    lib.lljit_execution_session_intern.argtypes = [ctypes.c_void_p, ctypes.c_char_p]

    lib.lljit_execution_session_intern.restype = StringResult

    lib.lljit_execution_session_symbol_pool_empty.argtypes = [ctypes.c_void_p]

    lib.lljit_execution_session_symbol_pool_empty.restype = ctypes.c_int

    lib.lljit_execution_session_report_error.argtypes = [ctypes.c_void_p, ctypes.c_char_p]

    lib.lljit_execution_session_report_error.restype = None

    lib.lljit_execution_session_set_error_reporter.argtypes = [
        ctypes.c_void_p,
        ErrorReporterCallback,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_execution_session_set_error_reporter.restype = ctypes.c_int

    lib.lljit_execution_session_clear_error_reporter.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_execution_session_clear_error_reporter.restype = ctypes.c_int

    lib.lljit_execution_session_register_resource_manager.argtypes = [
        ctypes.c_void_p,
        ResourceManagerRemoveCallback,
        ResourceManagerTransferCallback,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_execution_session_register_resource_manager.restype = ctypes.c_void_p

    lib.lljit_resource_manager_unregister.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_resource_manager_unregister.restype = ctypes.c_int

    lib.lljit_resource_manager_is_closed.argtypes = [ctypes.c_void_p]

    lib.lljit_resource_manager_is_closed.restype = ctypes.c_int

    lib.lljit_resource_manager_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_resource_manager_destroy.restype = None

    lib.lljit_jtmb_detect_host.argtypes = [ctypes.POINTER(ctypes.c_void_p)]

    lib.lljit_jtmb_detect_host.restype = ctypes.c_void_p

    lib.lljit_jtmb_create_for_triple.argtypes = [ctypes.c_char_p, ctypes.POINTER(ctypes.c_void_p)]

    lib.lljit_jtmb_create_for_triple.restype = ctypes.c_void_p

    lib.lljit_jtmb_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_jtmb_destroy.restype = None

    lib.lljit_jtmb_target_triple.argtypes = [ctypes.c_void_p]

    lib.lljit_jtmb_target_triple.restype = ctypes.c_char_p

    lib.lljit_jtmb_cpu.argtypes = [ctypes.c_void_p]

    lib.lljit_jtmb_cpu.restype = ctypes.c_char_p

    lib.lljit_jtmb_features.argtypes = [ctypes.c_void_p]

    lib.lljit_jtmb_features.restype = ctypes.c_char_p

    lib.lljit_jtmb_relocation_model.argtypes = [ctypes.c_void_p]

    lib.lljit_jtmb_relocation_model.restype = ctypes.c_char_p

    lib.lljit_jtmb_code_model.argtypes = [ctypes.c_void_p]

    lib.lljit_jtmb_code_model.restype = ctypes.c_char_p

    lib.lljit_jtmb_target_options.argtypes = [ctypes.c_void_p]

    lib.lljit_jtmb_target_options.restype = NativeTargetOptions

    lib.lljit_jtmb_set_cpu.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.POINTER(ctypes.c_void_p)]

    lib.lljit_jtmb_set_cpu.restype = ctypes.c_int

    lib.lljit_jtmb_set_features.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.POINTER(ctypes.c_void_p)]

    lib.lljit_jtmb_set_features.restype = ctypes.c_int

    lib.lljit_jtmb_add_features.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jtmb_add_features.restype = ctypes.c_int

    lib.lljit_jtmb_set_codegen_opt_level.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jtmb_set_codegen_opt_level.restype = ctypes.c_int

    lib.lljit_jtmb_set_relocation_model.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jtmb_set_relocation_model.restype = ctypes.c_int

    lib.lljit_jtmb_set_code_model.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jtmb_set_code_model.restype = ctypes.c_int

    lib.lljit_jtmb_set_target_options.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(NativeTargetOptions),
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jtmb_set_target_options.restype = ctypes.c_int

    lib.lljit_jtmb_default_data_layout.argtypes = [ctypes.c_void_p]

    lib.lljit_jtmb_default_data_layout.restype = StringResult

    lib.lljit_jtmb_create_target_machine.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]

    lib.lljit_jtmb_create_target_machine.restype = ctypes.c_int

    lib.lljit_mangle_and_interner_create.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_mangle_and_interner_create.restype = ctypes.c_void_p

    lib.lljit_mangle_and_interner_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_mangle_and_interner_destroy.restype = None

    lib.lljit_mangle_and_interner_mangle.argtypes = [ctypes.c_void_p, ctypes.c_char_p]

    lib.lljit_mangle_and_interner_mangle.restype = StringResult

    lib.lljit_cxx_runtime_overrides_create.argtypes = []

    lib.lljit_cxx_runtime_overrides_create.restype = ctypes.c_void_p

    lib.lljit_cxx_runtime_overrides_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_cxx_runtime_overrides_destroy.restype = None

    lib.lljit_cxx_runtime_overrides_enable.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cxx_runtime_overrides_enable.restype = ctypes.c_int

    lib.lljit_cxx_runtime_overrides_run_destructors.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_cxx_runtime_overrides_run_destructors.restype = ctypes.c_int

    lib.lljit_ctor_dtor_runner_create.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_ctor_dtor_runner_create.restype = ctypes.c_void_p

    lib.lljit_ctor_dtor_runner_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_ctor_dtor_runner_destroy.restype = None

    lib.lljit_ctor_dtor_runner_add_constructors.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_ctor_dtor_runner_add_constructors.restype = ctypes.c_int

    lib.lljit_ctor_dtor_runner_add_destructors.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_ctor_dtor_runner_add_destructors.restype = ctypes.c_int

    lib.lljit_ctor_dtor_runner_run.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_ctor_dtor_runner_run.restype = ctypes.c_int

    lib.lljit_parse_ir_module.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_parse_ir_module.restype = ctypes.c_void_p

    lib.lljit_parse_bitcode_module.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_parse_bitcode_module.restype = ctypes.c_void_p

    lib.lljit_thread_safe_module_destroy.argtypes = [ctypes.c_void_p]

    lib.lljit_thread_safe_module_destroy.restype = None

    lib.lljit_thread_safe_module_source_name.argtypes = [ctypes.c_void_p]

    lib.lljit_thread_safe_module_source_name.restype = ctypes.c_char_p

    lib.lljit_thread_safe_module_is_consumed.argtypes = [ctypes.c_void_p]

    lib.lljit_thread_safe_module_is_consumed.restype = ctypes.c_int

    lib.lljit_jitdylib_add_thread_safe_module.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_add_thread_safe_module.restype = ctypes.c_int

    lib.lljit_jitdylib_define_basic_ir_materialization_unit.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_define_basic_ir_materialization_unit.restype = ctypes.c_int

    lib.lljit_jitdylib_define_basic_object_materialization_unit.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_uint64,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_define_basic_object_materialization_unit.restype = ctypes.c_int

    lib.lljit_jitdylib_define_basic_object_file_materialization_unit.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_define_basic_object_file_materialization_unit.restype = ctypes.c_int

    lib.lljit_jitdylib_add_ir.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_add_ir.restype = ctypes.c_int

    lib.lljit_jitdylib_add_bitcode.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_uint64,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_add_bitcode.restype = ctypes.c_int

    lib.lljit_jitdylib_add_object.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_uint64,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_add_object.restype = ctypes.c_int

    lib.lljit_jitdylib_add_object_file.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    lib.lljit_jitdylib_add_object_file.restype = ctypes.c_int
