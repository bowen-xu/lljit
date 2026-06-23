"""Low-level ORC-shaped API backed by native opaque handles."""

from __future__ import annotations

import ctypes
import json
from dataclasses import dataclass, field

from .._loader import (
    AbsoluteDiscardCallback,
    AbsoluteMaterializationCallback,
    DynamicLibrarySymbolPredicateCallback,
    EngineOptions,
    IRLayerNotifyCompiledCallback,
    IRTransformCallback,
    NativeIRManglingOptions,
    NativeMCTargetOptions,
    NativeTargetOptions,
    ObjectCacheGetCallback,
    ObjectCacheNotifyCallback,
    ObjectTransformCallback,
    ResourceManagerRemoveCallback,
    ResourceManagerTransferCallback,
    native,
    take_error,
    take_error_message,
)
from ..errors import InvalidStateError, LLVMError, SymbolNotFoundError, exception_type_for_error_kind
from .enums import JITDylibLookupFlags, JITEvaluatedSymbol, JITSymbolFlags, LookupKind, SymbolLookupFlags, SymbolState


def _as_bytes(value: str | bytes, *, name: str) -> bytes:
    if isinstance(value, bytes):
        return value
    if isinstance(value, str):
        return value.encode("utf-8")
    raise TypeError(f"{name} must be str or bytes")


def _as_optional_bytes(value: str | bytes | None, *, name: str) -> bytes | None:
    if value is None:
        return None
    return _as_bytes(value, name=name)


def _raise_native(error, fallback: str, exc_type=LLVMError) -> None:
    message, kind = take_error(error)
    raise exception_type_for_error_kind(kind, exc_type)(message or fallback)


def _take_error(error) -> str:
    return take_error_message(error)


def _take_string_result(result, fallback: str) -> str:
    if not result.ok:
        message, kind = take_error(result.error)
        raise exception_type_for_error_kind(kind)(message or fallback)
    if not result.value:
        return ""
    try:
        return ctypes.string_at(result.value).decode("utf-8")
    finally:
        native().lljit_string_destroy(result.value)


def _symbol_from_native_result(result, symbol: str) -> JITEvaluatedSymbol:
    if not result.ok:
        message, kind = take_error(result.error)
        raise exception_type_for_error_kind(kind, SymbolNotFoundError)(message or f"symbol not found: {symbol}")
    return JITEvaluatedSymbol(
        address=int(result.address),
        flags=JITSymbolFlags.from_raw(int(result.flags), int(result.target_flags)),
    )


class DataLayout(str):
    """String wrapper for an LLVM data layout."""


_GLOBAL_ISEL_ABORT = {"disable": 0, "enable": 1, "disable-with-diag": 2}
_SWIFT_ASYNC_FRAME_POINTER = {"deployment-based": 0, "always": 1, "never": 2}
_BASIC_BLOCK_SECTION = {"all": 0, "list": 1, "preset": 2, "none": 3}
_FLOAT_ABI = {"default": 0, "soft": 1, "hard": 2}
_FP_OP_FUSION = {"fast": 0, "standard": 1, "strict": 2}
_THREAD_MODEL = {"posix": 0, "single": 1}
_EABI = {"unknown": 0, "default": 1, "eabi4": 2, "eabi5": 3, "gnu": 4}
_DEBUGGER_KIND = {"default": 0, "gdb": 1, "lldb": 2, "sce": 3, "dbx": 4}
_VECTOR_LIBRARY = {
    "none": 0,
    "accelerate": 1,
    "darwin-libsystem-m": 2,
    "libmvec": 3,
    "massv": 4,
    "svml": 5,
    "sleefgnuabi": 6,
    "armpl": 7,
    "amdlibm": 8,
}

_LOOKUP_KIND = {
    LookupKind.STATIC: 0,
    LookupKind.DLSYM: 1,
}
_SYMBOL_LOOKUP_FLAGS = {
    SymbolLookupFlags.REQUIRED: 0,
    SymbolLookupFlags.WEAKLY_REFERENCED: 1,
}
_JITDYLIB_LOOKUP_FLAGS = {
    JITDylibLookupFlags.MATCH_EXPORTED_SYMBOLS_ONLY: 0,
    JITDylibLookupFlags.MATCH_ALL_SYMBOLS: 1,
}
_SYMBOL_STATE = {
    SymbolState.NEVER_SEARCHED: 1,
    SymbolState.MATERIALIZING: 2,
    SymbolState.RESOLVED: 3,
    SymbolState.EMITTED: 4,
    SymbolState.READY: 5,
}
_EXCEPTION_HANDLING = {
    "none": 0,
    "dwarf-cfi": 1,
    "sjlj": 2,
    "arm": 3,
    "wineh": 4,
    "wasm": 5,
    "aix": 6,
    "zos": 7,
}
_EMIT_DWARF_UNWIND = {"always": 0, "no-compact-unwind": 1, "default": 2}
_DWARF_DIRECTORY = {"disable": 0, "enable": 1, "default": 2}
_DEBUG_COMPRESSION = {"none": 0, "zlib": 1, "zstd": 2}


def _reverse_enum(mapping: dict[str, int]) -> dict[int, str]:
    return {value: key for key, value in mapping.items()}


def _enum_value(mapping: dict[str, int], value: str, *, name: str) -> int:
    try:
        return mapping[value]
    except KeyError as exc:
        choices = ", ".join(sorted(mapping))
        raise ValueError(f"{name} must be one of: {choices}") from exc


def _enum_name(mapping: dict[str, int], value: int, *, name: str) -> str:
    reverse = _reverse_enum(mapping)
    try:
        return reverse[value]
    except KeyError as exc:
        raise ValueError(f"native {name} value is not recognized: {value}") from exc


def _decode_native_string(value) -> str:
    return "" if value is None else value.decode("utf-8")


def _decode_native_string_array(values, count: int) -> tuple[str, ...]:
    if not values or count == 0:
        return ()
    return tuple(_decode_native_string(values[index]) for index in range(count))


def _native_string_array(values: tuple[str, ...], *, name: str):
    byte_values = [_as_bytes(value, name=name) for value in values]
    array = (ctypes.c_char_p * len(byte_values))(*byte_values)
    return array, byte_values


def _native_alias_arrays(aliases: dict[str, str]):
    if not aliases:
        raise ValueError("alias map is empty")
    alias_names = tuple(aliases)
    aliasee_names = tuple(aliases.values())
    alias_array, alias_bytes = _native_string_array(alias_names, name="alias")
    aliasee_array, aliasee_bytes = _native_string_array(aliasee_names, name="aliasee")
    return alias_array, aliasee_array, alias_bytes, aliasee_bytes


def _native_alias_arrays_with_flags(aliases, default_flags: JITSymbolFlags):
    if not aliases:
        raise ValueError("alias map is empty")
    alias_names = tuple(aliases)
    aliasee_names: list[str] = []
    raw_flags: list[int] = []
    raw_target_flags: list[int] = []
    for value in aliases.values():
        if isinstance(value, tuple):
            if len(value) != 2:
                raise TypeError("alias tuple values must be (aliasee, JITSymbolFlags)")
            aliasee, flags = value
            if not isinstance(flags, JITSymbolFlags):
                raise TypeError("alias flags must be JITSymbolFlags")
        else:
            aliasee = value
            flags = default_flags
        aliasee_names.append(aliasee)
        raw_flags.append(_raw_symbol_flags(flags))
        raw_target_flags.append(int(flags.target_flags))
    alias_array, alias_bytes = _native_string_array(alias_names, name="alias")
    aliasee_array, aliasee_bytes = _native_string_array(tuple(aliasee_names), name="aliasee")
    raw_flag_array = (ctypes.c_uint32 * len(raw_flags))(*raw_flags)
    raw_target_flag_array = (ctypes.c_uint32 * len(raw_target_flags))(*raw_target_flags)
    return alias_array, aliasee_array, raw_flag_array, raw_target_flag_array, alias_bytes, aliasee_bytes


def _materialization_result_strings(result, count_fn, item_fn) -> tuple[str, ...]:
    count = int(count_fn(result))
    return tuple(_decode_native_string(item_fn(result, index)) for index in range(count))


def _materialization_result_flags(result, count_fn, name_fn, flags_fn, target_flags_fn) -> dict[str, JITSymbolFlags]:
    count = int(count_fn(result))
    return {
        _decode_native_string(name_fn(result, index)): JITSymbolFlags.from_raw(
            int(flags_fn(result, index)),
            int(target_flags_fn(result, index)),
        )
        for index in range(count)
    }


def _raw_symbol_flags(flags: JITSymbolFlags) -> int:
    raw = int(flags.raw)
    if raw:
        return raw
    result = 0
    if flags.has_error:
        result |= 0x01
    if flags.weak:
        result |= 0x02
    if flags.common:
        result |= 0x04
    if flags.absolute:
        result |= 0x08
    if flags.exported:
        result |= 0x10
    if flags.callable:
        result |= 0x20
    if flags.materialization_side_effects_only:
        result |= 0x40
    return result


def _set_materialization_absolute_symbol(result, symbol_name: str, symbol) -> None:
    if isinstance(symbol, JITEvaluatedSymbol):
        native().lljit_materialization_result_set_absolute_symbol_with_flags(
            result,
            _as_bytes(symbol_name, name="symbol"),
            int(symbol.address),
            _raw_symbol_flags(symbol.flags),
            int(symbol.flags.target_flags),
        )
    else:
        native().lljit_materialization_result_set_absolute_symbol(
            result,
            _as_bytes(symbol_name, name="symbol"),
            int(symbol),
        )


def _delegate_materialization_absolute_symbol(result, symbol_name: str, symbol) -> None:
    if isinstance(symbol, JITEvaluatedSymbol):
        native().lljit_materialization_result_delegate_absolute_symbol_with_flags(
            result,
            _as_bytes(symbol_name, name="symbol"),
            int(symbol.address),
            _raw_symbol_flags(symbol.flags),
            int(symbol.flags.target_flags),
        )
    else:
        native().lljit_materialization_result_delegate_absolute_symbol(
            result,
            _as_bytes(symbol_name, name="symbol"),
            int(symbol),
        )


@dataclass(frozen=True)
class MaterializationContext:
    """Callback context for a native ORC materialization request."""

    unit_name: str
    target_jitdylib_name: str
    symbols: tuple[str, ...]
    requested_symbols: tuple[str, ...]
    initializer_symbol: str | None
    symbol_flags: dict[str, JITSymbolFlags] = field(default_factory=dict)
    requested_symbol_flags: dict[str, JITSymbolFlags] = field(default_factory=dict)
    _result: object | None = field(default=None, repr=False, compare=False)
    _jitdylib: object | None = field(default=None, repr=False, compare=False)
    _closed: bool = field(default=False, init=False, repr=False, compare=False)

    def _require_active(self) -> object:
        if self._closed or self._result is None:
            raise InvalidStateError("materialization context is no longer active")
        return self._result

    @property
    def target_jitdylib(self) -> "JITDylib":
        """Return the target ``JITDylib`` object for this materialization."""

        if self._jitdylib is None:
            raise InvalidStateError("materialization context has no owning JITDylib")
        return self._jitdylib

    @property
    def execution_session(self) -> "ExecutionSession":
        """Return the owning ORC ``ExecutionSession`` for this materialization."""

        return self.target_jitdylib._owner.execution_session

    def has_symbol(self, name: str) -> bool:
        """Return whether this responsibility covers ``name``."""

        return name in self.symbol_flags

    def symbol_flags_for(self, name: str) -> JITSymbolFlags:
        """Return declared flags for a covered symbol."""

        try:
            return self.symbol_flags[name]
        except KeyError as exc:
            raise KeyError(f"materialization responsibility does not cover symbol: {name}") from exc

    def is_symbol_requested(self, name: str) -> bool:
        """Return whether ``name`` currently has a pending query."""

        return name in self.requested_symbol_flags

    def requested_symbol_flags_for(self, name: str) -> JITSymbolFlags:
        """Return declared flags for a currently requested symbol."""

        try:
            return self.requested_symbol_flags[name]
        except KeyError as exc:
            raise KeyError(f"materialization responsibility did not request symbol: {name}") from exc

    def define_absolute_symbol(self, name: str, address: int, flags: JITSymbolFlags | None = None) -> None:
        """Resolve one absolute symbol for the current materialization request."""

        result = self._require_active()
        symbol = int(address) if flags is None else JITEvaluatedSymbol(int(address), flags)
        _set_materialization_absolute_symbol(result, name, symbol)

    def define_absolute_symbols(self, symbols) -> None:
        """Resolve absolute symbols from a mapping of names to addresses or symbols."""

        result = self._require_active()
        for name, symbol in dict(symbols).items():
            _set_materialization_absolute_symbol(result, name, symbol)

    def define_materializing_symbol(self, name: str, flags: JITSymbolFlags | None = None) -> None:
        """Claim responsibility for one symbol added during materialization."""

        result = self._require_active()
        if flags is None:
            flags = JITSymbolFlags(exported=True, callable=True, absolute=True)
        native().lljit_materialization_result_define_materializing_symbol(
            result,
            _as_bytes(name, name="name"),
            _raw_symbol_flags(flags),
            int(flags.target_flags),
        )

    def define_materializing_symbols(self, symbols) -> None:
        """Claim responsibility for symbols added during materialization."""

        if isinstance(symbols, dict):
            for name, flags in symbols.items():
                self.define_materializing_symbol(name, flags)
            return
        for name in symbols:
            self.define_materializing_symbol(name)

    def defer_symbols(self, symbols) -> None:
        """Return unrequested symbols to ORC as a replacement lazy unit."""

        result = self._require_active()
        symbol_names = tuple(symbols)
        if not symbol_names:
            raise ValueError("deferred symbol list must be non-empty")
        covered = set(self.symbols)
        requested = set(self.requested_symbols)
        for symbol in symbol_names:
            if symbol not in covered:
                raise ValueError(f"deferred symbol is not covered by this materialization context: {symbol}")
            if symbol in requested:
                raise ValueError(f"requested symbol cannot be deferred: {symbol}")
        symbol_array, _symbol_bytes = _native_string_array(symbol_names, name="symbol")
        native().lljit_materialization_result_defer_symbols(result, symbol_array, len(symbol_names))

    def delegate_absolute_symbol(self, name: str, address: int, flags: JITSymbolFlags | None = None) -> None:
        """Resolve one covered symbol through an ORC delegated responsibility."""

        symbol = int(address) if flags is None else JITEvaluatedSymbol(int(address), flags)
        self.delegate_absolute_symbols({name: symbol})

    def delegate_absolute_symbols(self, symbols) -> None:
        """Resolve covered symbols through an ORC delegated responsibility."""

        result = self._require_active()
        symbol_map = dict(symbols)
        if not symbol_map:
            raise ValueError("delegated symbol map must be non-empty")
        covered = set(self.symbols)
        for symbol_name, symbol in symbol_map.items():
            if symbol_name not in covered:
                raise ValueError(f"delegated symbol is not covered by this materialization context: {symbol_name}")
            _delegate_materialization_absolute_symbol(result, symbol_name, symbol)

    def resource_tracker(self) -> "ResourceTracker":
        """Return the ORC ``ResourceTracker`` associated with this responsibility."""

        result = self._require_active()
        if self._jitdylib is None:
            raise InvalidStateError("materialization context has no owning JITDylib")
        error = ctypes.c_void_p()
        handle = native().lljit_materialization_result_resource_tracker(result, ctypes.byref(error))
        if not handle:
            _raise_native(error, "failed to get materialization resource tracker")
        return ResourceTracker(handle, self._jitdylib)

    def resource_key(self) -> int:
        """Return the ORC resource key associated with this responsibility."""

        result = self._require_active()
        error = ctypes.c_void_p()
        key = native().lljit_materialization_result_resource_key(result, ctypes.byref(error))
        if error:
            _raise_native(error, "failed to get materialization resource key")
        return int(key)

    def add_emitted_dependency(
        self,
        symbols,
        dependency_jitdylib: "JITDylib",
        dependency_symbols,
        *,
        mangle: bool = True,
    ) -> None:
        """Declare emitted-symbol dependencies for ``notifyEmitted``."""

        result = self._require_active()
        symbol_names = tuple(symbols)
        dependency_symbol_names = tuple(dependency_symbols)
        if not symbol_names or not dependency_symbol_names:
            raise ValueError("emitted dependency symbol lists must be non-empty")
        symbol_array, _symbol_bytes = _native_string_array(symbol_names, name="symbol")
        dependency_symbol_array, _dependency_symbol_bytes = _native_string_array(
            dependency_symbol_names,
            name="dependency_symbol",
        )
        native().lljit_materialization_result_add_emitted_dependency(
            result,
            symbol_array,
            len(symbol_names),
            dependency_jitdylib._require_open(),
            dependency_symbol_array,
            len(dependency_symbol_names),
            int(bool(mangle)),
        )

    def fail(self, message: str) -> None:
        """Fail the current materialization request with a user-facing message."""

        result = self._require_active()
        native().lljit_materialization_result_set_error(result, _as_bytes(message, name="message"))

    def _close(self) -> None:
        object.__setattr__(self, "_closed", True)


def _materialization_context_from_result(
    result,
    fallback_unit_name: str,
    fallback_symbols: tuple[str, ...],
    jitdylib: "JITDylib",
) -> MaterializationContext:
    initializer = _decode_native_string(native().lljit_materialization_result_initializer_symbol(result))
    return MaterializationContext(
        unit_name=_decode_native_string(native().lljit_materialization_result_unit_name(result)) or fallback_unit_name,
        target_jitdylib_name=_decode_native_string(native().lljit_materialization_result_target_jitdylib_name(result)),
        symbols=_materialization_result_strings(
            result,
            native().lljit_materialization_result_responsible_symbol_count,
            native().lljit_materialization_result_responsible_symbol,
        ) or fallback_symbols,
        requested_symbols=_materialization_result_strings(
            result,
            native().lljit_materialization_result_requested_symbol_count,
            native().lljit_materialization_result_requested_symbol,
        ),
        initializer_symbol=initializer or None,
        symbol_flags=_materialization_result_flags(
            result,
            native().lljit_materialization_result_responsible_symbol_count,
            native().lljit_materialization_result_responsible_symbol,
            native().lljit_materialization_result_responsible_symbol_flags,
            native().lljit_materialization_result_responsible_symbol_target_flags,
        ),
        requested_symbol_flags=_materialization_result_flags(
            result,
            native().lljit_materialization_result_requested_symbol_count,
            native().lljit_materialization_result_requested_symbol,
            native().lljit_materialization_result_requested_symbol_flags,
            native().lljit_materialization_result_requested_symbol_target_flags,
        ),
        _result=result,
        _jitdylib=jitdylib,
    )


@dataclass(frozen=True)
class IRManglingOptions:
    """Typed snapshot of ``llvm::orc::IRSymbolMapper::ManglingOptions``."""

    emulated_tls: bool = False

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


class ExecutionSession:
    """Native borrowed ``llvm::orc::ExecutionSession`` view."""

    def __init__(self, jit: "LLJIT") -> None:
        self._jit = jit
        error = ctypes.c_void_p()
        handle = native().lljit_engine_execution_session(jit._require_open(), ctypes.byref(error))
        if not handle:
            _raise_native(error, "failed to get ExecutionSession")
        self._handle = ctypes.c_void_p(handle)
        self._closed = False

    @property
    def closed(self) -> bool:
        return self._closed or self._jit.closed or not self._handle

    @property
    def target_triple(self) -> str:
        value = native().lljit_execution_session_target_triple(self._require_open())
        return "" if value is None else value.decode("utf-8")

    @property
    def page_size(self) -> int:
        return int(native().lljit_execution_session_page_size(self._require_open()))

    @property
    def symbol_pool_empty(self) -> bool:
        return bool(native().lljit_execution_session_symbol_pool_empty(self._require_open()))

    def _require_open(self) -> ctypes.c_void_p:
        if self.closed:
            raise InvalidStateError("ExecutionSession is closed")
        return self._handle

    def intern(self, symbol: str) -> str:
        result = native().lljit_execution_session_intern(
            self._require_open(),
            _as_bytes(symbol, name="symbol"),
        )
        return _take_string_result(result, f"failed to intern symbol: {symbol}")

    def dump(self) -> str:
        result = native().lljit_execution_session_dump(self._require_open())
        return _take_string_result(result, "failed to dump ExecutionSession")

    def create_bare_jit_dylib(self, name: str) -> "JITDylib":
        error = ctypes.c_void_p()
        handle = native().lljit_execution_session_create_bare_jitdylib(
            self._require_open(),
            _as_bytes(name, name="name"),
            ctypes.byref(error),
        )
        if not handle:
            _raise_native(error, f"failed to create bare JITDylib: {name}")
        return self._jit._wrap_jitdylib_handle(handle)

    def get_jit_dylib_by_name(self, name: str) -> "JITDylib | None":
        error = ctypes.c_void_p()
        handle = native().lljit_execution_session_get_jitdylib_by_name(
            self._require_open(),
            _as_bytes(name, name="name"),
            ctypes.byref(error),
        )
        if not handle:
            _take_error(error)
            return None
        return self._jit._wrap_jitdylib_handle(handle)

    def remove_jit_dylib(self, jd: "JITDylib") -> None:
        self.remove_jit_dylibs([jd])

    def remove_jit_dylibs(self, jds) -> None:
        jitdylibs = tuple(jds)
        if not jitdylibs:
            raise ValueError("JITDylib list is empty")
        names = tuple(jd.name for jd in jitdylibs)
        handles = (ctypes.c_void_p * len(jitdylibs))()
        for index, jd in enumerate(jitdylibs):
            handles[index] = jd._require_open()
        error = ctypes.c_void_p()
        ok = native().lljit_execution_session_remove_jitdylibs(
            self._require_open(),
            handles,
            len(jitdylibs),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to remove JITDylibs")
        for name in names:
            self._jit._mark_jitdylib_removed(name)

    def report_error(self, message: str) -> None:
        native().lljit_execution_session_report_error(
            self._require_open(),
            _as_bytes(message, name="message"),
        )

    def register_resource_manager(self, on_remove=None, on_transfer=None) -> "ResourceManager":
        if on_remove is None and on_transfer is None:
            raise ValueError("at least one ResourceManager callback is required")

        callback_state = {"last_error": None}

        def _remove_callback(jitdylib_name, resource_key, _user_data) -> int:
            if on_remove is None:
                return 1
            try:
                result = on_remove(_decode_native_string(jitdylib_name), int(resource_key))
                return 0 if result is False else 1
            except Exception as exc:
                callback_state["last_error"] = exc
                return 0

        def _transfer_callback(jitdylib_name, destination_resource_key, source_resource_key, _user_data) -> None:
            if on_transfer is None:
                return
            try:
                on_transfer(
                    _decode_native_string(jitdylib_name),
                    int(destination_resource_key),
                    int(source_resource_key),
                )
            except Exception as exc:
                callback_state["last_error"] = exc

        remove_callback = ResourceManagerRemoveCallback(_remove_callback) if on_remove is not None else ResourceManagerRemoveCallback()
        transfer_callback = (
            ResourceManagerTransferCallback(_transfer_callback)
            if on_transfer is not None
            else ResourceManagerTransferCallback()
        )
        error = ctypes.c_void_p()
        handle = native().lljit_execution_session_register_resource_manager(
            self._require_open(),
            remove_callback,
            transfer_callback,
            None,
            ctypes.byref(error),
        )
        if not handle:
            _raise_native(error, "failed to register ResourceManager")
        return ResourceManager(
            handle,
            self,
            remove_callback=remove_callback,
            transfer_callback=transfer_callback,
            callback_state=callback_state,
        )

    def create_mangle_and_interner(self, data_layout: str | DataLayout | None = None) -> "MangleAndInterner":
        return MangleAndInterner(self, self._jit.data_layout if data_layout is None else DataLayout(str(data_layout)))

    def close(self) -> None:
        if self._closed:
            return
        if self._handle:
            native().lljit_execution_session_destroy(self._handle)
            self._handle = ctypes.c_void_p()
        self._closed = True

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass


class ResourceManager:
    """Registered ORC ``ResourceManager`` callback handle."""

    def __init__(
        self,
        handle: int,
        owner: ExecutionSession,
        *,
        remove_callback,
        transfer_callback,
        callback_state: dict,
    ) -> None:
        self._handle = ctypes.c_void_p(handle)
        self._owner = owner
        self._remove_callback = remove_callback
        self._transfer_callback = transfer_callback
        self._callback_state = callback_state
        self._closed = False
        owner._jit._resource_managers.append(self)

    @property
    def closed(self) -> bool:
        return (
            self._closed
            or not self._handle
            or self._owner.closed
            or bool(native().lljit_resource_manager_is_closed(self._handle))
        )

    @property
    def last_callback_error(self):
        return self._callback_state.get("last_error")

    def _require_open(self) -> ctypes.c_void_p:
        if self.closed:
            raise InvalidStateError("ResourceManager is closed")
        return self._handle

    def unregister(self) -> None:
        error = ctypes.c_void_p()
        handle = self._require_open()
        ok = native().lljit_resource_manager_unregister(handle, ctypes.byref(error))
        if not ok:
            _raise_native(error, "failed to unregister ResourceManager")
        native().lljit_resource_manager_destroy(handle)
        self._handle = ctypes.c_void_p()
        self._closed = True

    def close(self) -> None:
        if self._closed:
            return
        if self._handle:
            native().lljit_resource_manager_destroy(self._handle)
            self._handle = ctypes.c_void_p()
        self._closed = True

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass


class ResourceTracker:
    """Native ``llvm::orc::ResourceTracker`` handle."""

    def __init__(self, handle: int, owner: "JITDylib") -> None:
        self._handle = ctypes.c_void_p(handle)
        self._owner = owner
        self._closed = False
        owner._owner._trackers.append(self)

    @property
    def closed(self) -> bool:
        return self._closed or not self._handle or bool(native().lljit_resource_tracker_is_closed(self._handle))

    @property
    def resource_key(self) -> int:
        error = ctypes.c_void_p()
        key = native().lljit_resource_tracker_resource_key(self._require_open(), ctypes.byref(error))
        if error:
            _raise_native(error, "failed to get ResourceTracker resource key")
        return int(key)

    def _require_open(self) -> ctypes.c_void_p:
        if self.closed:
            raise InvalidStateError("ResourceTracker is closed")
        self._owner._require_open()
        return self._handle

    def remove(self) -> None:
        error = ctypes.c_void_p()
        ok = native().lljit_resource_tracker_remove(self._require_open(), ctypes.byref(error))
        if not ok:
            _raise_native(error, "failed to remove ResourceTracker resources")
        self._closed = True

    def transfer_to(self, target: "ResourceTracker") -> None:
        error = ctypes.c_void_p()
        ok = native().lljit_resource_tracker_transfer_to(
            self._require_open(),
            target._require_open(),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to transfer ResourceTracker resources")
        self._closed = True

    def close(self) -> None:
        if self._handle:
            native().lljit_resource_tracker_destroy(self._handle)
            self._handle = ctypes.c_void_p()
        self._closed = True

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass


class JITDylib:
    """Native borrowed ``llvm::orc::JITDylib`` handle."""

    def __init__(self, handle: int, owner: "LLJIT") -> None:
        self._handle = ctypes.c_void_p(handle)
        self._owner = owner
        self._closed = False
        self._materialization_callbacks = []

    @property
    def name(self) -> str:
        if not self._handle:
            return ""
        value = native().lljit_jitdylib_name(self._handle)
        return "" if value is None else value.decode("utf-8")

    @property
    def closed(self) -> bool:
        return self._closed or self._owner.closed

    def _require_open(self) -> ctypes.c_void_p:
        if self.closed or not self._handle:
            raise InvalidStateError("JITDylib is closed")
        self._owner._require_open()
        return self._handle

    def create_resource_tracker(self) -> ResourceTracker:
        error = ctypes.c_void_p()
        handle = native().lljit_jitdylib_create_resource_tracker(self._require_open(), ctypes.byref(error))
        if not handle:
            _raise_native(error, "failed to create ResourceTracker")
        return ResourceTracker(handle, self)

    def get_default_resource_tracker(self) -> ResourceTracker:
        error = ctypes.c_void_p()
        handle = native().lljit_jitdylib_default_resource_tracker(self._require_open(), ctypes.byref(error))
        if not handle:
            _raise_native(error, "failed to get default ResourceTracker")
        return ResourceTracker(handle, self)

    def define_absolute_symbols(
        self,
        symbols: dict[str, int | JITEvaluatedSymbol],
        *,
        mangle: bool = True,
        tracker: ResourceTracker | None = None,
    ) -> None:
        self.define_absolute_symbol_map(symbols, mangle=mangle, tracker=tracker)

    def define_absolute_symbol_map(
        self,
        symbols: dict[str, int | JITEvaluatedSymbol],
        *,
        mangle: bool = True,
        tracker: ResourceTracker | None = None,
    ) -> None:
        if not symbols:
            raise ValueError("symbol map is empty")
        if tracker is None:
            tracker = self.create_resource_tracker()

        names = tuple(symbols)
        name_bytes = [_as_bytes(name, name="symbol") for name in names]
        name_array = (ctypes.c_char_p * len(name_bytes))(*name_bytes)
        addresses: list[int] = []
        raw_flags: list[int] = []
        raw_target_flags: list[int] = []
        for symbol in symbols.values():
            if isinstance(symbol, JITEvaluatedSymbol):
                addresses.append(int(symbol.address))
                raw_flags.append(_raw_symbol_flags(symbol.flags))
                raw_target_flags.append(int(symbol.flags.target_flags))
            else:
                addresses.append(int(symbol))
                raw_flags.append(_raw_symbol_flags(JITSymbolFlags(exported=True, callable=True, absolute=True)))
                raw_target_flags.append(0)
        address_array = (ctypes.c_uint64 * len(addresses))(*addresses)
        raw_flag_array = (ctypes.c_uint32 * len(raw_flags))(*raw_flags)
        raw_target_flag_array = (ctypes.c_uint32 * len(raw_target_flags))(*raw_target_flags)
        error = ctypes.c_void_p()
        ok = native().lljit_jitdylib_define_absolute_symbols(
            self._require_open(),
            name_array,
            address_array,
            raw_flag_array,
            raw_target_flag_array,
            len(name_bytes),
            int(bool(mangle)),
            tracker._require_open(),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to define absolute symbol map")

    def define_absolute_symbol(
        self,
        name: str,
        address: int,
        *,
        flags: JITSymbolFlags | None = None,
        exported: bool = True,
        weak: bool = False,
        mangle: bool = True,
        tracker: ResourceTracker | None = None,
    ) -> None:
        if flags is not None:
            self.define_absolute_symbols(
                {name: JITEvaluatedSymbol(int(address), flags)},
                mangle=mangle,
                tracker=tracker,
            )
            return
        if tracker is None:
            tracker = self.create_resource_tracker()
        error = ctypes.c_void_p()
        ok = native().lljit_jitdylib_define_absolute_symbol(
            self._require_open(),
            _as_bytes(name, name="name"),
            int(address),
            int(bool(exported)),
            int(bool(weak)),
            int(bool(mangle)),
            tracker._require_open(),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to define absolute symbol")

    def define_ir_materialization_unit(
        self,
        module: ThreadSafeModule,
        tracker: ResourceTracker | None = None,
    ) -> ResourceTracker:
        """Define a ``BasicIRLayerMaterializationUnit`` for an IR module."""

        self._require_open()
        module._require_unconsumed()
        if tracker is None:
            tracker = self.create_resource_tracker()
        error = ctypes.c_void_p()
        ok = native().lljit_jitdylib_define_basic_ir_materialization_unit(
            self._handle,
            module._handle,
            tracker._handle,
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to define BasicIRLayerMaterializationUnit")
        return tracker

    def define_object_materialization_unit(
        self,
        object: bytes | str,
        *,
        object_name: str | None = None,
        tracker: ResourceTracker | None = None,
    ) -> ResourceTracker:
        """Define a ``BasicObjectLayerMaterializationUnit`` for an object file."""

        self._require_open()
        if tracker is None:
            tracker = self.create_resource_tracker()
        error = ctypes.c_void_p()
        if isinstance(object, bytes):
            ok = native().lljit_jitdylib_define_basic_object_materialization_unit(
                self._handle,
                _as_optional_bytes(object_name, name="object_name"),
                object,
                len(object),
                tracker._require_open(),
                ctypes.byref(error),
            )
        else:
            ok = native().lljit_jitdylib_define_basic_object_file_materialization_unit(
                self._handle,
                _as_bytes(object, name="object"),
                tracker._require_open(),
                ctypes.byref(error),
            )
        if not ok:
            _raise_native(error, "failed to define BasicObjectLayerMaterializationUnit")
        return tracker

    def define_custom_materialization_unit(
        self,
        symbols,
        materialize,
        *,
        unit_name: str | None = None,
        mangle: bool = True,
        tracker: ResourceTracker | None = None,
        discard=None,
        materialize_requested_only: bool = False,
        initializer_symbol: str | None = None,
    ) -> None:
        if not symbols:
            raise ValueError("symbol list is empty")
        if tracker is None:
            tracker = self.create_resource_tracker()

        if isinstance(symbols, dict):
            symbol_names = tuple(symbols)
            raw_flags: list[int] = []
            raw_target_flags: list[int] = []
            for symbol_flags in symbols.values():
                if isinstance(symbol_flags, JITEvaluatedSymbol):
                    symbol_flags = symbol_flags.flags
                if not isinstance(symbol_flags, JITSymbolFlags):
                    raise TypeError("custom materialization symbol flag values must be JITSymbolFlags")
                raw_flags.append(_raw_symbol_flags(symbol_flags))
                raw_target_flags.append(int(symbol_flags.target_flags))
        else:
            symbol_names = tuple(symbols)
            default_flags = JITSymbolFlags(exported=True, callable=True, absolute=True)
            raw_flags = [_raw_symbol_flags(default_flags)] * len(symbol_names)
            raw_target_flags = [int(default_flags.target_flags)] * len(symbol_names)

        symbol_bytes = [_as_bytes(symbol, name="symbol") for symbol in symbol_names]
        symbol_array = (ctypes.c_char_p * len(symbol_bytes))(*symbol_bytes)
        raw_flag_array = (ctypes.c_uint32 * len(raw_flags))(*raw_flags)
        raw_target_flag_array = (ctypes.c_uint32 * len(raw_target_flags))(*raw_target_flags)

        def _callback(callback_unit_name, callback_symbols, symbol_count, result, _user_data) -> int:
            context = None
            try:
                name = _decode_native_string(callback_unit_name)
                responsible = tuple(
                    _decode_native_string(callback_symbols[index])
                    for index in range(int(symbol_count))
                )
                context = _materialization_context_from_result(result, name, responsible, self)
                resolved = materialize(context)
                if resolved is None:
                    resolved = {}
                for symbol_name, symbol in dict(resolved).items():
                    _set_materialization_absolute_symbol(result, symbol_name, symbol)
                return 1
            except Exception as exc:
                message = str(exc) or exc.__class__.__name__
                native().lljit_materialization_result_set_error(result, _as_bytes(message, name="error"))
                return 0
            finally:
                if context is not None:
                    context._close()

        callback = AbsoluteMaterializationCallback(_callback)
        discard_callback = AbsoluteDiscardCallback()
        if discard is not None:
            def _discard_callback(callback_unit_name, callback_symbol, _user_data) -> None:
                try:
                    discard(_decode_native_string(callback_unit_name), _decode_native_string(callback_symbol))
                except Exception:
                    pass

            discard_callback = AbsoluteDiscardCallback(_discard_callback)

        error = ctypes.c_void_p()
        ok = native().lljit_jitdylib_define_custom_materialization_unit(
            self._require_open(),
            _as_optional_bytes(unit_name, name="unit_name"),
            symbol_array,
            raw_flag_array,
            raw_target_flag_array,
            len(symbol_bytes),
            int(bool(mangle)),
            int(bool(materialize_requested_only)),
            callback,
            discard_callback,
            None,
            _as_optional_bytes(initializer_symbol, name="initializer_symbol"),
            tracker._require_open(),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to define custom materialization unit")
        self._materialization_callbacks.append((materialize, callback, discard, discard_callback, tracker))

    def define_lazy_absolute_symbols(
        self,
        symbols,
        materialize,
        *,
        unit_name: str | None = None,
        exported: bool = True,
        weak: bool = False,
        mangle: bool = True,
        tracker: ResourceTracker | None = None,
        discard=None,
        with_context: bool = False,
        materialize_requested_only: bool = False,
        initializer_symbol: str | None = None,
    ) -> None:
        if not symbols:
            raise ValueError("symbol list is empty")
        if tracker is None:
            tracker = self.create_resource_tracker()

        raw_flag_array = None
        raw_target_flag_array = None
        if isinstance(symbols, dict):
            symbol_names = tuple(symbols)
            raw_flags: list[int] = []
            raw_target_flags: list[int] = []
            for symbol_flags in symbols.values():
                if isinstance(symbol_flags, JITEvaluatedSymbol):
                    symbol_flags = symbol_flags.flags
                if not isinstance(symbol_flags, JITSymbolFlags):
                    raise TypeError("lazy absolute symbol flag values must be JITSymbolFlags")
                raw_flags.append(_raw_symbol_flags(symbol_flags))
                raw_target_flags.append(int(symbol_flags.target_flags))
            raw_flag_array = (ctypes.c_uint32 * len(raw_flags))(*raw_flags)
            raw_target_flag_array = (ctypes.c_uint32 * len(raw_target_flags))(*raw_target_flags)
        else:
            symbol_names = tuple(symbols)

        symbol_bytes = [_as_bytes(symbol, name="symbol") for symbol in symbol_names]
        symbol_array = (ctypes.c_char_p * len(symbol_bytes))(*symbol_bytes)

        def _callback(callback_unit_name, callback_symbols, symbol_count, result, _user_data) -> int:
            context = None
            try:
                name = _decode_native_string(callback_unit_name)
                responsible = tuple(
                    _decode_native_string(callback_symbols[index])
                    for index in range(int(symbol_count))
                )
                if with_context:
                    initializer = _decode_native_string(native().lljit_materialization_result_initializer_symbol(result))
                    context = MaterializationContext(
                        unit_name=_decode_native_string(native().lljit_materialization_result_unit_name(result)) or name,
                        target_jitdylib_name=_decode_native_string(
                            native().lljit_materialization_result_target_jitdylib_name(result)
                        ),
                        symbols=_materialization_result_strings(
                            result,
                            native().lljit_materialization_result_responsible_symbol_count,
                            native().lljit_materialization_result_responsible_symbol,
                        ) or responsible,
                        requested_symbols=_materialization_result_strings(
                            result,
                            native().lljit_materialization_result_requested_symbol_count,
                            native().lljit_materialization_result_requested_symbol,
                        ),
                        initializer_symbol=initializer or None,
                        symbol_flags=_materialization_result_flags(
                            result,
                            native().lljit_materialization_result_responsible_symbol_count,
                            native().lljit_materialization_result_responsible_symbol,
                            native().lljit_materialization_result_responsible_symbol_flags,
                            native().lljit_materialization_result_responsible_symbol_target_flags,
                        ),
                        requested_symbol_flags=_materialization_result_flags(
                            result,
                            native().lljit_materialization_result_requested_symbol_count,
                            native().lljit_materialization_result_requested_symbol,
                            native().lljit_materialization_result_requested_symbol_flags,
                            native().lljit_materialization_result_requested_symbol_target_flags,
                        ),
                        _result=result,
                        _jitdylib=self,
                    )
                    resolved = materialize(context)
                else:
                    resolved = materialize(name, responsible)
                if resolved is None:
                    resolved = {}
                for symbol_name, symbol in dict(resolved).items():
                    _set_materialization_absolute_symbol(result, symbol_name, symbol)
                return 1
            except Exception as exc:
                message = str(exc) or exc.__class__.__name__
                native().lljit_materialization_result_set_error(result, _as_bytes(message, name="error"))
                return 0
            finally:
                if context is not None:
                    context._close()

        callback = AbsoluteMaterializationCallback(_callback)
        discard_callback = AbsoluteDiscardCallback()
        if discard is not None:
            def _discard_callback(callback_unit_name, callback_symbol, _user_data) -> None:
                try:
                    discard(_decode_native_string(callback_unit_name), _decode_native_string(callback_symbol))
                except Exception:
                    pass

            discard_callback = AbsoluteDiscardCallback(_discard_callback)
        error = ctypes.c_void_p()
        if raw_flag_array is None:
            ok = native().lljit_jitdylib_define_lazy_absolute_symbols(
                self._require_open(),
                _as_optional_bytes(unit_name, name="unit_name"),
                symbol_array,
                len(symbol_bytes),
                int(bool(exported)),
                int(bool(weak)),
                int(bool(mangle)),
                int(bool(materialize_requested_only)),
                callback,
                discard_callback,
                None,
                _as_optional_bytes(initializer_symbol, name="initializer_symbol"),
                tracker._require_open(),
                ctypes.byref(error),
            )
        else:
            ok = native().lljit_jitdylib_define_lazy_absolute_symbols_with_flags(
                self._require_open(),
                _as_optional_bytes(unit_name, name="unit_name"),
                symbol_array,
                raw_flag_array,
                raw_target_flag_array,
                len(symbol_bytes),
                int(bool(mangle)),
                int(bool(materialize_requested_only)),
                callback,
                discard_callback,
                None,
                _as_optional_bytes(initializer_symbol, name="initializer_symbol"),
                tracker._require_open(),
                ctypes.byref(error),
            )
        if not ok:
            _raise_native(error, "failed to define lazy absolute symbols")
        self._materialization_callbacks.append((materialize, callback, discard, discard_callback, tracker))

    def define_alias(
        self,
        alias: str,
        aliasee: str,
        *,
        flags: JITSymbolFlags | None = None,
        exported: bool = True,
        weak: bool = False,
        mangle: bool = True,
        tracker: ResourceTracker | None = None,
    ) -> None:
        if flags is not None:
            self.define_aliases({alias: (aliasee, flags)}, mangle=mangle, tracker=tracker)
            return
        if tracker is None:
            tracker = self.create_resource_tracker()
        error = ctypes.c_void_p()
        ok = native().lljit_jitdylib_define_alias(
            self._require_open(),
            _as_bytes(alias, name="alias"),
            _as_bytes(aliasee, name="aliasee"),
            int(bool(exported)),
            int(bool(weak)),
            int(bool(mangle)),
            tracker._require_open(),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, f"failed to define alias {alias} -> {aliasee}")

    def define_aliases(
        self,
        aliases: dict[str, str],
        *,
        exported: bool = True,
        weak: bool = False,
        mangle: bool = True,
        tracker: ResourceTracker | None = None,
    ) -> None:
        if tracker is None:
            tracker = self.create_resource_tracker()
        if any(isinstance(value, tuple) for value in aliases.values()):
            default_flags = JITSymbolFlags(exported=exported, weak=weak, callable=True, absolute=True)
            alias_array, aliasee_array, raw_flag_array, raw_target_flag_array, alias_bytes, _aliasee_bytes = (
                _native_alias_arrays_with_flags(aliases, default_flags)
            )
            error = ctypes.c_void_p()
            ok = native().lljit_jitdylib_define_aliases_with_flags(
                self._require_open(),
                alias_array,
                aliasee_array,
                raw_flag_array,
                raw_target_flag_array,
                len(alias_bytes),
                int(bool(mangle)),
                tracker._require_open(),
                ctypes.byref(error),
            )
            if not ok:
                _raise_native(error, "failed to define aliases")
            return
        alias_array, aliasee_array, alias_bytes, _aliasee_bytes = _native_alias_arrays(aliases)
        error = ctypes.c_void_p()
        ok = native().lljit_jitdylib_define_aliases(
            self._require_open(),
            alias_array,
            aliasee_array,
            len(alias_bytes),
            int(bool(exported)),
            int(bool(weak)),
            int(bool(mangle)),
            tracker._require_open(),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to define aliases")

    def define_reexport(
        self,
        source: "JITDylib",
        alias: str,
        aliasee: str,
        *,
        flags: JITSymbolFlags | None = None,
        exported: bool = True,
        weak: bool = False,
        mangle: bool = True,
        match_all_symbols: bool = False,
        tracker: ResourceTracker | None = None,
    ) -> None:
        if flags is not None:
            self.define_reexports(
                source,
                {alias: (aliasee, flags)},
                mangle=mangle,
                match_all_symbols=match_all_symbols,
                tracker=tracker,
            )
            return
        if tracker is None:
            tracker = self.create_resource_tracker()
        error = ctypes.c_void_p()
        ok = native().lljit_jitdylib_define_reexport(
            self._require_open(),
            source._require_open(),
            _as_bytes(alias, name="alias"),
            _as_bytes(aliasee, name="aliasee"),
            int(bool(exported)),
            int(bool(weak)),
            int(bool(mangle)),
            int(bool(match_all_symbols)),
            tracker._require_open(),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, f"failed to define reexport {alias} -> {aliasee}")

    def define_reexports(
        self,
        source: "JITDylib",
        aliases: dict[str, str],
        *,
        exported: bool = True,
        weak: bool = False,
        mangle: bool = True,
        match_all_symbols: bool = False,
        tracker: ResourceTracker | None = None,
    ) -> None:
        if tracker is None:
            tracker = self.create_resource_tracker()
        if any(isinstance(value, tuple) for value in aliases.values()):
            default_flags = JITSymbolFlags(exported=exported, weak=weak, callable=True, absolute=True)
            alias_array, aliasee_array, raw_flag_array, raw_target_flag_array, alias_bytes, _aliasee_bytes = (
                _native_alias_arrays_with_flags(aliases, default_flags)
            )
            error = ctypes.c_void_p()
            ok = native().lljit_jitdylib_define_reexports_with_flags(
                self._require_open(),
                source._require_open(),
                alias_array,
                aliasee_array,
                raw_flag_array,
                raw_target_flag_array,
                len(alias_bytes),
                int(bool(mangle)),
                int(bool(match_all_symbols)),
                tracker._require_open(),
                ctypes.byref(error),
            )
            if not ok:
                _raise_native(error, "failed to define reexports")
            return
        alias_array, aliasee_array, alias_bytes, _aliasee_bytes = _native_alias_arrays(aliases)
        error = ctypes.c_void_p()
        ok = native().lljit_jitdylib_define_reexports(
            self._require_open(),
            source._require_open(),
            alias_array,
            aliasee_array,
            len(alias_bytes),
            int(bool(exported)),
            int(bool(weak)),
            int(bool(mangle)),
            int(bool(match_all_symbols)),
            tracker._require_open(),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to define reexports")

    def add_generator(self, generator):
        generator.attach(self)
        return generator

    def remove_generator(self, generator) -> None:
        generator.remove()

    def clear(self) -> None:
        error = ctypes.c_void_p()
        ok = native().lljit_jitdylib_clear(self._require_open(), ctypes.byref(error))
        if not ok:
            _raise_native(error, "failed to clear JITDylib")

    def set_link_order(self, order: list["JITDylib"], *, link_against_self_first: bool = True) -> None:
        self._require_open()
        handles = (ctypes.c_void_p * len(order))()
        for index, jd in enumerate(order):
            handles[index] = jd._require_open()
        error = ctypes.c_void_p()
        ok = native().lljit_jitdylib_set_link_order(
            self._handle,
            handles,
            len(order),
            int(bool(link_against_self_first)),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to set JITDylib link order")

    def add_to_link_order(self, target: "JITDylib", *, match_all_symbols: bool = False) -> None:
        error = ctypes.c_void_p()
        ok = native().lljit_jitdylib_add_to_link_order(
            self._require_open(),
            target._require_open(),
            int(bool(match_all_symbols)),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to add JITDylib to link order")

    def replace_in_link_order(
        self,
        old_target: "JITDylib",
        new_target: "JITDylib",
        *,
        match_all_symbols: bool = False,
    ) -> None:
        error = ctypes.c_void_p()
        ok = native().lljit_jitdylib_replace_in_link_order(
            self._require_open(),
            old_target._require_open(),
            new_target._require_open(),
            int(bool(match_all_symbols)),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to replace JITDylib in link order")

    def remove_from_link_order(self, target: "JITDylib") -> None:
        error = ctypes.c_void_p()
        ok = native().lljit_jitdylib_remove_from_link_order(
            self._require_open(),
            target._require_open(),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to remove JITDylib from link order")

    def get_link_order(self) -> list[str]:
        value = native().lljit_jitdylib_link_order_names(self._require_open())
        text = "" if value is None else value.decode("utf-8")
        if not text:
            return []
        return [name for name in text.split(",") if name]

    def get_dfs_link_order(self) -> list[str]:
        result = native().lljit_jitdylib_dfs_link_order_names(self._require_open())
        text = _take_string_result(result, "failed to get DFS link order")
        return [name for name in text.split(",") if name]

    def get_reverse_dfs_link_order(self) -> list[str]:
        result = native().lljit_jitdylib_reverse_dfs_link_order_names(self._require_open())
        text = _take_string_result(result, "failed to get reverse DFS link order")
        return [name for name in text.split(",") if name]

    def dump(self) -> str:
        result = native().lljit_jitdylib_dump(self._require_open())
        return _take_string_result(result, "failed to dump JITDylib")

    def remove_symbols(self, symbols: list[str], *, mangle: bool = True) -> None:
        if not symbols:
            raise ValueError("symbol list is empty")
        symbol_bytes = [_as_bytes(symbol, name="symbol") for symbol in symbols]
        symbol_array = (ctypes.c_char_p * len(symbol_bytes))(*symbol_bytes)
        error = ctypes.c_void_p()
        ok = native().lljit_jitdylib_remove_symbols(
            self._require_open(),
            symbol_array,
            len(symbol_bytes),
            int(bool(mangle)),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to remove JITDylib symbols")

    def initialize(self) -> None:
        self._owner.initialize(self)

    def deinitialize(self) -> None:
        self._owner.deinitialize(self)

    def close(self) -> None:
        if self._handle:
            native().lljit_jitdylib_destroy(self._handle)
            self._handle = ctypes.c_void_p()
        self._closed = True

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass


class IRCompiler:
    """Borrowed native ``llvm::orc::IRCompileLayer::IRCompiler`` handle."""

    def __init__(self, handle: int, owner: "LLJIT") -> None:
        self._handle = ctypes.c_void_p(handle)
        self._owner = owner
        self._closed = False

    @property
    def closed(self) -> bool:
        return (
            self._closed
            or not self._handle
            or self._owner.closed
            or bool(native().lljit_ir_compiler_is_closed(self._handle))
        )

    @property
    def kind(self) -> str:
        value = native().lljit_ir_compiler_kind(self._require_open())
        return "" if value is None else value.decode("utf-8")

    @property
    def mangling_options(self) -> IRManglingOptions:
        return IRManglingOptions._from_native(native().lljit_ir_compiler_mangling_options(self._require_open()))

    def _require_open(self) -> ctypes.c_void_p:
        if self.closed:
            raise InvalidStateError("IRCompiler is closed")
        self._owner._require_open()
        return self._handle

    def close(self) -> None:
        if self._closed:
            return
        if self._handle:
            native().lljit_ir_compiler_destroy(self._handle)
            self._handle = ctypes.c_void_p()
        self._closed = True

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass


class IRLayer:
    """Borrowed native ``llvm::orc::IRLayer`` handle owned by ``LLJIT``."""

    def __init__(self, handle: int, owner: "LLJIT") -> None:
        self._handle = ctypes.c_void_p(handle)
        self._owner = owner
        self._closed = False

    @property
    def closed(self) -> bool:
        return (
            self._closed
            or not self._handle
            or self._owner.closed
            or bool(native().lljit_ir_layer_is_closed(self._handle))
        )

    @property
    def kind(self) -> str:
        value = native().lljit_ir_layer_kind(self._require_open())
        return "" if value is None else value.decode("utf-8")

    @property
    def clone_to_new_context_on_emit(self) -> bool:
        return bool(native().lljit_ir_layer_get_clone_to_new_context_on_emit(self._require_open()))

    def set_clone_to_new_context_on_emit(self, enabled: bool) -> None:
        error = ctypes.c_void_p()
        ok = native().lljit_ir_layer_set_clone_to_new_context_on_emit(
            self._require_open(),
            int(bool(enabled)),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to set IRLayer clone-to-new-context flag")

    def set_notify_compiled(self, callback) -> None:
        """Set or clear an ``IRCompileLayer`` notify-compiled callback."""

        error = ctypes.c_void_p()
        if callback is None:
            ok = native().lljit_ir_compile_layer_set_notify_compiled(
                self._require_open(),
                IRLayerNotifyCompiledCallback(),
                None,
                ctypes.byref(error),
            )
            if not ok:
                _raise_native(error, "failed to clear IRCompileLayer notify-compiled callback")
            self._owner._ir_layer_notify_callbacks.pop(id(self), None)
            return

        def _callback(module_name, symbols, symbol_count, _user_data) -> int:
            try:
                name = _decode_native_string(module_name)
                symbol_names = tuple(
                    _decode_native_string(symbols[index])
                    for index in range(int(symbol_count))
                )
                callback(name, symbol_names)
                return 1
            except Exception:
                return 0

        native_callback = IRLayerNotifyCompiledCallback(_callback)
        ok = native().lljit_ir_compile_layer_set_notify_compiled(
            self._require_open(),
            native_callback,
            None,
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to set IRCompileLayer notify-compiled callback")
        self._owner._ir_layer_notify_callbacks[id(self)] = (self, callback, native_callback)

    @property
    def compiler(self) -> IRCompiler:
        error = ctypes.c_void_p()
        handle = native().lljit_ir_compile_layer_compiler(self._require_open(), ctypes.byref(error))
        if not handle:
            _raise_native(error, "failed to get IRCompileLayer compiler")
        return IRCompiler(handle, self._owner)

    def _require_open(self) -> ctypes.c_void_p:
        if self.closed:
            raise InvalidStateError("IRLayer is closed")
        self._owner._require_open()
        return self._handle

    def close(self) -> None:
        if self._closed:
            return
        if self._handle:
            native().lljit_ir_layer_destroy(self._handle)
            self._handle = ctypes.c_void_p()
        self._closed = True

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass


class ObjectLinkingLayerPlugin:
    """Handle for a plugin installed on an LLJIT-owned ObjectLinkingLayer."""

    def __init__(self, handle: int, owner: "LLJIT") -> None:
        self._handle = ctypes.c_void_p(handle)
        self._owner = owner
        self._closed = False

    @property
    def closed(self) -> bool:
        return (
            self._closed
            or not self._handle
            or self._owner.closed
            or bool(native().lljit_object_linking_layer_plugin_is_closed(self._handle))
        )

    @property
    def kind(self) -> str:
        value = native().lljit_object_linking_layer_plugin_kind(self._require_open())
        return "" if value is None else value.decode("utf-8")

    def _require_open(self) -> ctypes.c_void_p:
        if self.closed:
            raise InvalidStateError("ObjectLinkingLayerPlugin is closed")
        self._owner._require_open()
        return self._handle

    def remove(self) -> None:
        error = ctypes.c_void_p()
        handle = self._require_open()
        ok = native().lljit_object_linking_layer_plugin_remove(handle, ctypes.byref(error))
        if not ok:
            _raise_native(error, "failed to remove ObjectLinkingLayer plugin")
        native().lljit_object_linking_layer_plugin_destroy(handle)
        self._handle = ctypes.c_void_p()
        self._closed = True

    def close(self) -> None:
        if self._closed:
            return
        if self._handle:
            native().lljit_object_linking_layer_plugin_destroy(self._handle)
            self._handle = ctypes.c_void_p()
        self._closed = True

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass


class ObjectLayer:
    """Borrowed native ``llvm::orc::ObjectLayer`` handle owned by ``LLJIT``."""

    def __init__(self, handle: int, owner: "LLJIT") -> None:
        self._handle = ctypes.c_void_p(handle)
        self._owner = owner
        self._closed = False

    @property
    def closed(self) -> bool:
        return (
            self._closed
            or not self._handle
            or self._owner.closed
            or bool(native().lljit_object_layer_is_closed(self._handle))
        )

    @property
    def kind(self) -> str:
        value = native().lljit_object_layer_kind(self._require_open())
        return "" if value is None else value.decode("utf-8")

    @property
    def is_jitlink(self) -> bool:
        return bool(native().lljit_object_layer_is_jitlink(self._require_open()))

    def set_override_object_flags_with_responsibility_flags(self, enabled: bool) -> None:
        error = ctypes.c_void_p()
        ok = native().lljit_object_linking_layer_set_override_object_flags_with_responsibility_flags(
            self._require_open(),
            int(bool(enabled)),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to set ObjectLinkingLayer object-flag override")

    def set_auto_claim_responsibility_for_object_symbols(self, enabled: bool) -> None:
        error = ctypes.c_void_p()
        ok = native().lljit_object_linking_layer_set_auto_claim_responsibility_for_object_symbols(
            self._require_open(),
            int(bool(enabled)),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to set ObjectLinkingLayer auto-claim policy")

    def add_eh_frame_registration_plugin(self) -> ObjectLinkingLayerPlugin:
        error = ctypes.c_void_p()
        handle = native().lljit_object_linking_layer_add_eh_frame_registration_plugin(
            self._require_open(),
            ctypes.byref(error),
        )
        if not handle:
            _raise_native(error, "failed to add EHFrameRegistrationPlugin")
        return ObjectLinkingLayerPlugin(handle, self._owner)

    def add_unwind_info_registration_plugin(self) -> ObjectLinkingLayerPlugin:
        error = ctypes.c_void_p()
        handle = native().lljit_object_linking_layer_add_unwind_info_registration_plugin(
            self._require_open(),
            ctypes.byref(error),
        )
        if not handle:
            _raise_native(error, "failed to add UnwindInfoRegistrationPlugin")
        return ObjectLinkingLayerPlugin(handle, self._owner)

    def _require_open(self) -> ctypes.c_void_p:
        if self.closed:
            raise InvalidStateError("ObjectLayer is closed")
        self._owner._require_open()
        return self._handle

    def close(self) -> None:
        if self._closed:
            return
        if self._handle:
            native().lljit_object_layer_destroy(self._handle)
            self._handle = ctypes.c_void_p()
        self._closed = True

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass


class LLJIT:
    """Low-level ORC-shaped LLJIT wrapper with a native engine handle."""

    def __init__(self, handle: int) -> None:
        self._handle = ctypes.c_void_p(handle)
        self._closed = False
        self._execution_session = ExecutionSession(self)
        self._jitdylibs: list[JITDylib] = []
        self._trackers: list[ResourceTracker] = []
        self._resource_managers: list[ResourceManager] = []
        self._object_cache = None
        self._object_cache_get_callback = None
        self._object_cache_notify_callback = None
        self._ir_transform_callable = None
        self._ir_transform_callback = None
        self._object_transform_callable = None
        self._object_transform_callback = None
        self._ir_layer_notify_callbacks = {}
        error = ctypes.c_void_p()
        main_handle = native().lljit_engine_main_jitdylib(self._handle, ctypes.byref(error))
        if not main_handle:
            self.close()
            _raise_native(error, "failed to get main JITDylib")
        self._main_jit_dylib = JITDylib(main_handle, self)
        self._jitdylibs.append(self._main_jit_dylib)

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def execution_session(self) -> ExecutionSession:
        return self._execution_session

    @property
    def main_jit_dylib(self) -> JITDylib:
        self._require_open()
        return self._main_jit_dylib

    @property
    def process_symbols_jit_dylib(self) -> JITDylib:
        error = ctypes.c_void_p()
        handle = native().lljit_engine_process_symbols_jitdylib(self._require_open(), ctypes.byref(error))
        if not handle:
            _raise_native(error, "failed to get ProcessSymbols JITDylib")
        return self._wrap_jitdylib_handle(handle)

    @property
    def platform_jit_dylib(self) -> JITDylib:
        error = ctypes.c_void_p()
        handle = native().lljit_engine_platform_jitdylib(self._require_open(), ctypes.byref(error))
        if not handle:
            _raise_native(error, "failed to get Platform JITDylib")
        return self._wrap_jitdylib_handle(handle)

    @property
    def data_layout(self) -> DataLayout:
        handle = self._require_open()
        value = native().lljit_engine_data_layout(handle)
        return DataLayout("" if value is None else value.decode("utf-8"))

    @property
    def has_platform_support(self) -> bool:
        return bool(native().lljit_engine_has_platform_support(self._require_open()))

    @property
    def ir_compile_layer(self) -> IRLayer:
        error = ctypes.c_void_p()
        handle = native().lljit_engine_ir_compile_layer(self._require_open(), ctypes.byref(error))
        if not handle:
            _raise_native(error, "failed to get IRCompileLayer")
        return IRLayer(handle, self)

    @property
    def ir_transform_layer(self) -> IRLayer:
        error = ctypes.c_void_p()
        handle = native().lljit_engine_ir_transform_layer(self._require_open(), ctypes.byref(error))
        if not handle:
            _raise_native(error, "failed to get IRTransformLayer")
        return IRLayer(handle, self)

    @property
    def object_transform_layer(self) -> ObjectLayer:
        error = ctypes.c_void_p()
        handle = native().lljit_engine_object_transform_layer(self._require_open(), ctypes.byref(error))
        if not handle:
            _raise_native(error, "failed to get ObjectTransformLayer")
        return ObjectLayer(handle, self)

    @property
    def object_linking_layer(self) -> ObjectLayer:
        error = ctypes.c_void_p()
        handle = native().lljit_engine_object_linking_layer(self._require_open(), ctypes.byref(error))
        if not handle:
            _raise_native(error, "failed to get object linking layer")
        return ObjectLayer(handle, self)

    def _require_open(self) -> ctypes.c_void_p:
        if self._closed or not self._handle:
            raise InvalidStateError("LLJIT engine is closed")
        return self._handle

    def _wrap_jitdylib_handle(self, handle) -> JITDylib:
        jd = JITDylib(handle, self)
        self._jitdylibs.append(jd)
        return jd

    def _mark_jitdylib_removed(self, name: str) -> None:
        for jd in self._jitdylibs:
            if jd.name == name:
                if jd._handle:
                    native().lljit_jitdylib_destroy(jd._handle)
                jd._closed = True
                jd._handle = ctypes.c_void_p()

    def remove_jit_dylib(self, jd: JITDylib) -> None:
        self.execution_session.remove_jit_dylib(jd)

    def remove_jit_dylibs(self, jds) -> None:
        self.execution_session.remove_jit_dylibs(jds)

    def initialize(self, jd: JITDylib | None = None) -> None:
        if jd is None:
            jd = self.main_jit_dylib
        error = ctypes.c_void_p()
        ok = native().lljit_engine_initialize_jitdylib(
            self._require_open(),
            jd._require_open(),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, f"failed to initialize JITDylib: {jd.name}")

    def deinitialize(self, jd: JITDylib | None = None) -> None:
        if jd is None:
            jd = self.main_jit_dylib
        error = ctypes.c_void_p()
        ok = native().lljit_engine_deinitialize_jitdylib(
            self._require_open(),
            jd._require_open(),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, f"failed to deinitialize JITDylib: {jd.name}")

    def create_jit_dylib(self, name: str) -> JITDylib:
        error = ctypes.c_void_p()
        handle = native().lljit_engine_create_jitdylib_handle(
            self._require_open(),
            _as_bytes(name, name="name"),
            ctypes.byref(error),
        )
        if not handle:
            _raise_native(error, f"failed to create JITDylib: {name}")
        return self._wrap_jitdylib_handle(handle)

    def get_jit_dylib_by_name(self, name: str) -> JITDylib | None:
        error = ctypes.c_void_p()
        handle = native().lljit_engine_get_jitdylib_handle(
            self._require_open(),
            _as_bytes(name, name="name"),
            ctypes.byref(error),
        )
        if not handle:
            _take_error(error)
            return None
        return self._wrap_jitdylib_handle(handle)

    def load_platform_dynamic_library(self, path: str) -> JITDylib:
        error = ctypes.c_void_p()
        handle = native().lljit_engine_load_platform_dynamic_library(
            self._require_open(),
            _as_bytes(path, name="path"),
            ctypes.byref(error),
        )
        if not handle:
            _raise_native(error, f"failed to load platform dynamic library: {path}")
        return self._wrap_jitdylib_handle(handle)

    def add_ir_module(
        self,
        jd: JITDylib,
        module: ThreadSafeModule,
        tracker: ResourceTracker | None = None,
    ) -> ResourceTracker:
        self._require_open()
        jd._require_open()
        module._require_unconsumed()
        if tracker is None:
            tracker = jd.create_resource_tracker()
        error = ctypes.c_void_p()
        ok = native().lljit_jitdylib_add_thread_safe_module(
            jd._handle,
            module._handle,
            tracker._handle,
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to add ThreadSafeModule")
        return tracker

    def define_ir_materialization_unit(
        self,
        jd: JITDylib,
        module: ThreadSafeModule,
        tracker: ResourceTracker | None = None,
    ) -> ResourceTracker:
        self._require_open()
        jd._require_open()
        return jd.define_ir_materialization_unit(module, tracker)

    def define_object_materialization_unit(
        self,
        jd: JITDylib,
        object: bytes | str,
        *,
        object_name: str | None = None,
        tracker: ResourceTracker | None = None,
    ) -> ResourceTracker:
        self._require_open()
        jd._require_open()
        return jd.define_object_materialization_unit(object, object_name=object_name, tracker=tracker)

    def add_object_file(
        self,
        jd: JITDylib,
        object: bytes | str,
        tracker: ResourceTracker | None = None,
    ) -> ResourceTracker:
        self._require_open()
        jd._require_open()
        if tracker is None:
            tracker = jd.create_resource_tracker()
        error = ctypes.c_void_p()
        if isinstance(object, bytes):
            ok = native().lljit_jitdylib_add_object(
                jd._handle,
                b"<lljit-object>",
                object,
                len(object),
                tracker._require_open(),
                ctypes.byref(error),
            )
        else:
            ok = native().lljit_jitdylib_add_object_file(
                jd._handle,
                _as_bytes(object, name="object"),
                tracker._require_open(),
                ctypes.byref(error),
            )
        if not ok:
            _raise_native(error, "failed to add object file")
        return tracker

    def link_static_library(self, jd: JITDylib, archive: bytes | str, *, archive_name: str | None = None) -> None:
        self._require_open()
        jd._require_open()
        error = ctypes.c_void_p()
        if isinstance(archive, bytes):
            ok = native().lljit_jitdylib_link_static_library(
                jd._handle,
                _as_optional_bytes(archive_name, name="archive_name"),
                archive,
                len(archive),
                ctypes.byref(error),
            )
        else:
            ok = native().lljit_jitdylib_link_static_library_file(
                jd._handle,
                _as_bytes(archive, name="archive"),
                ctypes.byref(error),
            )
        if not ok:
            _raise_native(error, "failed to link static library")

    def set_object_transform(self, transform) -> None:
        self._require_open()
        error = ctypes.c_void_p()
        if transform is None:
            ok = native().lljit_engine_set_object_transform(
                self._handle,
                ObjectTransformCallback(),
                None,
                ctypes.byref(error),
            )
            if not ok:
                _raise_native(error, "failed to clear object transform")
            self._object_transform_callable = None
            self._object_transform_callback = None
            return

        def _callback(buffer_name, data, size, output, _user_data) -> int:
            try:
                name = _decode_native_string(buffer_name)
                payload = ctypes.string_at(data, int(size))
                transformed = transform(name, payload)
                if transformed is not None:
                    transformed_bytes = _as_bytes(transformed, name="object_transform_result")
                    native().lljit_transform_output_set_bytes(output, transformed_bytes, len(transformed_bytes))
                return 1
            except Exception as exc:
                message = str(exc) or exc.__class__.__name__
                native().lljit_transform_output_set_error(output, _as_bytes(message, name="error"))
                return 0

        callback = ObjectTransformCallback(_callback)
        ok = native().lljit_engine_set_object_transform(
            self._handle,
            callback,
            None,
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to set object transform")
        self._object_transform_callable = transform
        self._object_transform_callback = callback

    def set_ir_transform(self, transform) -> None:
        self._require_open()
        error = ctypes.c_void_p()
        if transform is None:
            ok = native().lljit_engine_set_ir_transform(
                self._handle,
                IRTransformCallback(),
                None,
                ctypes.byref(error),
            )
            if not ok:
                _raise_native(error, "failed to clear IR transform")
            self._ir_transform_callable = None
            self._ir_transform_callback = None
            return

        def _callback(module_name, data, size, output, _user_data) -> int:
            try:
                name = _decode_native_string(module_name)
                payload = ctypes.string_at(data, int(size))
                transformed = transform(name, payload)
                if transformed is not None:
                    transformed_bytes = _as_bytes(transformed, name="ir_transform_result")
                    native().lljit_transform_output_set_bytes(output, transformed_bytes, len(transformed_bytes))
                return 1
            except Exception as exc:
                message = str(exc) or exc.__class__.__name__
                native().lljit_transform_output_set_error(output, _as_bytes(message, name="error"))
                return 0

        callback = IRTransformCallback(_callback)
        ok = native().lljit_engine_set_ir_transform(
            self._handle,
            callback,
            None,
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to set IR transform")
        self._ir_transform_callable = transform
        self._ir_transform_callback = callback

    def lookup(self, jd_or_order, symbol: str, *, mangle: bool = True) -> JITEvaluatedSymbol:
        if isinstance(jd_or_order, JITDylib):
            result = native().lljit_jitdylib_lookup_symbol(
                jd_or_order._require_open(),
                _as_bytes(symbol, name="symbol"),
                int(bool(mangle)),
            )
        else:
            order = self._normalize_search_order(jd_or_order)
            handles = self._search_order_handles(order)
            result = native().lljit_engine_lookup_symbol_in_order(
                self._require_open(),
                handles,
                len(order),
                _as_bytes(symbol, name="symbol"),
                int(bool(mangle)),
            )
        return _symbol_from_native_result(result, symbol)

    def lookup_many(
        self,
        jd_or_order,
        symbols: list[str],
        *,
        mangle: bool = True,
        weakly_referenced: bool = False,
    ) -> dict[str, JITEvaluatedSymbol]:
        order = [jd_or_order] if isinstance(jd_or_order, JITDylib) else self._normalize_search_order(jd_or_order)
        handles = self._search_order_handles(order)
        if not symbols:
            raise ValueError("symbol list is empty")
        symbol_bytes = [_as_bytes(symbol, name="symbol") for symbol in symbols]
        symbol_array = (ctypes.c_char_p * len(symbol_bytes))(*symbol_bytes)
        result = native().lljit_engine_lookup_symbols_in_order(
            self._require_open(),
            handles,
            len(order),
            symbol_array,
            len(symbol_bytes),
            int(bool(mangle)),
            int(bool(weakly_referenced)),
        )
        if not result.ok:
            message, kind = take_error(result.error)
            raise exception_type_for_error_kind(kind, SymbolNotFoundError)(message or "failed to look up symbols")
        raw = _take_string_result(result, "failed to look up symbols")
        payload = json.loads(raw)
        return {
            symbol: JITEvaluatedSymbol(
                address=int(entry["address"]),
                flags=JITSymbolFlags.from_raw(int(entry["flags"]), int(entry["target_flags"])),
            )
            for symbol, entry in payload.items()
        }

    def lookup_many_ex(
        self,
        jd_or_order,
        symbols,
        *,
        mangle: bool = True,
        lookup_kind: str = LookupKind.STATIC,
        required_state: str = SymbolState.READY,
        default_jitdylib_flags: str = JITDylibLookupFlags.MATCH_EXPORTED_SYMBOLS_ONLY,
        default_symbol_flags: str = SymbolLookupFlags.REQUIRED,
    ) -> dict[str, JITEvaluatedSymbol]:
        order, order_flags = self._normalize_flagged_search_order(jd_or_order, default_jitdylib_flags)
        symbol_names, symbol_flags = self._normalize_flagged_symbols(symbols, default_symbol_flags)
        handles = self._search_order_handles(order)
        symbol_bytes = [_as_bytes(symbol, name="symbol") for symbol in symbol_names]
        symbol_array = (ctypes.c_char_p * len(symbol_bytes))(*symbol_bytes)
        order_flag_array = (ctypes.c_int * len(order_flags))(*order_flags)
        symbol_flag_array = (ctypes.c_int * len(symbol_flags))(*symbol_flags)
        result = native().lljit_engine_lookup_symbols_ex(
            self._require_open(),
            handles,
            order_flag_array,
            len(order),
            symbol_array,
            symbol_flag_array,
            len(symbol_bytes),
            int(bool(mangle)),
            self._lookup_kind_value(lookup_kind),
            self._symbol_state_value(required_state),
        )
        if not result.ok:
            message, kind = take_error(result.error)
            raise exception_type_for_error_kind(kind, SymbolNotFoundError)(message or "failed to look up symbols")
        raw = _take_string_result(result, "failed to look up symbols")
        payload = json.loads(raw)
        return {
            symbol: JITEvaluatedSymbol(
                address=int(entry["address"]),
                flags=JITSymbolFlags.from_raw(int(entry["flags"]), int(entry["target_flags"])),
            )
            for symbol, entry in payload.items()
        }

    def lookup_flags(
        self,
        jd_or_order,
        symbols,
        *,
        mangle: bool = True,
        lookup_kind: str = LookupKind.STATIC,
        default_jitdylib_flags: str = JITDylibLookupFlags.MATCH_EXPORTED_SYMBOLS_ONLY,
        default_symbol_flags: str = SymbolLookupFlags.REQUIRED,
    ) -> dict[str, JITSymbolFlags]:
        order, order_flags = self._normalize_flagged_search_order(jd_or_order, default_jitdylib_flags)
        symbol_names, symbol_flags = self._normalize_flagged_symbols(symbols, default_symbol_flags)
        handles = self._search_order_handles(order)
        symbol_bytes = [_as_bytes(symbol, name="symbol") for symbol in symbol_names]
        symbol_array = (ctypes.c_char_p * len(symbol_bytes))(*symbol_bytes)
        order_flag_array = (ctypes.c_int * len(order_flags))(*order_flags)
        symbol_flag_array = (ctypes.c_int * len(symbol_flags))(*symbol_flags)
        result = native().lljit_engine_lookup_flags_ex(
            self._require_open(),
            handles,
            order_flag_array,
            len(order),
            symbol_array,
            symbol_flag_array,
            len(symbol_bytes),
            int(bool(mangle)),
            self._lookup_kind_value(lookup_kind),
        )
        if not result.ok:
            message, kind = take_error(result.error)
            raise exception_type_for_error_kind(kind, SymbolNotFoundError)(message or "failed to look up symbol flags")
        raw = _take_string_result(result, "failed to look up symbol flags")
        payload = json.loads(raw)
        return {
            symbol: JITSymbolFlags.from_raw(int(entry["flags"]), int(entry["target_flags"]))
            for symbol, entry in payload.items()
        }

    def _normalize_search_order(self, jd_or_order) -> list[JITDylib]:
        try:
            order = list(jd_or_order)
        except TypeError as exc:
            raise TypeError("lookup target must be a JITDylib or an iterable of JITDylib instances") from exc
        if not order:
            raise ValueError("lookup search order is empty")
        for jd in order:
            if not isinstance(jd, JITDylib):
                raise TypeError("lookup search order entries must be JITDylib instances")
        return order

    def _normalize_flagged_search_order(self, jd_or_order, default_flags: str) -> tuple[list[JITDylib], list[int]]:
        if isinstance(jd_or_order, JITDylib):
            raw_order = [jd_or_order]
        else:
            raw_order = list(jd_or_order)
        if not raw_order:
            raise ValueError("lookup search order is empty")
        order: list[JITDylib] = []
        flags: list[int] = []
        for entry in raw_order:
            if isinstance(entry, tuple):
                if len(entry) != 2:
                    raise ValueError("search-order tuple entries must be (JITDylib, flags)")
                jd, entry_flags = entry
            else:
                jd, entry_flags = entry, default_flags
            if not isinstance(jd, JITDylib):
                raise TypeError("lookup search order must contain JITDylib objects or (JITDylib, flags) tuples")
            order.append(jd)
            flags.append(self._jitdylib_lookup_flags_value(entry_flags))
        return order, flags

    def _normalize_flagged_symbols(self, symbols, default_flags: str) -> tuple[list[str], list[int]]:
        raw_symbols = list(symbols)
        if not raw_symbols:
            raise ValueError("symbol list is empty")
        names: list[str] = []
        flags: list[int] = []
        for entry in raw_symbols:
            if isinstance(entry, tuple):
                if len(entry) != 2:
                    raise ValueError("symbol tuple entries must be (name, flags)")
                name, entry_flags = entry
            else:
                name, entry_flags = entry, default_flags
            if not isinstance(name, str):
                raise TypeError("symbol names must be strings")
            names.append(name)
            flags.append(self._symbol_lookup_flags_value(entry_flags))
        return names, flags

    def _lookup_kind_value(self, lookup_kind: str) -> int:
        try:
            return _LOOKUP_KIND[lookup_kind]
        except KeyError:
            raise ValueError(f"unknown lookup kind: {lookup_kind}") from None

    def _symbol_state_value(self, state: str) -> int:
        try:
            return _SYMBOL_STATE[state]
        except KeyError:
            raise ValueError(f"unknown symbol state: {state}") from None

    def _symbol_lookup_flags_value(self, flags: str) -> int:
        try:
            return _SYMBOL_LOOKUP_FLAGS[flags]
        except KeyError:
            raise ValueError(f"unknown symbol lookup flags: {flags}") from None

    def _jitdylib_lookup_flags_value(self, flags: str) -> int:
        try:
            return _JITDYLIB_LOOKUP_FLAGS[flags]
        except KeyError:
            raise ValueError(f"unknown JITDylib lookup flags: {flags}") from None

    def _search_order_handles(self, order: list[JITDylib]):
        handles = (ctypes.c_void_p * len(order))()
        for index, jd in enumerate(order):
            handles[index] = jd._require_open()
        return handles

    def _add_symbol(self, jd: JITDylib, name: str, address: int) -> None:
        error = ctypes.c_void_p()
        ok = native().lljit_engine_add_symbol_to_jitdylib(
            self._require_open(),
            _as_bytes(jd.name, name="jitdylib"),
            _as_bytes(name, name="name"),
            int(address),
            1,
            0,
            1,
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, f"failed to add symbol: {name}")

    def close(self) -> None:
        if self._closed:
            return
        for manager in self._resource_managers:
            manager.close()
        self._resource_managers.clear()
        self._execution_session.close()
        for tracker in self._trackers:
            tracker.close()
        self._trackers.clear()
        for jd in self._jitdylibs:
            jd._closed = True
            if jd._handle:
                native().lljit_jitdylib_destroy(jd._handle)
                jd._handle = ctypes.c_void_p()
        self._jitdylibs.clear()
        self._ir_layer_notify_callbacks.clear()
        if self._handle:
            native().lljit_engine_destroy(self._handle)
            self._handle = ctypes.c_void_p()
        self._closed = True

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass


class LLJITBuilder:
    """Builder for low-level ORC LLJIT wrappers."""

    def __init__(self) -> None:
        self._target_triple: str | None = None
        self._cpu: str | None = None
        self._features: str | None = None
        self._opt_level: int | None = None
        self._use_jitlink: bool | None = None
        self._process_symbols: bool = False
        self._num_compile_threads: int | None = None
        self._support_concurrent_compilation: bool | None = None
        self._jtmb: JITTargetMachineBuilder | None = None
        self._object_cache = None
        self._ir_transform = None
        self._object_transform = None

    def set_target_triple(self, triple: str) -> None:
        self._target_triple = triple

    def set_cpu(self, cpu: str) -> None:
        self._cpu = cpu

    def set_features(self, features: str) -> None:
        self._features = features

    def set_codegen_opt_level(self, opt_level: int) -> None:
        self._opt_level = int(opt_level)

    def set_jit_link_enabled(self, enabled: bool) -> None:
        self._use_jitlink = enabled

    def set_link_process_symbols_by_default(self, enabled: bool) -> None:
        self._process_symbols = bool(enabled)

    def set_num_compile_threads(self, count: int) -> None:
        count = int(count)
        if count < 0:
            raise ValueError("compile thread count must be non-negative")
        self._num_compile_threads = count

    def set_support_concurrent_compilation(self, enabled: bool | None) -> None:
        self._support_concurrent_compilation = None if enabled is None else bool(enabled)

    def set_jit_target_machine_builder(self, jtmb: "JITTargetMachineBuilder") -> None:
        self._jtmb = jtmb

    def set_object_cache(self, cache) -> None:
        self._object_cache = cache

    def set_ir_transform(self, transform) -> None:
        self._ir_transform = transform

    def set_object_transform(self, transform) -> None:
        self._object_transform = transform

    def _object_cache_callbacks(self):
        cache = self._object_cache
        if cache is None:
            return None

        def _get(module_name, ir, ir_size, output, _user_data) -> int:
            try:
                get_object = getattr(cache, "get_object", None)
                if get_object is None:
                    return 1
                name = _decode_native_string(module_name)
                module_ir = ctypes.string_at(ir, int(ir_size)) if ir else b""
                cached = get_object(name, module_ir)
                if cached is not None:
                    cached_bytes = _as_bytes(cached, name="object_cache_result")
                    native().lljit_transform_output_set_bytes(output, cached_bytes, len(cached_bytes))
                return 1
            except Exception as exc:
                message = str(exc) or exc.__class__.__name__
                native().lljit_transform_output_set_error(output, _as_bytes(message, name="error"))
                return 0

        def _notify(module_name, ir, ir_size, object_data, object_size, output, _user_data) -> int:
            try:
                notify = getattr(cache, "notify_object_compiled", None)
                if notify is None:
                    return 1
                name = _decode_native_string(module_name)
                module_ir = ctypes.string_at(ir, int(ir_size)) if ir else b""
                object_bytes = ctypes.string_at(object_data, int(object_size)) if object_data else b""
                notify(name, module_ir, object_bytes)
                return 1
            except Exception as exc:
                message = str(exc) or exc.__class__.__name__
                native().lljit_transform_output_set_error(output, _as_bytes(message, name="error"))
                return 0

        return ObjectCacheGetCallback(_get), ObjectCacheNotifyCallback(_notify)

    def create(self) -> LLJIT:
        native_options = EngineOptions(
            _as_optional_bytes(self._target_triple, name="target_triple"),
            _as_optional_bytes(self._cpu, name="cpu"),
            _as_optional_bytes(self._features, name="features"),
            -1 if self._opt_level is None else int(self._opt_level),
            -1 if self._use_jitlink is None else int(bool(self._use_jitlink)),
            int(bool(self._process_symbols)),
            -1 if self._num_compile_threads is None else int(self._num_compile_threads),
            -1 if self._support_concurrent_compilation is None else int(bool(self._support_concurrent_compilation)),
        )
        error = ctypes.c_void_p()
        object_cache_callbacks = self._object_cache_callbacks()
        if object_cache_callbacks is not None:
            get_callback, notify_callback = object_cache_callbacks
            handle = native().lljit_engine_create_with_object_cache(
                ctypes.byref(native_options),
                self._jtmb._require_open() if self._jtmb is not None else None,
                get_callback,
                notify_callback,
                None,
                ctypes.byref(error),
            )
        elif self._jtmb is None:
            handle = native().lljit_engine_create_with_options(ctypes.byref(native_options), ctypes.byref(error))
        else:
            handle = native().lljit_engine_create_with_jtmb(
                ctypes.byref(native_options),
                self._jtmb._require_open(),
                ctypes.byref(error),
            )
        if not handle:
            _raise_native(error, "failed to create LLJIT engine")
        jit = LLJIT(handle)
        if object_cache_callbacks is not None:
            jit._object_cache = self._object_cache
            jit._object_cache_get_callback = object_cache_callbacks[0]
            jit._object_cache_notify_callback = object_cache_callbacks[1]
        if self._ir_transform is not None:
            jit.set_ir_transform(self._ir_transform)
        if self._object_transform is not None:
            jit.set_object_transform(self._object_transform)
        return jit


class JITTargetMachineBuilder:
    """Native ``llvm::orc::JITTargetMachineBuilder`` handle."""

    def __init__(self, target_triple: str | None = None) -> None:
        error = ctypes.c_void_p()
        if target_triple is None:
            handle = native().lljit_jtmb_detect_host(ctypes.byref(error))
            fallback = "failed to detect host JITTargetMachineBuilder"
        else:
            handle = native().lljit_jtmb_create_for_triple(
                _as_bytes(target_triple, name="target_triple"),
                ctypes.byref(error),
            )
            fallback = f"failed to create JITTargetMachineBuilder for {target_triple}"
        if not handle:
            _raise_native(error, fallback)
        self._handle = ctypes.c_void_p(handle)
        self._closed = False

    @classmethod
    def detect_host(cls) -> "JITTargetMachineBuilder":
        return cls()

    @classmethod
    def for_triple(cls, triple: str) -> "JITTargetMachineBuilder":
        return cls(triple)

    @property
    def closed(self) -> bool:
        return self._closed or not self._handle

    @property
    def target_triple(self) -> str:
        value = native().lljit_jtmb_target_triple(self._require_open())
        return "" if value is None else value.decode("utf-8")

    @property
    def cpu(self) -> str:
        value = native().lljit_jtmb_cpu(self._require_open())
        return "" if value is None else value.decode("utf-8")

    @property
    def features(self) -> str:
        value = native().lljit_jtmb_features(self._require_open())
        return "" if value is None else value.decode("utf-8")

    @property
    def relocation_model(self) -> str | None:
        value = native().lljit_jtmb_relocation_model(self._require_open())
        text = "" if value is None else value.decode("utf-8")
        return text or None

    @property
    def code_model(self) -> str | None:
        value = native().lljit_jtmb_code_model(self._require_open())
        text = "" if value is None else value.decode("utf-8")
        return text or None

    @property
    def target_options(self) -> TargetOptions:
        value = native().lljit_jtmb_target_options(self._require_open())
        return TargetOptions._from_native(value)

    @property
    def default_data_layout(self) -> DataLayout:
        result = native().lljit_jtmb_default_data_layout(self._require_open())
        return DataLayout(_take_string_result(result, "failed to get default target data layout"))

    def _require_open(self) -> ctypes.c_void_p:
        if self.closed:
            raise InvalidStateError("JITTargetMachineBuilder is closed")
        return self._handle

    def set_cpu(self, cpu: str) -> "JITTargetMachineBuilder":
        error = ctypes.c_void_p()
        ok = native().lljit_jtmb_set_cpu(self._require_open(), _as_bytes(cpu, name="cpu"), ctypes.byref(error))
        if not ok:
            _raise_native(error, "failed to set JITTargetMachineBuilder CPU")
        return self

    def set_features(self, features: str) -> "JITTargetMachineBuilder":
        error = ctypes.c_void_p()
        ok = native().lljit_jtmb_set_features(
            self._require_open(),
            _as_bytes(features, name="features"),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to set JITTargetMachineBuilder features")
        return self

    def add_features(self, features: list[str]) -> "JITTargetMachineBuilder":
        if not features:
            raise ValueError("feature list is empty")
        feature_bytes = [_as_bytes(feature, name="feature") for feature in features]
        feature_array = (ctypes.c_char_p * len(feature_bytes))(*feature_bytes)
        error = ctypes.c_void_p()
        ok = native().lljit_jtmb_add_features(
            self._require_open(),
            feature_array,
            len(feature_bytes),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to add JITTargetMachineBuilder features")
        return self

    def set_codegen_opt_level(self, opt_level: int) -> "JITTargetMachineBuilder":
        error = ctypes.c_void_p()
        ok = native().lljit_jtmb_set_codegen_opt_level(self._require_open(), int(opt_level), ctypes.byref(error))
        if not ok:
            _raise_native(error, "failed to set JITTargetMachineBuilder codegen opt level")
        return self

    def set_relocation_model(self, model: str | None) -> "JITTargetMachineBuilder":
        error = ctypes.c_void_p()
        ok = native().lljit_jtmb_set_relocation_model(
            self._require_open(),
            _as_optional_bytes(model, name="model"),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to set JITTargetMachineBuilder relocation model")
        return self

    def set_code_model(self, model: str | None) -> "JITTargetMachineBuilder":
        error = ctypes.c_void_p()
        ok = native().lljit_jtmb_set_code_model(
            self._require_open(),
            _as_optional_bytes(model, name="model"),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to set JITTargetMachineBuilder code model")
        return self

    def set_target_options(self, options: TargetOptions) -> "JITTargetMachineBuilder":
        native_options = options._to_native()
        error = ctypes.c_void_p()
        ok = native().lljit_jtmb_set_target_options(
            self._require_open(),
            ctypes.byref(native_options),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to set JITTargetMachineBuilder target options")
        return self

    def create_target_machine(self) -> None:
        error = ctypes.c_void_p()
        ok = native().lljit_jtmb_create_target_machine(self._require_open(), ctypes.byref(error))
        if not ok:
            _raise_native(error, "failed to create TargetMachine")

    def close(self) -> None:
        if self._closed:
            return
        if self._handle:
            native().lljit_jtmb_destroy(self._handle)
            self._handle = ctypes.c_void_p()
        self._closed = True

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass


class MangleAndInterner:
    """Native ``llvm::orc::MangleAndInterner`` handle."""

    def __init__(self, session: ExecutionSession, data_layout: str | DataLayout) -> None:
        self._session = session
        self._closed = False
        error = ctypes.c_void_p()
        handle = native().lljit_mangle_and_interner_create(
            session._require_open(),
            _as_bytes(str(data_layout), name="data_layout"),
            ctypes.byref(error),
        )
        if not handle:
            _raise_native(error, "failed to create MangleAndInterner")
        self._handle = ctypes.c_void_p(handle)

    @classmethod
    def for_lljit(cls, jit: LLJIT) -> "MangleAndInterner":
        return cls(jit.execution_session, jit.data_layout)

    @property
    def closed(self) -> bool:
        return self._closed or self._session.closed or not self._handle

    def _require_open(self) -> ctypes.c_void_p:
        if self.closed:
            raise InvalidStateError("MangleAndInterner is closed")
        return self._handle

    def mangle(self, symbol: str) -> str:
        result = native().lljit_mangle_and_interner_mangle(
            self._require_open(),
            _as_bytes(symbol, name="symbol"),
        )
        return _take_string_result(result, f"failed to mangle symbol: {symbol}")

    def __call__(self, symbol: str) -> str:
        return self.mangle(symbol)

    def close(self) -> None:
        if self._closed:
            return
        if self._handle:
            native().lljit_mangle_and_interner_destroy(self._handle)
            self._handle = ctypes.c_void_p()
        self._closed = True

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass


class LocalCXXRuntimeOverrides:
    """Native ``llvm::orc::LocalCXXRuntimeOverrides`` handle."""

    def __init__(self) -> None:
        handle = native().lljit_cxx_runtime_overrides_create()
        if not handle:
            raise LLVMError("failed to create LocalCXXRuntimeOverrides")
        self._handle = ctypes.c_void_p(handle)
        self._closed = False
        self._owned_manglers: list[MangleAndInterner] = []

    @property
    def closed(self) -> bool:
        return self._closed or not self._handle

    def _require_open(self) -> ctypes.c_void_p:
        if self.closed:
            raise InvalidStateError("LocalCXXRuntimeOverrides is closed")
        return self._handle

    def enable(self, jd: JITDylib, mangler: MangleAndInterner | None = None) -> None:
        if mangler is None:
            mangler = MangleAndInterner.for_lljit(jd._owner)
            self._owned_manglers.append(mangler)
        error = ctypes.c_void_p()
        ok = native().lljit_cxx_runtime_overrides_enable(
            self._require_open(),
            jd._require_open(),
            mangler._require_open(),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, f"failed to enable C++ runtime overrides for JITDylib: {jd.name}")

    def run_destructors(self) -> None:
        error = ctypes.c_void_p()
        ok = native().lljit_cxx_runtime_overrides_run_destructors(
            self._require_open(),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to run C++ runtime override destructors")

    def close(self) -> None:
        if self._closed:
            return
        if self._handle:
            native().lljit_cxx_runtime_overrides_destroy(self._handle)
            self._handle = ctypes.c_void_p()
        for mangler in self._owned_manglers:
            mangler.close()
        self._owned_manglers.clear()
        self._closed = True

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass


class CtorDtorRunner:
    """Native ``llvm::orc::CtorDtorRunner`` handle."""

    def __init__(self, jd: JITDylib) -> None:
        error = ctypes.c_void_p()
        handle = native().lljit_ctor_dtor_runner_create(
            jd._require_open(),
            ctypes.byref(error),
        )
        if not handle:
            _raise_native(error, f"failed to create CtorDtorRunner for JITDylib: {jd.name}")
        self._handle = ctypes.c_void_p(handle)
        self._jitdylib = jd
        self._closed = False

    @property
    def closed(self) -> bool:
        return self._closed or not self._handle

    def _require_open(self) -> ctypes.c_void_p:
        if self.closed:
            raise InvalidStateError("CtorDtorRunner is closed")
        self._jitdylib._require_open()
        return self._handle

    def add_constructors(self, module: ThreadSafeModule) -> None:
        error = ctypes.c_void_p()
        ok = native().lljit_ctor_dtor_runner_add_constructors(
            self._require_open(),
            module._require_unconsumed(),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to add module constructors to CtorDtorRunner")

    def add_destructors(self, module: ThreadSafeModule) -> None:
        error = ctypes.c_void_p()
        ok = native().lljit_ctor_dtor_runner_add_destructors(
            self._require_open(),
            module._require_unconsumed(),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to add module destructors to CtorDtorRunner")

    def run(self) -> None:
        error = ctypes.c_void_p()
        ok = native().lljit_ctor_dtor_runner_run(
            self._require_open(),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to run CtorDtorRunner")

    def close(self) -> None:
        if self._closed:
            return
        if self._handle:
            native().lljit_ctor_dtor_runner_destroy(self._handle)
            self._handle = ctypes.c_void_p()
        self._closed = True

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass


class DefinitionGenerator:
    """Base class for definition generators."""

    def __init__(self) -> None:
        self._handle = ctypes.c_void_p()
        self._attached_jitdylib: JITDylib | None = None
        self._closed = False

    @property
    def closed(self) -> bool:
        if self._closed or not self._handle:
            return True
        return bool(native().lljit_definition_generator_is_closed(self._handle))

    def _require_open(self) -> ctypes.c_void_p:
        if self.closed:
            raise InvalidStateError("DefinitionGenerator is closed")
        return self._handle

    def attach(self, jd: JITDylib) -> None:
        del jd
        raise NotImplementedError

    def remove(self) -> None:
        if self.closed:
            raise InvalidStateError("DefinitionGenerator is closed")
        error = ctypes.c_void_p()
        handle = self._handle
        ok = native().lljit_definition_generator_remove(handle, ctypes.byref(error))
        if not ok:
            _raise_native(error, "failed to remove DefinitionGenerator")
        native().lljit_definition_generator_destroy(handle)
        self._closed = True
        self._handle = ctypes.c_void_p()
        self._attached_jitdylib = None
        if hasattr(self, "_predicate_callback"):
            self._predicate_callback = None

    def close(self) -> None:
        if self._handle:
            native().lljit_definition_generator_destroy(self._handle)
            self._handle = ctypes.c_void_p()
        self._closed = True
        self._attached_jitdylib = None
        if hasattr(self, "_predicate_callback"):
            self._predicate_callback = None

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass


class DynamicLibrarySearchGenerator(DefinitionGenerator):
    """Dynamic-library search generator wrapper."""

    def __init__(self, path: str | None = None, *, global_prefix: str | None = None, predicate=None) -> None:
        super().__init__()
        self.path = path
        self.global_prefix = global_prefix
        self.predicate = predicate
        self._predicate_callback = None

    def attach(self, jd: JITDylib) -> None:
        if self._handle:
            raise InvalidStateError("DefinitionGenerator is already attached")
        predicate_callback = DynamicLibrarySymbolPredicateCallback()
        if self.predicate is not None:
            def _predicate(symbol_name, _user_data) -> int:
                try:
                    return 1 if self.predicate(_decode_native_string(symbol_name)) else 0
                except Exception:
                    return 0

            predicate_callback = DynamicLibrarySymbolPredicateCallback(_predicate)
        error = ctypes.c_void_p()
        if self.path is None:
            handle = native().lljit_jitdylib_add_process_symbols_generator(
                jd._require_open(),
                _as_optional_bytes(self.global_prefix, name="global_prefix"),
                predicate_callback,
                None,
                ctypes.byref(error),
            )
            fallback = "failed to add current-process generator"
        else:
            handle = native().lljit_jitdylib_add_dynamic_library_generator(
                jd._require_open(),
                _as_bytes(self.path, name="path"),
                _as_optional_bytes(self.global_prefix, name="global_prefix"),
                predicate_callback,
                None,
                ctypes.byref(error),
            )
            fallback = f"failed to add dynamic library generator: {self.path}"
        if not handle:
            _raise_native(error, fallback)
        self._handle = ctypes.c_void_p(handle)
        self._attached_jitdylib = jd
        self._predicate_callback = predicate_callback
        self._closed = False


def generator_for_current_process(
    *,
    global_prefix: str | None = None,
    predicate=None,
) -> DynamicLibrarySearchGenerator:
    return DynamicLibrarySearchGenerator(None, global_prefix=global_prefix, predicate=predicate)


def generator_for_dynamic_library(
    path: str,
    *,
    global_prefix: str | None = None,
    predicate=None,
) -> DynamicLibrarySearchGenerator:
    return DynamicLibrarySearchGenerator(path, global_prefix=global_prefix, predicate=predicate)


__all__ = [
    "DataLayout",
    "CtorDtorRunner",
    "DefinitionGenerator",
    "DynamicLibrarySearchGenerator",
    "ExecutionSession",
    "IRCompiler",
    "IRLayer",
    "IRManglingOptions",
    "JITDylib",
    "JITDylibLookupFlags",
    "JITEvaluatedSymbol",
    "JITSymbolFlags",
    "JITTargetMachineBuilder",
    "LLJIT",
    "LLJITBuilder",
    "LocalCXXRuntimeOverrides",
    "LookupKind",
    "MangleAndInterner",
    "MCTargetOptions",
    "ObjectLayer",
    "ObjectLinkingLayerPlugin",
    "ResourceManager",
    "ResourceTracker",
    "SymbolLookupFlags",
    "SymbolState",
    "TargetOptions",
    "ThreadSafeContext",
    "ThreadSafeModule",
    "generator_for_current_process",
    "generator_for_dynamic_library",
    "parse_bitcode",
    "parse_ir",
]
