"""Load the lljit native C ABI library with ctypes."""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path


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


def _library_names() -> list[str]:
    if sys.platform == "darwin":
        return ["liblljit_native.dylib"]
    if sys.platform.startswith("linux"):
        return ["liblljit_native.so"]
    if sys.platform == "win32":
        return ["lljit_native.dll"]
    return []


def _support_archive_names() -> list[str]:
    if sys.platform == "win32":
        return ["lljit_cy_support_runtime.lib"]
    return ["liblljit_cy_support_runtime.a"]


def _package_file_candidates(names: list[str]) -> list[Path]:
    package_dir = Path(__file__).resolve().parent
    candidates = [package_dir / name for name in names]
    for entry in sys.path:
        if not entry:
            continue
        base = Path(entry)
        candidates.extend(base / "lljit" / name for name in names)
    source_root = package_dir.parents[1] if len(package_dir.parents) > 1 else package_dir
    return candidates


def _find_native_library() -> Path:
    names = _library_names()
    candidates = _package_file_candidates(names)
    source_root = Path(__file__).resolve().parent.parents[1]
    candidates.extend(source_root.glob("build/*/liblljit_native.*"))
    for candidate in candidates:
        if candidate.exists():
            return candidate
    searched = ", ".join(str(path) for path in candidates) or "<unsupported platform>"
    raise NativeLibraryNotFoundError(f"could not find lljit native library; searched: {searched}")


def _find_optional_support_archive() -> Path | None:
    names = _support_archive_names()
    candidates = _package_file_candidates(names)
    source_root = Path(__file__).resolve().parent.parents[1]
    for name in names:
        candidates.extend(source_root.glob(f"build/*/{name}"))
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def _load_native() -> ctypes.CDLL:
    path = _find_native_library()
    lib = ctypes.CDLL(str(path))
    lib.lljit_native_abi_version.restype = ctypes.c_uint32
    lib.lljit_native_package_version.restype = ctypes.c_char_p
    lib.lljit_native_build_type.restype = ctypes.c_char_p
    lib.lljit_native_compiler_id.restype = ctypes.c_char_p
    lib.lljit_native_compiler_version.restype = ctypes.c_char_p
    lib.lljit_llvm_config_path.restype = ctypes.c_char_p
    lib.lljit_llvm_version.restype = ctypes.c_char_p
    lib.lljit_llvm_version_major.restype = ctypes.c_uint32
    lib.lljit_llvm_version_minor.restype = ctypes.c_uint32
    lib.lljit_llvm_version_patch.restype = ctypes.c_uint32
    lib.lljit_default_triple.restype = ctypes.c_char_p
    lib.lljit_supported_targets.restype = StringResult
    lib.lljit_cy_support_runtime_symbols.restype = StringResult
    lib.lljit_cy_support_runtime_info.restype = StringResult
    lib.lljit_verify_ir.argtypes = [
        ctypes.c_char_p,
        ctypes.c_char_p,
    ]
    lib.lljit_verify_ir.restype = StringResult
    lib.lljit_optimize_ir.argtypes = [
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_int,
    ]
    lib.lljit_optimize_ir.restype = StringResult
    lib.lljit_link_ir_modules.argtypes = [
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.c_uint64,
        ctypes.c_int,
    ]
    lib.lljit_link_ir_modules.restype = StringResult
    lib.lljit_emit_object.argtypes = [
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.c_int,
    ]
    lib.lljit_emit_object.restype = BytesResult
    lib.lljit_cy_ir_builder_probe.restype = StringResult
    lib.lljit_cy_ir_context_create.restype = ctypes.c_void_p
    lib.lljit_cy_ir_context_destroy.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_context_destroy.restype = None
    lib.lljit_cy_ir_type_destroy.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_type_destroy.restype = None
    lib.lljit_cy_ir_type_is_int.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_type_is_int.restype = ctypes.c_int
    lib.lljit_cy_ir_type_is_float.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_type_is_float.restype = ctypes.c_int
    lib.lljit_cy_ir_type_is_double.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_type_is_double.restype = ctypes.c_int
    lib.lljit_cy_ir_type_is_pointer.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_type_is_pointer.restype = ctypes.c_int
    lib.lljit_cy_ir_type_is_array.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_type_is_array.restype = ctypes.c_int
    lib.lljit_cy_ir_type_is_literal_struct.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_type_is_literal_struct.restype = ctypes.c_int
    lib.lljit_cy_ir_type_is_void.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_type_is_void.restype = ctypes.c_int
    lib.lljit_cy_ir_type_is_function.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_type_is_function.restype = ctypes.c_int
    lib.lljit_cy_ir_type_int_width.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_type_int_width.restype = U64Result
    lib.lljit_cy_ir_type_pointee_type.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_type_pointee_type.restype = ctypes.c_void_p
    lib.lljit_cy_ir_type_element_count.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_type_element_count.restype = U64Result
    lib.lljit_cy_ir_type_element_type.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_type_element_type.restype = ctypes.c_void_p
    lib.lljit_cy_ir_value_destroy.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_value_destroy.restype = None
    lib.lljit_cy_ir_value_is_function.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_value_is_function.restype = ctypes.c_int
    lib.lljit_cy_ir_value_is_global_variable.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_value_is_global_variable.restype = ctypes.c_int
    lib.lljit_cy_ir_value_type.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_value_type.restype = ctypes.c_void_p
    lib.lljit_cy_ir_value_name.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_value_name.restype = StringResult
    lib.lljit_cy_ir_value_set_name.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_value_set_name.restype = ctypes.c_int
    lib.lljit_cy_ir_function_is_declaration.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_function_is_declaration.restype = ctypes.c_int
    lib.lljit_cy_ir_module_destroy.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_module_destroy.restype = None
    lib.lljit_cy_ir_block_destroy.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_block_destroy.restype = None
    lib.lljit_cy_ir_builder_destroy.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_builder_destroy.restype = None
    lib.lljit_cy_ir_int_type.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_int_type.restype = ctypes.c_void_p
    lib.lljit_cy_ir_float_type.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_float_type.restype = ctypes.c_void_p
    lib.lljit_cy_ir_double_type.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_double_type.restype = ctypes.c_void_p
    lib.lljit_cy_ir_pointer_type.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_pointer_type.restype = ctypes.c_void_p
    lib.lljit_cy_ir_array_type.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_array_type.restype = ctypes.c_void_p
    lib.lljit_cy_ir_literal_struct_type.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_literal_struct_type.restype = ctypes.c_void_p
    lib.lljit_cy_ir_void_type.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_void_type.restype = ctypes.c_void_p
    lib.lljit_cy_ir_function_type.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_function_type.restype = ctypes.c_void_p
    lib.lljit_cy_ir_function_type_arg_count.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_function_type_arg_count.restype = U64Result
    lib.lljit_cy_ir_function_type_arg_type.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_function_type_arg_type.restype = ctypes.c_void_p
    lib.lljit_cy_ir_function_type_return_type.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_function_type_return_type.restype = ctypes.c_void_p
    lib.lljit_cy_ir_module_create.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_module_create.restype = ctypes.c_void_p
    lib.lljit_cy_ir_module_set_triple.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_module_set_triple.restype = ctypes.c_int
    lib.lljit_cy_ir_module_ir.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_module_ir.restype = StringResult
    lib.lljit_cy_ir_module_find_global.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_module_find_global.restype = ctypes.c_void_p
    lib.lljit_cy_ir_module_get_global.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_module_get_global.restype = ctypes.c_void_p
    lib.lljit_cy_ir_const_int.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_int64,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_const_int.restype = ctypes.c_void_p
    lib.lljit_cy_ir_const_null.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_const_null.restype = ctypes.c_void_p
    lib.lljit_cy_ir_const_float.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_double,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_const_float.restype = ctypes.c_void_p
    lib.lljit_cy_ir_const_bytes.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_const_bytes.restype = ctypes.c_void_p
    lib.lljit_cy_ir_const_aggregate.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_const_aggregate.restype = ctypes.c_void_p
    lib.lljit_cy_ir_const_bitcast.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_const_bitcast.restype = ctypes.c_void_p
    lib.lljit_cy_ir_const_gep.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_const_gep.restype = ctypes.c_void_p
    lib.lljit_cy_ir_function_create.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_function_create.restype = ctypes.c_void_p
    lib.lljit_cy_ir_function_arg_count.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_function_arg_count.restype = U64Result
    lib.lljit_cy_ir_function_arg.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_function_arg.restype = ctypes.c_void_p
    lib.lljit_cy_ir_function_arg_type.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_function_arg_type.restype = ctypes.c_void_p
    lib.lljit_cy_ir_function_return_type.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_function_return_type.restype = ctypes.c_void_p
    lib.lljit_cy_ir_global_variable_create.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_global_variable_create.restype = ctypes.c_void_p
    lib.lljit_cy_ir_value_set_linkage.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_value_set_linkage.restype = ctypes.c_int
    lib.lljit_cy_ir_function_set_personality.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_function_set_personality.restype = ctypes.c_int
    lib.lljit_cy_ir_function_add_attribute.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_function_add_attribute.restype = ctypes.c_int
    lib.lljit_cy_ir_global_set_constant.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_global_set_constant.restype = ctypes.c_int
    lib.lljit_cy_ir_global_set_initializer.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_global_set_initializer.restype = ctypes.c_int
    lib.lljit_cy_ir_append_basic_block.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_append_basic_block.restype = ctypes.c_void_p
    lib.lljit_cy_ir_block_name.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_block_name.restype = StringResult
    lib.lljit_cy_ir_block_is_terminated.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_block_is_terminated.restype = U64Result
    lib.lljit_cy_ir_block_is_empty.argtypes = [ctypes.c_void_p]
    lib.lljit_cy_ir_block_is_empty.restype = U64Result
    lib.lljit_cy_ir_builder_at.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_builder_at.restype = ctypes.c_void_p
    lib.lljit_cy_ir_builder_position_at_end.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_builder_position_at_end.restype = ctypes.c_int
    lib.lljit_cy_ir_builder_current_block.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_builder_current_block.restype = ctypes.c_void_p
    lib.lljit_cy_ir_builder_current_function.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_builder_current_function.restype = ctypes.c_void_p
    lib.lljit_cy_ir_builder_return.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_builder_return.restype = ctypes.c_void_p
    lib.lljit_cy_ir_builder_return_void.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_builder_return_void.restype = ctypes.c_void_p
    lib.lljit_cy_ir_builder_unreachable.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_builder_unreachable.restype = ctypes.c_void_p
    lib.lljit_cy_ir_builder_branch.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_builder_branch.restype = ctypes.c_void_p
    lib.lljit_cy_ir_builder_conditional_branch.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_builder_conditional_branch.restype = ctypes.c_void_p
    lib.lljit_cy_ir_builder_switch.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_builder_switch.restype = ctypes.c_void_p
    lib.lljit_cy_ir_switch_add_case.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_switch_add_case.restype = ctypes.c_int
    lib.lljit_cy_ir_builder_alloca.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_builder_alloca.restype = ctypes.c_void_p
    lib.lljit_cy_ir_builder_load.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_builder_load.restype = ctypes.c_void_p
    lib.lljit_cy_ir_builder_store.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_builder_store.restype = ctypes.c_void_p
    lib.lljit_cy_ir_builder_bitcast.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_builder_bitcast.restype = ctypes.c_void_p
    lib.lljit_cy_ir_builder_gep.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_uint64,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_builder_gep.restype = ctypes.c_void_p
    lib.lljit_cy_ir_builder_extract_value.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_uint64,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_builder_extract_value.restype = ctypes.c_void_p
    lib.lljit_cy_ir_builder_insert_value.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_uint64,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_builder_insert_value.restype = ctypes.c_void_p
    for _cy_ir_binary_name in (
        "add",
        "sub",
        "mul",
        "fadd",
        "fsub",
        "fmul",
        "fdiv",
        "sdiv",
        "udiv",
        "srem",
        "urem",
        "and",
        "or",
        "xor",
        "shl",
        "lshr",
        "ashr",
    ):
        _cy_ir_binary = getattr(lib, f"lljit_cy_ir_builder_{_cy_ir_binary_name}")
        _cy_ir_binary.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        _cy_ir_binary.restype = ctypes.c_void_p
    lib.lljit_cy_ir_builder_not.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_builder_not.restype = ctypes.c_void_p
    for _cy_ir_cmp_name in (
        "icmp_signed",
        "icmp_unsigned",
        "fcmp_ordered",
    ):
        _cy_ir_cmp = getattr(lib, f"lljit_cy_ir_builder_{_cy_ir_cmp_name}")
        _cy_ir_cmp.argtypes = [
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        _cy_ir_cmp.restype = ctypes.c_void_p
    for _cy_ir_cast_name in (
        "inttoptr",
        "ptrtoint",
        "zext",
        "sext",
        "trunc",
        "sitofp",
        "uitofp",
        "fptrunc",
        "fpext",
    ):
        _cy_ir_cast = getattr(lib, f"lljit_cy_ir_builder_{_cy_ir_cast_name}")
        _cy_ir_cast.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_char_p,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        _cy_ir_cast.restype = ctypes.c_void_p
    lib.lljit_cy_ir_builder_select.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_builder_select.restype = ctypes.c_void_p
    lib.lljit_cy_ir_builder_phi.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_builder_phi.restype = ctypes.c_void_p
    lib.lljit_cy_ir_phi_add_incoming.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_phi_add_incoming.restype = ctypes.c_int
    lib.lljit_cy_ir_builder_call.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_uint64,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_builder_call.restype = ctypes.c_void_p
    lib.lljit_cy_ir_builder_invoke.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_uint64,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_builder_invoke.restype = ctypes.c_void_p
    lib.lljit_cy_ir_builder_landingpad.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_builder_landingpad.restype = ctypes.c_void_p
    lib.lljit_cy_ir_landingpad_add_catch_clause.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_landingpad_add_catch_clause.restype = ctypes.c_int
    lib.lljit_cy_ir_builder_resume.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_cy_ir_builder_resume.restype = ctypes.c_void_p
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
    lib.lljit_engine_create.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
    lib.lljit_engine_create.restype = ctypes.c_void_p
    lib.lljit_engine_create_with_options.argtypes = [
        ctypes.POINTER(EngineOptions),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_engine_create_with_options.restype = ctypes.c_void_p
    lib.lljit_engine_create_with_jtmb.argtypes = [
        ctypes.POINTER(EngineOptions),
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_engine_create_with_jtmb.restype = ctypes.c_void_p
    lib.lljit_engine_create_with_object_cache.argtypes = [
        ctypes.POINTER(EngineOptions),
        ctypes.c_void_p,
        ObjectCacheGetCallback,
        ObjectCacheNotifyCallback,
        NotifyCreatedCallback,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_engine_create_with_object_cache.restype = ctypes.c_void_p
    lib.lljit_lazy_engine_create.argtypes = [
        ctypes.POINTER(EngineOptions),
        ctypes.c_void_p,
        NotifyCreatedCallback,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_lazy_engine_create.restype = ctypes.c_void_p
    lib.lljit_lazy_engine_create_with_object_cache.argtypes = [
        ctypes.POINTER(EngineOptions),
        ctypes.c_void_p,
        ObjectCacheGetCallback,
        ObjectCacheNotifyCallback,
        NotifyCreatedCallback,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_lazy_engine_create_with_object_cache.restype = ctypes.c_void_p
    lib.lljit_engine_destroy.argtypes = [ctypes.c_void_p]
    lib.lljit_engine_destroy.restype = None
    lib.lljit_engine_target_triple.argtypes = [ctypes.c_void_p]
    lib.lljit_engine_target_triple.restype = ctypes.c_char_p
    lib.lljit_engine_data_layout.argtypes = [ctypes.c_void_p]
    lib.lljit_engine_data_layout.restype = ctypes.c_char_p
    lib.lljit_engine_main_jitdylib_name.argtypes = [ctypes.c_void_p]
    lib.lljit_engine_main_jitdylib_name.restype = ctypes.c_char_p
    lib.lljit_engine_eh_capabilities.argtypes = [ctypes.c_void_p]
    lib.lljit_engine_eh_capabilities.restype = NativeEHCapabilities
    lib.lljit_engine_has_platform_support.argtypes = [ctypes.c_void_p]
    lib.lljit_engine_has_platform_support.restype = ctypes.c_int
    lib.lljit_engine_initialize_jitdylib.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_engine_initialize_jitdylib.restype = ctypes.c_int
    lib.lljit_engine_deinitialize_jitdylib.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_engine_deinitialize_jitdylib.restype = ctypes.c_int
    lib.lljit_engine_set_object_transform.argtypes = [
        ctypes.c_void_p,
        ObjectTransformCallback,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_engine_set_object_transform.restype = ctypes.c_int
    lib.lljit_engine_set_ir_transform.argtypes = [
        ctypes.c_void_p,
        IRTransformCallback,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_engine_set_ir_transform.restype = ctypes.c_int
    lib.lljit_engine_execution_session.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    lib.lljit_engine_execution_session.restype = ctypes.c_void_p
    lib.lljit_engine_create_mangle_and_interner.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    lib.lljit_engine_create_mangle_and_interner.restype = ctypes.c_void_p
    lib.lljit_engine_ir_compile_layer.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    lib.lljit_engine_ir_compile_layer.restype = ctypes.c_void_p
    lib.lljit_engine_ir_transform_layer.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    lib.lljit_engine_ir_transform_layer.restype = ctypes.c_void_p
    lib.lljit_engine_object_transform_layer.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    lib.lljit_engine_object_transform_layer.restype = ctypes.c_void_p
    lib.lljit_engine_object_linking_layer.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    lib.lljit_engine_object_linking_layer.restype = ctypes.c_void_p
    lib.lljit_ir_layer_destroy.argtypes = [ctypes.c_void_p]
    lib.lljit_ir_layer_destroy.restype = None
    lib.lljit_ir_layer_kind.argtypes = [ctypes.c_void_p]
    lib.lljit_ir_layer_kind.restype = ctypes.c_char_p
    lib.lljit_ir_layer_is_closed.argtypes = [ctypes.c_void_p]
    lib.lljit_ir_layer_is_closed.restype = ctypes.c_int
    lib.lljit_ir_layer_get_clone_to_new_context_on_emit.argtypes = [ctypes.c_void_p]
    lib.lljit_ir_layer_get_clone_to_new_context_on_emit.restype = ctypes.c_int
    lib.lljit_ir_layer_set_clone_to_new_context_on_emit.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_ir_layer_set_clone_to_new_context_on_emit.restype = ctypes.c_int
    lib.lljit_ir_compile_layer_set_notify_compiled.argtypes = [
        ctypes.c_void_p,
        IRLayerNotifyCompiledCallback,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_ir_compile_layer_set_notify_compiled.restype = ctypes.c_int
    lib.lljit_ir_compile_layer_compiler.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    lib.lljit_ir_compile_layer_compiler.restype = ctypes.c_void_p
    lib.lljit_ir_compiler_destroy.argtypes = [ctypes.c_void_p]
    lib.lljit_ir_compiler_destroy.restype = None
    lib.lljit_ir_compiler_is_closed.argtypes = [ctypes.c_void_p]
    lib.lljit_ir_compiler_is_closed.restype = ctypes.c_int
    lib.lljit_ir_compiler_kind.argtypes = [ctypes.c_void_p]
    lib.lljit_ir_compiler_kind.restype = ctypes.c_char_p
    lib.lljit_ir_compiler_mangling_options.argtypes = [ctypes.c_void_p]
    lib.lljit_ir_compiler_mangling_options.restype = NativeIRManglingOptions
    lib.lljit_object_layer_destroy.argtypes = [ctypes.c_void_p]
    lib.lljit_object_layer_destroy.restype = None
    lib.lljit_object_layer_kind.argtypes = [ctypes.c_void_p]
    lib.lljit_object_layer_kind.restype = ctypes.c_char_p
    lib.lljit_object_layer_is_closed.argtypes = [ctypes.c_void_p]
    lib.lljit_object_layer_is_closed.restype = ctypes.c_int
    lib.lljit_object_layer_is_jitlink.argtypes = [ctypes.c_void_p]
    lib.lljit_object_layer_is_jitlink.restype = ctypes.c_int
    lib.lljit_object_layer_plugin_capabilities.argtypes = [ctypes.c_void_p]
    lib.lljit_object_layer_plugin_capabilities.restype = StringResult
    lib.lljit_object_linking_layer_set_override_object_flags_with_responsibility_flags.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_object_linking_layer_set_override_object_flags_with_responsibility_flags.restype = ctypes.c_int
    lib.lljit_object_linking_layer_set_auto_claim_responsibility_for_object_symbols.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_object_linking_layer_set_auto_claim_responsibility_for_object_symbols.restype = ctypes.c_int
    lib.lljit_object_linking_layer_add_eh_frame_registration_plugin.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_object_linking_layer_add_eh_frame_registration_plugin.restype = ctypes.c_void_p
    lib.lljit_object_linking_layer_add_unwind_info_registration_plugin.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_object_linking_layer_add_unwind_info_registration_plugin.restype = ctypes.c_void_p
    lib.lljit_object_linking_layer_plugin_destroy.argtypes = [ctypes.c_void_p]
    lib.lljit_object_linking_layer_plugin_destroy.restype = None
    lib.lljit_object_linking_layer_plugin_is_closed.argtypes = [ctypes.c_void_p]
    lib.lljit_object_linking_layer_plugin_is_closed.restype = ctypes.c_int
    lib.lljit_object_linking_layer_plugin_kind.argtypes = [ctypes.c_void_p]
    lib.lljit_object_linking_layer_plugin_kind.restype = ctypes.c_char_p
    lib.lljit_object_linking_layer_plugin_remove.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_object_linking_layer_plugin_remove.restype = ctypes.c_int
    lib.lljit_engine_create_jitdylib.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_engine_create_jitdylib.restype = ctypes.c_int
    lib.lljit_engine_clear_jitdylib.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_engine_clear_jitdylib.restype = ctypes.c_int
    lib.lljit_engine_main_jitdylib.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    lib.lljit_engine_main_jitdylib.restype = ctypes.c_void_p
    lib.lljit_engine_process_symbols_jitdylib.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    lib.lljit_engine_process_symbols_jitdylib.restype = ctypes.c_void_p
    lib.lljit_engine_platform_jitdylib.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    lib.lljit_engine_platform_jitdylib.restype = ctypes.c_void_p
    lib.lljit_engine_load_platform_dynamic_library.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_engine_load_platform_dynamic_library.restype = ctypes.c_void_p
    lib.lljit_engine_create_jitdylib_handle.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_engine_create_jitdylib_handle.restype = ctypes.c_void_p
    lib.lljit_engine_get_jitdylib_handle.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_engine_get_jitdylib_handle.restype = ctypes.c_void_p
    lib.lljit_jitdylib_destroy.argtypes = [ctypes.c_void_p]
    lib.lljit_jitdylib_destroy.restype = None
    lib.lljit_jitdylib_name.argtypes = [ctypes.c_void_p]
    lib.lljit_jitdylib_name.restype = ctypes.c_char_p
    lib.lljit_jitdylib_clear.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    lib.lljit_jitdylib_clear.restype = ctypes.c_int
    lib.lljit_jitdylib_set_link_order.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_uint64,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_jitdylib_set_link_order.restype = ctypes.c_int
    lib.lljit_jitdylib_add_to_link_order.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_jitdylib_add_to_link_order.restype = ctypes.c_int
    lib.lljit_jitdylib_replace_in_link_order.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_jitdylib_replace_in_link_order.restype = ctypes.c_int
    lib.lljit_jitdylib_remove_from_link_order.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_jitdylib_remove_from_link_order.restype = ctypes.c_int
    lib.lljit_jitdylib_link_order_names.argtypes = [ctypes.c_void_p]
    lib.lljit_jitdylib_link_order_names.restype = ctypes.c_char_p
    lib.lljit_jitdylib_dfs_link_order_names.argtypes = [ctypes.c_void_p]
    lib.lljit_jitdylib_dfs_link_order_names.restype = StringResult
    lib.lljit_jitdylib_reverse_dfs_link_order_names.argtypes = [ctypes.c_void_p]
    lib.lljit_jitdylib_reverse_dfs_link_order_names.restype = StringResult
    lib.lljit_jitdylib_dump.argtypes = [ctypes.c_void_p]
    lib.lljit_jitdylib_dump.restype = StringResult
    lib.lljit_jitdylib_remove_symbols.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_char_p),
        ctypes.c_uint64,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_jitdylib_remove_symbols.restype = ctypes.c_int
    lib.lljit_jitdylib_add_process_symbols_generator.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        DynamicLibrarySymbolPredicateCallback,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_jitdylib_add_process_symbols_generator.restype = ctypes.c_void_p
    lib.lljit_jitdylib_add_dynamic_library_generator.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        DynamicLibrarySymbolPredicateCallback,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_jitdylib_add_dynamic_library_generator.restype = ctypes.c_void_p
    lib.lljit_jitdylib_add_callback_generator.argtypes = [
        ctypes.c_void_p,
        DefinitionGeneratorCallback,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_jitdylib_add_callback_generator.restype = ctypes.c_void_p
    lib.lljit_jitdylib_add_reexports_generator.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_int,
        DynamicLibrarySymbolPredicateCallback,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_jitdylib_add_reexports_generator.restype = ctypes.c_void_p
    lib.lljit_jitdylib_add_static_library_generator_file.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_jitdylib_add_static_library_generator_file.restype = ctypes.c_void_p
    lib.lljit_jitdylib_add_static_library_generator.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_void_p,
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_jitdylib_add_static_library_generator.restype = ctypes.c_void_p
    lib.lljit_definition_generator_remove.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    lib.lljit_definition_generator_remove.restype = ctypes.c_int
    lib.lljit_definition_generator_is_closed.argtypes = [ctypes.c_void_p]
    lib.lljit_definition_generator_is_closed.restype = ctypes.c_int
    lib.lljit_definition_generator_destroy.argtypes = [ctypes.c_void_p]
    lib.lljit_definition_generator_destroy.restype = None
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
    return lib


_NATIVE = _load_native()


def native_library_path() -> str:
    """Return the absolute path to the loaded native library."""

    return str(_find_native_library())


def cy_support_runtime_archive_path() -> str | None:
    """Return the packaged Cy support-runtime archive path, if available."""

    archive = _find_optional_support_archive()
    return None if archive is None else str(archive)


def native() -> ctypes.CDLL:
    """Return the loaded ctypes handle for internal package modules."""

    return _NATIVE


def take_error(error: int | ctypes.c_void_p | None) -> tuple[str, int]:
    """Read and destroy a native error object, preserving its typed kind."""

    if not error:
        return "", 0
    ptr = error.value if isinstance(error, ctypes.c_void_p) else int(error)
    try:
        message = _NATIVE.lljit_error_message(ctypes.c_void_p(ptr))
        kind = int(_NATIVE.lljit_error_kind(ctypes.c_void_p(ptr)))
        return ("" if message is None else message.decode("utf-8"), kind)
    finally:
        _NATIVE.lljit_error_destroy(ctypes.c_void_p(ptr))


def take_error_message(error: int | ctypes.c_void_p | None) -> str:
    """Read and destroy a native error object."""

    message, _kind = take_error(error)
    return message


def take_string_result(result: StringResult) -> str:
    """Read and destroy a native owned UTF-8 string result."""

    if not result.ok:
        raise RuntimeError(take_error_message(result.error))
    if not result.value:
        return ""
    try:
        return ctypes.string_at(result.value).decode("utf-8")
    finally:
        _NATIVE.lljit_string_destroy(result.value)


def take_bytes_result(result: BytesResult) -> bytes:
    """Read and destroy a native owned byte buffer result."""

    if not result.ok:
        raise RuntimeError(take_error_message(result.error))
    if not result.value:
        return b""
    try:
        return ctypes.string_at(result.value, int(result.size))
    finally:
        _NATIVE.lljit_string_destroy(result.value)
