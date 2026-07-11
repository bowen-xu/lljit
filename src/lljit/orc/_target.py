"""Target options and thread-safe IR handles."""

from __future__ import annotations

from lljit.orc._common import (
    InvalidStateError,
    NativeIRManglingOptions,
    NativeMCTargetOptions,
    NativeTargetOptions,
    _BASIC_BLOCK_SECTION,
    _DEBUGGER_KIND,
    _DEBUG_COMPRESSION,
    _DWARF_DIRECTORY,
    _EABI,
    _EMIT_DWARF_UNWIND,
    _EXCEPTION_HANDLING,
    _FLOAT_ABI,
    _FP_OP_FUSION,
    _GLOBAL_ISEL_ABORT,
    _SWIFT_ASYNC_FRAME_POINTER,
    _THREAD_MODEL,
    _VECTOR_LIBRARY,
    _as_bytes,
    _as_optional_bytes,
    _decode_native_string,
    _decode_native_string_array,
    _enum_name,
    _enum_value,
    _native_string_array,
    _raise_native,
    ctypes,
    dataclass,
    native,
)

@dataclass(frozen=True)
class IRManglingOptions:
    """Typed snapshot of ``llvm::orc::IRSymbolMapper::ManglingOptions``."""

    emulated_tls: bool = False

    def to_dict(self) -> dict[str, object]:
        return {"emulated_tls": self.emulated_tls}

    @classmethod
    def _from_native(cls, value: NativeIRManglingOptions) -> "IRManglingOptions":
        return cls(emulated_tls=bool(value.emulated_tls))

@dataclass(frozen=True)
class MCTargetOptions:
    """Typed snapshot of scalar ``llvm::MCTargetOptions`` fields."""

    mc_relax_all: bool = False
    mc_no_exec_stack: bool = False
    mc_fatal_warnings: bool = False
    mc_no_warn: bool = False
    mc_no_deprecated_warn: bool = False
    mc_no_type_check: bool = False
    mc_save_temp_labels: bool = False
    mc_incremental_linker_compatible: bool = False
    fdpic: bool = False
    show_mc_encoding: bool = False
    show_mc_inst: bool = False
    asm_verbose: bool = False
    preserve_asm_comments: bool = False
    dwarf64: bool = False
    crel: bool = False
    implicit_map_syms: bool = False
    x86_relax_relocations: bool = True
    x86_sse2avx: bool = False
    output_asm_variant: int | None = None
    emit_dwarf_unwind: str = "default"
    dwarf_version: int = 0
    mc_use_dwarf_directory: str = "default"
    compress_debug_sections: str = "none"
    abi_name: str = ""
    assembly_language: str = ""
    split_dwarf_file: str = ""
    as_secure_log_file: str = ""
    argv0: str = ""
    commandline_args: str = ""
    ias_search_paths: tuple[str, ...] = ()
    inst_printer_options: tuple[str, ...] = ()
    emit_compact_unwind_non_canonical: bool = False
    emit_sframe_unwind: bool = False
    ppc_use_full_register_names: bool = False

    @classmethod
    def _from_native(cls, value: NativeMCTargetOptions) -> "MCTargetOptions":
        return cls(
            mc_relax_all=bool(value.mc_relax_all),
            mc_no_exec_stack=bool(value.mc_no_exec_stack),
            mc_fatal_warnings=bool(value.mc_fatal_warnings),
            mc_no_warn=bool(value.mc_no_warn),
            mc_no_deprecated_warn=bool(value.mc_no_deprecated_warn),
            mc_no_type_check=bool(value.mc_no_type_check),
            mc_save_temp_labels=bool(value.mc_save_temp_labels),
            mc_incremental_linker_compatible=bool(value.mc_incremental_linker_compatible),
            fdpic=bool(value.fdpic),
            show_mc_encoding=bool(value.show_mc_encoding),
            show_mc_inst=bool(value.show_mc_inst),
            asm_verbose=bool(value.asm_verbose),
            preserve_asm_comments=bool(value.preserve_asm_comments),
            dwarf64=bool(value.dwarf64),
            crel=bool(value.crel),
            implicit_map_syms=bool(value.implicit_map_syms),
            x86_relax_relocations=bool(value.x86_relax_relocations),
            x86_sse2avx=bool(value.x86_sse2avx),
            output_asm_variant=int(value.output_asm_variant) if value.output_asm_variant_present else None,
            emit_dwarf_unwind=_enum_name(
                _EMIT_DWARF_UNWIND,
                int(value.emit_dwarf_unwind),
                name="EmitDwarfUnwind",
            ),
            dwarf_version=int(value.dwarf_version),
            mc_use_dwarf_directory=_enum_name(
                _DWARF_DIRECTORY,
                int(value.mc_use_dwarf_directory),
                name="DwarfDirectory",
            ),
            compress_debug_sections=_enum_name(
                _DEBUG_COMPRESSION,
                int(value.compress_debug_sections),
                name="DebugCompressionType",
            ),
            abi_name=_decode_native_string(value.abi_name),
            assembly_language=_decode_native_string(value.assembly_language),
            split_dwarf_file=_decode_native_string(value.split_dwarf_file),
            as_secure_log_file=_decode_native_string(value.as_secure_log_file),
            argv0=_decode_native_string(value.argv0),
            commandline_args=_decode_native_string(value.commandline_args),
            ias_search_paths=_decode_native_string_array(value.ias_search_paths, int(value.ias_search_paths_count)),
            inst_printer_options=_decode_native_string_array(
                value.inst_printer_options,
                int(value.inst_printer_options_count),
            ),
            emit_compact_unwind_non_canonical=bool(value.emit_compact_unwind_non_canonical),
            emit_sframe_unwind=bool(value.emit_sframe_unwind),
            ppc_use_full_register_names=bool(value.ppc_use_full_register_names),
        )

    def _to_native(self) -> NativeMCTargetOptions:
        if self.output_asm_variant is not None and self.output_asm_variant < 0:
            raise ValueError("output_asm_variant must be non-negative or None")
        if self.dwarf_version < 0:
            raise ValueError("dwarf_version must be non-negative")

        ias_search_paths, ias_search_path_bytes = _native_string_array(
            self.ias_search_paths,
            name="ias_search_path",
        )
        inst_printer_options, inst_printer_option_bytes = _native_string_array(
            self.inst_printer_options,
            name="inst_printer_option",
        )
        value = NativeMCTargetOptions(
            int(bool(self.mc_relax_all)),
            int(bool(self.mc_no_exec_stack)),
            int(bool(self.mc_fatal_warnings)),
            int(bool(self.mc_no_warn)),
            int(bool(self.mc_no_deprecated_warn)),
            int(bool(self.mc_no_type_check)),
            int(bool(self.mc_save_temp_labels)),
            int(bool(self.mc_incremental_linker_compatible)),
            int(bool(self.fdpic)),
            int(bool(self.show_mc_encoding)),
            int(bool(self.show_mc_inst)),
            int(bool(self.asm_verbose)),
            int(bool(self.preserve_asm_comments)),
            int(bool(self.dwarf64)),
            int(bool(self.crel)),
            int(bool(self.implicit_map_syms)),
            int(bool(self.x86_relax_relocations)),
            int(bool(self.x86_sse2avx)),
            int(self.output_asm_variant is not None),
            0 if self.output_asm_variant is None else int(self.output_asm_variant),
            _enum_value(_EMIT_DWARF_UNWIND, self.emit_dwarf_unwind, name="emit_dwarf_unwind"),
            int(self.dwarf_version),
            _enum_value(_DWARF_DIRECTORY, self.mc_use_dwarf_directory, name="mc_use_dwarf_directory"),
            _enum_value(_DEBUG_COMPRESSION, self.compress_debug_sections, name="compress_debug_sections"),
            _as_bytes(self.abi_name, name="abi_name"),
            _as_bytes(self.assembly_language, name="assembly_language"),
            _as_bytes(self.split_dwarf_file, name="split_dwarf_file"),
            _as_bytes(self.as_secure_log_file, name="as_secure_log_file"),
            _as_bytes(self.argv0, name="argv0"),
            _as_bytes(self.commandline_args, name="commandline_args"),
            ias_search_paths,
            len(self.ias_search_paths),
            inst_printer_options,
            len(self.inst_printer_options),
            int(bool(self.emit_compact_unwind_non_canonical)),
            int(bool(self.emit_sframe_unwind)),
            int(bool(self.ppc_use_full_register_names)),
        )
        value._owned_bytes = (
            value.abi_name,
            value.assembly_language,
            value.split_dwarf_file,
            value.as_secure_log_file,
            value.argv0,
            value.commandline_args,
            ias_search_path_bytes,
            inst_printer_option_bytes,
            ias_search_paths,
            inst_printer_options,
        )
        return value

@dataclass(frozen=True)
class TargetOptions:
    """Typed snapshot of scalar ``llvm::TargetOptions`` fields."""

    binutils_version_major: int = 0
    binutils_version_minor: int = 0
    no_infs_fp_math: bool = False
    no_nans_fp_math: bool = False
    no_trapping_fp_math: bool = True
    no_signed_zeros_fp_math: bool = False
    enable_aix_extended_altivec_abi: bool = False
    honor_sign_dependent_rounding_fp_math_option: bool = False
    no_zeros_in_bss: bool = False
    guaranteed_tail_call_opt: bool = False
    stack_symbol_ordering: bool = True
    enable_fast_isel: bool = False
    enable_global_isel: bool = False
    global_isel_abort: str = "enable"
    swift_async_frame_pointer: str = "always"
    use_init_array: bool = False
    disable_integrated_as: bool = False
    function_sections: bool = False
    data_sections: bool = False
    ignore_xcoff_visibility: bool = False
    xcoff_traceback_table: bool = True
    unique_section_names: bool = True
    unique_basic_block_section_names: bool = False
    separate_named_sections: bool = False
    trap_unreachable: bool = False
    no_trap_after_noreturn: bool = False
    tls_size: int = 0
    emulated_tls: bool = False
    enable_tlsdesc: bool = False
    enable_ipra: bool = False
    emit_stack_size_section: bool = False
    enable_machine_outliner: bool = False
    enable_machine_function_splitter: bool = False
    enable_static_data_partitioning: bool = False
    supports_default_outlining: bool = False
    emit_addrsig: bool = False
    bb_addr_map: bool = False
    bb_sections: str = "none"
    bb_sections_func_list: str = ""
    emit_call_graph_section: bool = False
    emit_call_site_info: bool = False
    supports_debug_entry_values: bool = False
    enable_debug_entry_values: bool = False
    value_tracking_variable_locations: bool = False
    force_dwarf_frame_section: bool = False
    xray_function_index: bool = True
    debug_strict_dwarf: bool = False
    hotpatch: bool = False
    ppc_gen_scalar_mass_entries: bool = False
    jmc_instrument: bool = False
    enable_cfi_fixup: bool = False
    mis_expect: bool = False
    xcoff_read_only_pointers: bool = False
    verify_arg_abi_compliance: bool = True
    stack_usage_output: str = ""
    loop_alignment: int = 0
    float_abi_type: str = "default"
    allow_fp_op_fusion: str = "standard"
    thread_model: str = "posix"
    eabi_version: str = "default"
    debugger_tuning: str = "default"
    vec_lib: str = "none"
    exception_model: str = "none"
    mc_options: MCTargetOptions = MCTargetOptions()
    object_filename_for_debug: str = ""

    @classmethod
    def _from_native(cls, value: NativeTargetOptions) -> "TargetOptions":
        return cls(
            binutils_version_major=int(value.binutils_version_major),
            binutils_version_minor=int(value.binutils_version_minor),
            no_infs_fp_math=bool(value.no_infs_fp_math),
            no_nans_fp_math=bool(value.no_nans_fp_math),
            no_trapping_fp_math=bool(value.no_trapping_fp_math),
            no_signed_zeros_fp_math=bool(value.no_signed_zeros_fp_math),
            enable_aix_extended_altivec_abi=bool(value.enable_aix_extended_altivec_abi),
            honor_sign_dependent_rounding_fp_math_option=bool(
                value.honor_sign_dependent_rounding_fp_math_option
            ),
            no_zeros_in_bss=bool(value.no_zeros_in_bss),
            guaranteed_tail_call_opt=bool(value.guaranteed_tail_call_opt),
            stack_symbol_ordering=bool(value.stack_symbol_ordering),
            enable_fast_isel=bool(value.enable_fast_isel),
            enable_global_isel=bool(value.enable_global_isel),
            global_isel_abort=_enum_name(_GLOBAL_ISEL_ABORT, int(value.global_isel_abort), name="GlobalISelAbort"),
            swift_async_frame_pointer=_enum_name(
                _SWIFT_ASYNC_FRAME_POINTER,
                int(value.swift_async_frame_pointer),
                name="SwiftAsyncFramePointer",
            ),
            use_init_array=bool(value.use_init_array),
            disable_integrated_as=bool(value.disable_integrated_as),
            function_sections=bool(value.function_sections),
            data_sections=bool(value.data_sections),
            ignore_xcoff_visibility=bool(value.ignore_xcoff_visibility),
            xcoff_traceback_table=bool(value.xcoff_traceback_table),
            unique_section_names=bool(value.unique_section_names),
            unique_basic_block_section_names=bool(value.unique_basic_block_section_names),
            separate_named_sections=bool(value.separate_named_sections),
            trap_unreachable=bool(value.trap_unreachable),
            no_trap_after_noreturn=bool(value.no_trap_after_noreturn),
            tls_size=int(value.tls_size),
            emulated_tls=bool(value.emulated_tls),
            enable_tlsdesc=bool(value.enable_tlsdesc),
            enable_ipra=bool(value.enable_ipra),
            emit_stack_size_section=bool(value.emit_stack_size_section),
            enable_machine_outliner=bool(value.enable_machine_outliner),
            enable_machine_function_splitter=bool(value.enable_machine_function_splitter),
            enable_static_data_partitioning=bool(value.enable_static_data_partitioning),
            supports_default_outlining=bool(value.supports_default_outlining),
            emit_addrsig=bool(value.emit_addrsig),
            bb_addr_map=bool(value.bb_addr_map),
            bb_sections=_enum_name(_BASIC_BLOCK_SECTION, int(value.bb_sections), name="BasicBlockSection"),
            bb_sections_func_list=ctypes.string_at(
                value.bb_sections_func_list,
                int(value.bb_sections_func_list_size),
            ).decode("utf-8")
            if value.bb_sections_func_list and value.bb_sections_func_list_size
            else "",
            emit_call_graph_section=bool(value.emit_call_graph_section),
            emit_call_site_info=bool(value.emit_call_site_info),
            supports_debug_entry_values=bool(value.supports_debug_entry_values),
            enable_debug_entry_values=bool(value.enable_debug_entry_values),
            value_tracking_variable_locations=bool(value.value_tracking_variable_locations),
            force_dwarf_frame_section=bool(value.force_dwarf_frame_section),
            xray_function_index=bool(value.xray_function_index),
            debug_strict_dwarf=bool(value.debug_strict_dwarf),
            hotpatch=bool(value.hotpatch),
            ppc_gen_scalar_mass_entries=bool(value.ppc_gen_scalar_mass_entries),
            jmc_instrument=bool(value.jmc_instrument),
            enable_cfi_fixup=bool(value.enable_cfi_fixup),
            mis_expect=bool(value.mis_expect),
            xcoff_read_only_pointers=bool(value.xcoff_read_only_pointers),
            verify_arg_abi_compliance=bool(value.verify_arg_abi_compliance),
            stack_usage_output=_decode_native_string(value.stack_usage_output),
            loop_alignment=int(value.loop_alignment),
            float_abi_type=_enum_name(_FLOAT_ABI, int(value.float_abi_type), name="FloatABI"),
            allow_fp_op_fusion=_enum_name(_FP_OP_FUSION, int(value.allow_fp_op_fusion), name="FPOpFusion"),
            thread_model=_enum_name(_THREAD_MODEL, int(value.thread_model), name="ThreadModel"),
            eabi_version=_enum_name(_EABI, int(value.eabi_version), name="EABI"),
            debugger_tuning=_enum_name(_DEBUGGER_KIND, int(value.debugger_tuning), name="DebuggerKind"),
            vec_lib=_enum_name(_VECTOR_LIBRARY, int(value.vec_lib), name="VectorLibrary"),
            exception_model=_enum_name(_EXCEPTION_HANDLING, int(value.exception_model), name="ExceptionHandling"),
            mc_options=MCTargetOptions._from_native(value.mc_options),
            object_filename_for_debug=_decode_native_string(value.object_filename_for_debug),
        )

    def _to_native(self) -> NativeTargetOptions:
        if self.tls_size < 0 or self.tls_size > 255:
            raise ValueError("tls_size must be between 0 and 255")
        if self.loop_alignment < 0:
            raise ValueError("loop_alignment must be non-negative")

        stack_usage_output = _as_bytes(self.stack_usage_output, name="stack_usage_output")
        bb_sections_func_list = _as_bytes(self.bb_sections_func_list, name="bb_sections_func_list")
        object_filename = _as_bytes(self.object_filename_for_debug, name="object_filename_for_debug")
        mc_options = self.mc_options._to_native()
        value = NativeTargetOptions(
            int(self.binutils_version_major),
            int(self.binutils_version_minor),
            int(bool(self.no_infs_fp_math)),
            int(bool(self.no_nans_fp_math)),
            int(bool(self.no_trapping_fp_math)),
            int(bool(self.no_signed_zeros_fp_math)),
            int(bool(self.enable_aix_extended_altivec_abi)),
            int(bool(self.honor_sign_dependent_rounding_fp_math_option)),
            int(bool(self.no_zeros_in_bss)),
            int(bool(self.guaranteed_tail_call_opt)),
            int(bool(self.stack_symbol_ordering)),
            int(bool(self.enable_fast_isel)),
            int(bool(self.enable_global_isel)),
            _enum_value(_GLOBAL_ISEL_ABORT, self.global_isel_abort, name="global_isel_abort"),
            _enum_value(
                _SWIFT_ASYNC_FRAME_POINTER,
                self.swift_async_frame_pointer,
                name="swift_async_frame_pointer",
            ),
            int(bool(self.use_init_array)),
            int(bool(self.disable_integrated_as)),
            int(bool(self.function_sections)),
            int(bool(self.data_sections)),
            int(bool(self.ignore_xcoff_visibility)),
            int(bool(self.xcoff_traceback_table)),
            int(bool(self.unique_section_names)),
            int(bool(self.unique_basic_block_section_names)),
            int(bool(self.separate_named_sections)),
            int(bool(self.trap_unreachable)),
            int(bool(self.no_trap_after_noreturn)),
            int(self.tls_size),
            int(bool(self.emulated_tls)),
            int(bool(self.enable_tlsdesc)),
            int(bool(self.enable_ipra)),
            int(bool(self.emit_stack_size_section)),
            int(bool(self.enable_machine_outliner)),
            int(bool(self.enable_machine_function_splitter)),
            int(bool(self.enable_static_data_partitioning)),
            int(bool(self.supports_default_outlining)),
            int(bool(self.emit_addrsig)),
            int(bool(self.bb_addr_map)),
            _enum_value(_BASIC_BLOCK_SECTION, self.bb_sections, name="bb_sections"),
            bb_sections_func_list,
            len(bb_sections_func_list),
            int(bool(self.emit_call_graph_section)),
            int(bool(self.emit_call_site_info)),
            int(bool(self.supports_debug_entry_values)),
            int(bool(self.enable_debug_entry_values)),
            int(bool(self.value_tracking_variable_locations)),
            int(bool(self.force_dwarf_frame_section)),
            int(bool(self.xray_function_index)),
            int(bool(self.debug_strict_dwarf)),
            int(bool(self.hotpatch)),
            int(bool(self.ppc_gen_scalar_mass_entries)),
            int(bool(self.jmc_instrument)),
            int(bool(self.enable_cfi_fixup)),
            int(bool(self.mis_expect)),
            int(bool(self.xcoff_read_only_pointers)),
            int(bool(self.verify_arg_abi_compliance)),
            stack_usage_output,
            int(self.loop_alignment),
            _enum_value(_FLOAT_ABI, self.float_abi_type, name="float_abi_type"),
            _enum_value(_FP_OP_FUSION, self.allow_fp_op_fusion, name="allow_fp_op_fusion"),
            _enum_value(_THREAD_MODEL, self.thread_model, name="thread_model"),
            _enum_value(_EABI, self.eabi_version, name="eabi_version"),
            _enum_value(_DEBUGGER_KIND, self.debugger_tuning, name="debugger_tuning"),
            _enum_value(_VECTOR_LIBRARY, self.vec_lib, name="vec_lib"),
            _enum_value(_EXCEPTION_HANDLING, self.exception_model, name="exception_model"),
            mc_options,
            object_filename,
        )
        value._stack_usage_output_bytes = stack_usage_output
        value._bb_sections_func_list_bytes = bb_sections_func_list
        value._mc_options = mc_options
        value._object_filename_for_debug_bytes = object_filename
        return value

class ThreadSafeContext:
    """Native ``llvm::orc::ThreadSafeContext`` handle."""

    def __init__(self) -> None:
        error = ctypes.c_void_p()
        handle = native().lljit_thread_safe_context_create(ctypes.byref(error))
        if not handle:
            _raise_native(error, "failed to create ThreadSafeContext")
        self._handle = ctypes.c_void_p(handle)
        self._closed = False

    @property
    def closed(self) -> bool:
        return self._closed or not self._handle or bool(native().lljit_thread_safe_context_is_closed(self._handle))

    def _require_open(self) -> ctypes.c_void_p:
        if self.closed:
            raise InvalidStateError("ThreadSafeContext is closed")
        return self._handle

    def close(self) -> None:
        if self._closed:
            return
        if self._handle:
            native().lljit_thread_safe_context_destroy(self._handle)
            self._handle = ctypes.c_void_p()
        self._closed = True

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

class ThreadSafeModule:
    """Native ``llvm::orc::ThreadSafeModule`` handle."""

    def __init__(self, handle: int, context: ThreadSafeContext, source_name: str | None = None) -> None:
        self._handle = ctypes.c_void_p(handle)
        self._context = context
        self._closed = False
        self._source_name = source_name

    @property
    def source_name(self) -> str | None:
        if self._source_name is not None:
            return self._source_name
        if not self._handle:
            return None
        value = native().lljit_thread_safe_module_source_name(self._handle)
        text = "" if value is None else value.decode("utf-8")
        return text or None

    @property
    def consumed(self) -> bool:
        return self._closed or not self._handle or bool(native().lljit_thread_safe_module_is_consumed(self._handle))

    def _require_unconsumed(self) -> ctypes.c_void_p:
        if self.consumed:
            raise InvalidStateError("ThreadSafeModule is closed or consumed")
        return self._handle

    def close(self) -> None:
        if self._closed:
            return
        if self._handle:
            native().lljit_thread_safe_module_destroy(self._handle)
            self._handle = ctypes.c_void_p()
        self._closed = True

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

def parse_ir(context: ThreadSafeContext, ir: str | bytes, *, source_name: str | None = None) -> ThreadSafeModule:
    """Parse textual LLVM IR into a native ThreadSafeModule."""

    error = ctypes.c_void_p()
    handle = native().lljit_parse_ir_module(
        context._require_open(),
        _as_optional_bytes(source_name, name="source_name"),
        _as_bytes(ir, name="ir"),
        ctypes.byref(error),
    )
    if not handle:
        _raise_native(error, "failed to parse LLVM IR")
    return ThreadSafeModule(handle, context, source_name)

def parse_bitcode(context: ThreadSafeContext, data: bytes, *, source_name: str | None = None) -> ThreadSafeModule:
    """Parse LLVM bitcode into a native ThreadSafeModule."""

    payload = _as_bytes(data, name="data")
    error = ctypes.c_void_p()
    handle = native().lljit_parse_bitcode_module(
        context._require_open(),
        _as_optional_bytes(source_name, name="source_name"),
        payload,
        len(payload),
        ctypes.byref(error),
    )
    if not handle:
        _raise_native(error, "failed to parse LLVM bitcode")
    return ThreadSafeModule(handle, context, source_name)
