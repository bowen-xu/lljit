"""ctypes structures and callback signatures shared by LLJIT C-ABI binders."""

from __future__ import annotations

import ctypes

class NativeLibraryNotFoundError(RuntimeError):
    """Raised when the packaged native library cannot be located."""

class U64Result(ctypes.Structure):
    """Native result struct for functions returning a uint64 payload."""

    _fields_ = [
        ("ok", ctypes.c_int),
        ("value", ctypes.c_uint64),
        ("error", ctypes.c_void_p),
    ]

class StringResult(ctypes.Structure):
    """Native result struct for functions returning an owned UTF-8 string."""

    _fields_ = [
        ("ok", ctypes.c_int),
        ("value", ctypes.c_void_p),
        ("error", ctypes.c_void_p),
    ]

class BytesResult(ctypes.Structure):
    """Native result struct for functions returning owned binary data."""

    _fields_ = [
        ("ok", ctypes.c_int),
        ("value", ctypes.c_void_p),
        ("size", ctypes.c_uint64),
        ("error", ctypes.c_void_p),
    ]

class SymbolResult(ctypes.Structure):
    """Native result struct for functions returning a symbol address and flags."""

    _fields_ = [
        ("ok", ctypes.c_int),
        ("address", ctypes.c_uint64),
        ("flags", ctypes.c_uint32),
        ("target_flags", ctypes.c_uint32),
        ("error", ctypes.c_void_p),
    ]

class EngineOptions(ctypes.Structure):
    """Native engine creation options."""

    _fields_ = [
        ("target_triple", ctypes.c_char_p),
        ("data_layout", ctypes.c_char_p),
        ("cpu", ctypes.c_char_p),
        ("features", ctypes.c_char_p),
        ("opt_level", ctypes.c_int),
        ("use_jitlink", ctypes.c_int),
        ("expose_current_process_symbols", ctypes.c_int),
        ("num_compile_threads", ctypes.c_int),
        ("support_concurrent_compilation", ctypes.c_int),
        ("platform_setup", ctypes.c_int),
        ("compile_function_creator", ctypes.c_int),
        ("pre_platform_eh_frame_registration_plugin", ctypes.c_int),
        ("pre_platform_unwind_info_registration_plugin", ctypes.c_int),
        ("process_symbols_jitdylib_setup", ctypes.c_int),
        ("lazy_compile_failure_addr", ctypes.c_uint64),
        ("lazy_partition_function", ctypes.c_int),
    ]

class NativeIRManglingOptions(ctypes.Structure):
    """Native snapshot of LLVM IRSymbolMapper::ManglingOptions."""

    _fields_ = [
        ("emulated_tls", ctypes.c_int),
    ]

class CallResultI64(ctypes.Structure):
    """Native safe-entry result for an int64 return value."""

    _fields_ = [
        ("ok", ctypes.c_int),
        ("uncaught_exception", ctypes.c_int),
        ("value", ctypes.c_int64),
        ("error", ctypes.c_void_p),
    ]

class CallResultI32(ctypes.Structure):
    """Native safe-entry result for an int32 return value."""

    _fields_ = [
        ("ok", ctypes.c_int),
        ("uncaught_exception", ctypes.c_int),
        ("value", ctypes.c_int32),
        ("error", ctypes.c_void_p),
    ]

class CallResultPtr(ctypes.Structure):
    """Native safe-entry result for a pointer return value."""

    _fields_ = [
        ("ok", ctypes.c_int),
        ("uncaught_exception", ctypes.c_int),
        ("value", ctypes.c_uint64),
        ("error", ctypes.c_void_p),
    ]

class CallResultVoid(ctypes.Structure):
    """Native safe-entry result for a void return value."""

    _fields_ = [
        ("ok", ctypes.c_int),
        ("uncaught_exception", ctypes.c_int),
        ("error", ctypes.c_void_p),
    ]

class NativeEHCapabilities(ctypes.Structure):
    """Native EH capability result."""

    _fields_ = [
        ("jitlink_enabled", ctypes.c_int),
        ("supports_eh_frame_registration", ctypes.c_int),
        ("supports_platform_unwind", ctypes.c_int),
        ("supports_native_throw_through_jit", ctypes.c_int),
        ("platform_abi", ctypes.c_char_p),
    ]

class NativeMCTargetOptions(ctypes.Structure):
    """Native snapshot of scalar LLVM MCTargetOptions fields."""

    _fields_ = [
        ("mc_relax_all", ctypes.c_int),
        ("mc_no_exec_stack", ctypes.c_int),
        ("mc_fatal_warnings", ctypes.c_int),
        ("mc_no_warn", ctypes.c_int),
        ("mc_no_deprecated_warn", ctypes.c_int),
        ("mc_no_type_check", ctypes.c_int),
        ("mc_save_temp_labels", ctypes.c_int),
        ("mc_incremental_linker_compatible", ctypes.c_int),
        ("fdpic", ctypes.c_int),
        ("show_mc_encoding", ctypes.c_int),
        ("show_mc_inst", ctypes.c_int),
        ("asm_verbose", ctypes.c_int),
        ("preserve_asm_comments", ctypes.c_int),
        ("dwarf64", ctypes.c_int),
        ("crel", ctypes.c_int),
        ("implicit_map_syms", ctypes.c_int),
        ("x86_relax_relocations", ctypes.c_int),
        ("x86_sse2avx", ctypes.c_int),
        ("output_asm_variant_present", ctypes.c_int),
        ("output_asm_variant", ctypes.c_uint32),
        ("emit_dwarf_unwind", ctypes.c_int),
        ("dwarf_version", ctypes.c_int),
        ("mc_use_dwarf_directory", ctypes.c_int),
        ("compress_debug_sections", ctypes.c_int),
        ("abi_name", ctypes.c_char_p),
        ("assembly_language", ctypes.c_char_p),
        ("split_dwarf_file", ctypes.c_char_p),
        ("as_secure_log_file", ctypes.c_char_p),
        ("argv0", ctypes.c_char_p),
        ("commandline_args", ctypes.c_char_p),
        ("ias_search_paths", ctypes.POINTER(ctypes.c_char_p)),
        ("ias_search_paths_count", ctypes.c_uint64),
        ("inst_printer_options", ctypes.POINTER(ctypes.c_char_p)),
        ("inst_printer_options_count", ctypes.c_uint64),
        ("emit_compact_unwind_non_canonical", ctypes.c_int),
        ("emit_sframe_unwind", ctypes.c_int),
        ("ppc_use_full_register_names", ctypes.c_int),
    ]

class NativeTargetOptions(ctypes.Structure):
    """Native snapshot of scalar LLVM TargetOptions fields."""

    _fields_ = [
        ("binutils_version_major", ctypes.c_int),
        ("binutils_version_minor", ctypes.c_int),
        ("no_infs_fp_math", ctypes.c_int),
        ("no_nans_fp_math", ctypes.c_int),
        ("no_trapping_fp_math", ctypes.c_int),
        ("no_signed_zeros_fp_math", ctypes.c_int),
        ("enable_aix_extended_altivec_abi", ctypes.c_int),
        ("honor_sign_dependent_rounding_fp_math_option", ctypes.c_int),
        ("no_zeros_in_bss", ctypes.c_int),
        ("guaranteed_tail_call_opt", ctypes.c_int),
        ("stack_symbol_ordering", ctypes.c_int),
        ("enable_fast_isel", ctypes.c_int),
        ("enable_global_isel", ctypes.c_int),
        ("global_isel_abort", ctypes.c_int),
        ("swift_async_frame_pointer", ctypes.c_int),
        ("use_init_array", ctypes.c_int),
        ("disable_integrated_as", ctypes.c_int),
        ("function_sections", ctypes.c_int),
        ("data_sections", ctypes.c_int),
        ("ignore_xcoff_visibility", ctypes.c_int),
        ("xcoff_traceback_table", ctypes.c_int),
        ("unique_section_names", ctypes.c_int),
        ("unique_basic_block_section_names", ctypes.c_int),
        ("separate_named_sections", ctypes.c_int),
        ("trap_unreachable", ctypes.c_int),
        ("no_trap_after_noreturn", ctypes.c_int),
        ("tls_size", ctypes.c_int),
        ("emulated_tls", ctypes.c_int),
        ("enable_tlsdesc", ctypes.c_int),
        ("enable_ipra", ctypes.c_int),
        ("emit_stack_size_section", ctypes.c_int),
        ("enable_machine_outliner", ctypes.c_int),
        ("enable_machine_function_splitter", ctypes.c_int),
        ("enable_static_data_partitioning", ctypes.c_int),
        ("supports_default_outlining", ctypes.c_int),
        ("emit_addrsig", ctypes.c_int),
        ("bb_addr_map", ctypes.c_int),
        ("bb_sections", ctypes.c_int),
        ("bb_sections_func_list", ctypes.c_char_p),
        ("bb_sections_func_list_size", ctypes.c_uint64),
        ("emit_call_graph_section", ctypes.c_int),
        ("emit_call_site_info", ctypes.c_int),
        ("supports_debug_entry_values", ctypes.c_int),
        ("enable_debug_entry_values", ctypes.c_int),
        ("value_tracking_variable_locations", ctypes.c_int),
        ("force_dwarf_frame_section", ctypes.c_int),
        ("xray_function_index", ctypes.c_int),
        ("debug_strict_dwarf", ctypes.c_int),
        ("hotpatch", ctypes.c_int),
        ("ppc_gen_scalar_mass_entries", ctypes.c_int),
        ("jmc_instrument", ctypes.c_int),
        ("enable_cfi_fixup", ctypes.c_int),
        ("mis_expect", ctypes.c_int),
        ("xcoff_read_only_pointers", ctypes.c_int),
        ("verify_arg_abi_compliance", ctypes.c_int),
        ("stack_usage_output", ctypes.c_char_p),
        ("loop_alignment", ctypes.c_uint32),
        ("float_abi_type", ctypes.c_int),
        ("allow_fp_op_fusion", ctypes.c_int),
        ("thread_model", ctypes.c_int),
        ("eabi_version", ctypes.c_int),
        ("debugger_tuning", ctypes.c_int),
        ("vec_lib", ctypes.c_int),
        ("exception_model", ctypes.c_int),
        ("mc_options", NativeMCTargetOptions),
        ("object_filename_for_debug", ctypes.c_char_p),
    ]

ObjectTransformCallback = ctypes.CFUNCTYPE(
    ctypes.c_int,
    ctypes.c_char_p,
    ctypes.c_void_p,
    ctypes.c_uint64,
    ctypes.c_void_p,
    ctypes.c_void_p,
)

IRTransformCallback = ctypes.CFUNCTYPE(
    ctypes.c_int,
    ctypes.c_char_p,
    ctypes.c_void_p,
    ctypes.c_uint64,
    ctypes.c_void_p,
    ctypes.c_void_p,
)

ObjectCacheGetCallback = ctypes.CFUNCTYPE(
    ctypes.c_int,
    ctypes.c_char_p,
    ctypes.c_void_p,
    ctypes.c_uint64,
    ctypes.c_void_p,
    ctypes.c_void_p,
)

ObjectCacheNotifyCallback = ctypes.CFUNCTYPE(
    ctypes.c_int,
    ctypes.c_char_p,
    ctypes.c_void_p,
    ctypes.c_uint64,
    ctypes.c_void_p,
    ctypes.c_uint64,
    ctypes.c_void_p,
    ctypes.c_void_p,
)

NotifyCreatedCallback = ctypes.CFUNCTYPE(
    ctypes.c_int,
    ctypes.c_char_p,
    ctypes.c_char_p,
    ctypes.c_char_p,
    ctypes.c_void_p,
    ctypes.c_void_p,
)

LazyCallThroughNotifyResolvedCallback = ctypes.CFUNCTYPE(
    ctypes.c_int,
    ctypes.c_uint64,
    ctypes.c_void_p,
    ctypes.c_void_p,
)

AbsoluteMaterializationCallback = ctypes.CFUNCTYPE(
    ctypes.c_int,
    ctypes.c_char_p,
    ctypes.POINTER(ctypes.c_char_p),
    ctypes.c_uint64,
    ctypes.c_void_p,
    ctypes.c_void_p,
)

AbsoluteDiscardCallback = ctypes.CFUNCTYPE(
    None,
    ctypes.c_char_p,
    ctypes.c_char_p,
    ctypes.c_void_p,
)

DynamicLibrarySymbolPredicateCallback = ctypes.CFUNCTYPE(
    ctypes.c_int,
    ctypes.c_char_p,
    ctypes.c_void_p,
)

DefinitionGeneratorCallback = ctypes.CFUNCTYPE(
    ctypes.c_int,
    ctypes.POINTER(ctypes.c_char_p),
    ctypes.POINTER(ctypes.c_uint8),
    ctypes.c_uint64,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_void_p,
    ctypes.c_void_p,
)

ErrorReporterCallback = ctypes.CFUNCTYPE(
    None,
    ctypes.c_char_p,
    ctypes.c_void_p,
)

ResourceManagerRemoveCallback = ctypes.CFUNCTYPE(
    ctypes.c_int,
    ctypes.c_char_p,
    ctypes.c_uint64,
    ctypes.c_void_p,
)

ResourceManagerTransferCallback = ctypes.CFUNCTYPE(
    None,
    ctypes.c_char_p,
    ctypes.c_uint64,
    ctypes.c_uint64,
    ctypes.c_void_p,
)

IRLayerNotifyCompiledCallback = ctypes.CFUNCTYPE(
    ctypes.c_int,
    ctypes.c_char_p,
    ctypes.POINTER(ctypes.c_char_p),
    ctypes.c_uint64,
    ctypes.c_void_p,
)
