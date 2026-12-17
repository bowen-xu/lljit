"""ORC ctypes helpers and value conversions."""

from __future__ import annotations

import ctypes
import json
from dataclasses import dataclass, field

from .._loader import (
    AbsoluteDiscardCallback,
    AbsoluteMaterializationCallback,
    DefinitionGeneratorCallback,
    DynamicLibrarySymbolPredicateCallback,
    EngineOptions,
    ErrorReporterCallback,
    IRLayerNotifyCompiledCallback,
    IRTransformCallback,
    LazyCallThroughNotifyResolvedCallback,
    NativeIRManglingOptions,
    NativeMCTargetOptions,
    NativeTargetOptions,
    NotifyCreatedCallback,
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

_PLATFORM_SETUP = {
    "default": -1,
    "inactive": 0,
    "generic": 1,
}

_COMPILE_FUNCTION_CREATOR = {
    "simple": 0,
    "concurrent": 1,
    "default": 2,
}

_PROCESS_SYMBOLS_JITDYLIB_SETUP = {
    "disabled": 0,
    "default": 1,
}

_LAZY_PARTITION_FUNCTION = {
    "default": 0,
    "compile-requested": 1,
    "compile-whole-module": 2,
}

_SYMBOL_STATE = {
    SymbolState.NEVER_SEARCHED: 1,
    SymbolState.MATERIALIZING: 2,
    SymbolState.RESOLVED: 3,
    SymbolState.EMITTED: 4,
    SymbolState.READY: 5,
}

def _symbol_lookup_flags_value(flags: str) -> int:
    try:
        return _SYMBOL_LOOKUP_FLAGS[flags]
    except KeyError:
        raise ValueError(f"unknown symbol lookup flags: {flags}") from None

def _jitdylib_lookup_flags_value(flags: str) -> int:
    try:
        return _JITDYLIB_LOOKUP_FLAGS[flags]
    except KeyError:
        raise ValueError(f"unknown JITDylib lookup flags: {flags}") from None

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

_EMIT_DWARF_UNWIND = {"always": 0, "no-compact-unwind": 1, "default": 2, "dwarf-only": 3}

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
    return flags.to_raw()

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
