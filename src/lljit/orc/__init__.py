"""Low-level ORC-shaped API backed by native opaque handles."""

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


class MaterializationResponsibility:
    """Callback-scoped wrapper for a delegated ORC materialization responsibility."""

    def __init__(
        self,
        handle,
        symbols: tuple[str, ...],
        requested_symbols: tuple[str, ...],
        initializer_symbol: str | None,
        symbol_flags: dict[str, JITSymbolFlags],
        requested_symbol_flags: dict[str, JITSymbolFlags],
        jitdylib: "JITDylib",
    ) -> None:
        self._handle = handle
        self.symbols = symbols
        self.requested_symbols = requested_symbols
        self.initializer_symbol = initializer_symbol
        self.symbol_flags = dict(symbol_flags)
        self.requested_symbol_flags = dict(requested_symbol_flags)
        self._jitdylib = jitdylib
        self._closed = False

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    def _require_open(self):
        if self._closed or not self._handle:
            raise InvalidStateError("MaterializationResponsibility is closed")
        if native().lljit_materialization_responsibility_is_closed(self._handle):
            self._closed = True
            raise InvalidStateError("MaterializationResponsibility is closed")
        return self._handle

    @property
    def closed(self) -> bool:
        """Return whether this delegated responsibility has been closed."""

        if self._closed or not self._handle:
            return True
        if native().lljit_materialization_responsibility_is_closed(self._handle):
            self._closed = True
        return self._closed

    @property
    def target_jitdylib_name(self) -> str:
        """Return the target ``JITDylib`` name for this delegated responsibility."""

        handle = self._require_open()
        error = ctypes.c_void_p()
        value = native().lljit_materialization_responsibility_target_jitdylib_name(handle, ctypes.byref(error))
        if not value:
            _raise_native(error, "failed to get delegated responsibility target JITDylib name")
        return _decode_native_string(value)

    @property
    def target_jitdylib(self) -> "JITDylib":
        """Return the target ``JITDylib`` object for this delegated responsibility."""

        self._require_open()
        return self._jitdylib

    @property
    def execution_session(self) -> "ExecutionSession":
        """Return the owning ORC ``ExecutionSession`` for this delegated responsibility."""

        return self.target_jitdylib._owner.execution_session

    def resource_tracker(self) -> "ResourceTracker":
        """Return the ORC ``ResourceTracker`` associated with this responsibility."""

        handle = self._require_open()
        error = ctypes.c_void_p()
        tracker_handle = native().lljit_materialization_responsibility_resource_tracker(handle, ctypes.byref(error))
        if not tracker_handle:
            _raise_native(error, "failed to get delegated responsibility resource tracker")
        return ResourceTracker(tracker_handle, self._jitdylib)

    def resource_key(self) -> int:
        """Return the ORC resource key associated with this delegated responsibility."""

        handle = self._require_open()
        error = ctypes.c_void_p()
        key = native().lljit_materialization_responsibility_resource_key(handle, ctypes.byref(error))
        if error:
            _raise_native(error, "failed to get delegated responsibility resource key")
        return int(key)

    def has_symbol(self, name: str) -> bool:
        """Return whether this delegated responsibility covers ``name``."""

        return name in self.symbol_flags

    def symbol_flags_for(self, name: str) -> JITSymbolFlags:
        """Return declared flags for a covered symbol."""

        try:
            return self.symbol_flags[name]
        except KeyError as exc:
            raise KeyError(f"delegated materialization responsibility does not cover symbol: {name}") from exc

    def is_symbol_requested(self, name: str) -> bool:
        """Return whether ``name`` currently has a pending query."""

        return name in self.requested_symbol_flags

    def requested_symbol_flags_for(self, name: str) -> JITSymbolFlags:
        """Return declared flags for a currently requested symbol."""

        try:
            return self.requested_symbol_flags[name]
        except KeyError as exc:
            raise KeyError(f"delegated materialization responsibility did not request symbol: {name}") from exc

    def notify_resolved_absolute_symbol(
        self,
        name: str,
        address: int,
        flags: JITSymbolFlags | None = None,
    ) -> None:
        """Resolve one delegated absolute symbol."""

        symbol = int(address) if flags is None else JITEvaluatedSymbol(int(address), flags)
        self.notify_resolved_absolute_symbols({name: symbol})

    def notify_resolved_absolute_symbols(self, symbols) -> None:
        """Resolve delegated absolute symbols from a mapping of names to addresses or symbols."""

        handle = self._require_open()
        symbol_map = dict(symbols)
        if not symbol_map:
            raise ValueError("resolved symbol map must be non-empty")

        covered = set(self.symbols)
        names = tuple(symbol_map)
        addresses: list[int] = []
        raw_flags: list[int] = []
        raw_target_flags: list[int] = []
        for symbol_name, symbol in symbol_map.items():
            if symbol_name not in covered:
                raise ValueError(f"resolved symbol is not covered by this delegated responsibility: {symbol_name}")
            if isinstance(symbol, JITEvaluatedSymbol):
                addresses.append(int(symbol.address))
                raw_flags.append(_raw_symbol_flags(symbol.flags))
                raw_target_flags.append(int(symbol.flags.target_flags))
            else:
                flags = self.symbol_flags.get(symbol_name, JITSymbolFlags(exported=True, callable=True, absolute=True))
                addresses.append(int(symbol))
                raw_flags.append(_raw_symbol_flags(flags))
                raw_target_flags.append(int(flags.target_flags))

        name_array, _name_bytes = _native_string_array(names, name="symbol")
        address_array = (ctypes.c_uint64 * len(addresses))(*addresses)
        raw_flag_array = (ctypes.c_uint32 * len(raw_flags))(*raw_flags)
        raw_target_flag_array = (ctypes.c_uint32 * len(raw_target_flags))(*raw_target_flags)
        error = ctypes.c_void_p()
        ok = native().lljit_materialization_responsibility_notify_resolved_absolute_symbols(
            handle,
            name_array,
            address_array,
            raw_flag_array,
            raw_target_flag_array,
            len(names),
            ctypes.byref(error),
        )
        if not ok:
            self._closed = True
            _raise_native(error, "failed to resolve delegated materialization responsibility")

    def define_materializing_symbol(self, name: str, flags: JITSymbolFlags | None = None) -> None:
        """Claim responsibility for one symbol added by this delegated responsibility."""

        if flags is None:
            flags = JITSymbolFlags(exported=True, callable=True, absolute=True)
        self.define_materializing_symbols({name: flags})

    def define_materializing_symbols(self, symbols) -> None:
        """Claim responsibility for symbols added by this delegated responsibility."""

        handle = self._require_open()
        if isinstance(symbols, dict):
            symbol_flags = dict(symbols)
        else:
            default_flags = JITSymbolFlags(exported=True, callable=True, absolute=True)
            symbol_names = tuple(symbols)
            if len(set(symbol_names)) != len(symbol_names):
                raise ValueError("materializing symbol list contains duplicates")
            symbol_flags = {name: default_flags for name in symbol_names}
        if not symbol_flags:
            raise ValueError("materializing symbol map must be non-empty")

        covered = set(self.symbols)
        names = tuple(symbol_flags)
        raw_flags: list[int] = []
        raw_target_flags: list[int] = []
        seen: set[str] = set()
        for name, flags in symbol_flags.items():
            if name in covered:
                raise ValueError(f"materializing symbol is already covered by this delegated responsibility: {name}")
            if name in seen:
                raise ValueError(f"materializing symbol is duplicated: {name}")
            if not isinstance(flags, JITSymbolFlags):
                raise TypeError("materializing symbol flag values must be JITSymbolFlags")
            seen.add(name)
            raw_flags.append(_raw_symbol_flags(flags))
            raw_target_flags.append(int(flags.target_flags))

        name_array, _name_bytes = _native_string_array(names, name="symbol")
        raw_flag_array = (ctypes.c_uint32 * len(raw_flags))(*raw_flags)
        raw_target_flag_array = (ctypes.c_uint32 * len(raw_target_flags))(*raw_target_flags)
        error = ctypes.c_void_p()
        ok = native().lljit_materialization_responsibility_define_materializing_symbols(
            handle,
            name_array,
            raw_flag_array,
            raw_target_flag_array,
            len(names),
            ctypes.byref(error),
        )
        if not ok:
            self._closed = True
            _raise_native(error, "failed to define delegated materializing symbols")

        self.symbols = self.symbols + names
        self.symbol_flags.update(symbol_flags)

    def notify_emitted(self) -> None:
        """Mark this delegated responsibility as emitted."""

        handle = self._require_open()
        error = ctypes.c_void_p()
        ok = native().lljit_materialization_responsibility_notify_emitted(handle, ctypes.byref(error))
        self._closed = True
        if not ok:
            _raise_native(error, "failed to emit delegated materialization responsibility")

    def add_emitted_dependency(
        self,
        symbols,
        dependency_jitdylib: "JITDylib",
        dependency_symbols,
        *,
        mangle: bool = True,
    ) -> None:
        """Declare emitted-symbol dependencies for this delegated responsibility."""

        handle = self._require_open()
        symbol_names = tuple(symbols)
        dependency_symbol_names = tuple(dependency_symbols)
        if not symbol_names or not dependency_symbol_names:
            raise ValueError("emitted dependency symbol lists must be non-empty")
        covered = set(self.symbols)
        for symbol in symbol_names:
            if symbol not in covered:
                raise ValueError(f"emitted dependency symbol is not covered by this delegated responsibility: {symbol}")
        symbol_array, _symbol_bytes = _native_string_array(symbol_names, name="symbol")
        dependency_symbol_array, _dependency_symbol_bytes = _native_string_array(
            dependency_symbol_names,
            name="dependency_symbol",
        )
        error = ctypes.c_void_p()
        ok = native().lljit_materialization_responsibility_add_emitted_dependency(
            handle,
            symbol_array,
            len(symbol_names),
            dependency_jitdylib._require_open(),
            dependency_symbol_array,
            len(dependency_symbol_names),
            int(bool(mangle)),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to add delegated materialization emitted dependency")

    def add_emitted_dependency_for_all(
        self,
        dependency_jitdylib: "JITDylib",
        dependency_symbols,
        *,
        mangle: bool = True,
    ) -> None:
        """Declare emitted dependencies for every symbol covered by this delegated responsibility."""

        self.add_emitted_dependency(
            self.symbols,
            dependency_jitdylib,
            dependency_symbols,
            mangle=mangle,
        )

    def fail(self, message: str | None = None) -> None:
        """Fail this delegated responsibility."""

        if self._closed or not self._handle:
            return
        if message is None:
            native().lljit_materialization_responsibility_fail(self._handle)
        else:
            native().lljit_materialization_responsibility_fail_with_message(
                self._handle,
                _as_bytes(message, name="message"),
            )
        self._closed = True

    def close(self) -> None:
        """Close the native handle, failing unfinished materialization if necessary."""

        if self._handle:
            native().lljit_materialization_responsibility_destroy(self._handle)
            self._handle = None
        self._closed = True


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
    _child_responsibilities: list[MaterializationResponsibility] = field(
        default_factory=list,
        init=False,
        repr=False,
        compare=False,
    )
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

    def replace_absolute_symbol(self, name: str, address: int, flags: JITSymbolFlags | None = None) -> None:
        """Replace one covered symbol with an ORC absolute-symbol materialization unit."""

        symbol = int(address) if flags is None else JITEvaluatedSymbol(int(address), flags)
        self.replace_absolute_symbols({name: symbol})

    def replace_absolute_symbols(self, symbols) -> None:
        """Replace covered symbols with a native absolute-symbol materialization unit."""

        result = self._require_active()
        symbol_map = dict(symbols)
        if not symbol_map:
            raise ValueError("replacement symbol map must be non-empty")
        covered = set(self.symbols)
        seen: set[str] = set()
        for symbol_name, symbol in symbol_map.items():
            if symbol_name not in covered:
                raise ValueError(f"replacement symbol is not covered by this materialization context: {symbol_name}")
            if symbol_name in seen:
                raise ValueError(f"replacement symbol is duplicated: {symbol_name}")
            seen.add(symbol_name)
            if isinstance(symbol, JITEvaluatedSymbol):
                native().lljit_materialization_result_replace_absolute_symbol_with_flags(
                    result,
                    _as_bytes(symbol_name, name="name"),
                    int(symbol.address),
                    _raw_symbol_flags(symbol.flags),
                    int(symbol.flags.target_flags),
                )
            else:
                native().lljit_materialization_result_replace_absolute_symbol(
                    result,
                    _as_bytes(symbol_name, name="name"),
                    int(symbol),
                )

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

    def delegate_symbols(self, symbols) -> MaterializationResponsibility:
        """Delegate covered symbols to an explicit child ``MaterializationResponsibility``."""

        result = self._require_active()
        symbol_names = tuple(symbols)
        if not symbol_names:
            raise ValueError("delegated symbol list must be non-empty")
        covered = set(self.symbols)
        for symbol in symbol_names:
            if symbol not in covered:
                raise ValueError(f"delegated symbol is not covered by this materialization context: {symbol}")
        symbol_array, _symbol_bytes = _native_string_array(symbol_names, name="symbol")
        error = ctypes.c_void_p()
        handle = native().lljit_materialization_result_delegate_symbols(
            result,
            symbol_array,
            len(symbol_names),
            ctypes.byref(error),
        )
        if not handle:
            _raise_native(error, "failed to delegate materialization symbols")
        if self._jitdylib is None:
            native().lljit_materialization_responsibility_destroy(handle)
            raise InvalidStateError("materialization context has no owning JITDylib")
        child = MaterializationResponsibility(
            handle,
            symbol_names,
            tuple(name for name in symbol_names if name in self.requested_symbol_flags),
            self.initializer_symbol if self.initializer_symbol in symbol_names else None,
            {name: self.symbol_flags[name] for name in symbol_names if name in self.symbol_flags},
            {name: self.requested_symbol_flags[name] for name in symbol_names if name in self.requested_symbol_flags},
            self._jitdylib,
        )
        self._child_responsibilities.append(child)
        return child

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

    def add_emitted_dependency_for_all(
        self,
        dependency_jitdylib: "JITDylib",
        dependency_symbols,
        *,
        mangle: bool = True,
    ) -> None:
        """Declare emitted dependencies for every symbol covered by this materialization."""

        self.add_emitted_dependency(
            self.symbols,
            dependency_jitdylib,
            dependency_symbols,
            mangle=mangle,
        )

    def fail(self, message: str) -> None:
        """Fail the current materialization request with a user-facing message."""

        result = self._require_active()
        native().lljit_materialization_result_set_error(result, _as_bytes(message, name="message"))

    def _close(self) -> None:
        for child in self._child_responsibilities:
            child.close()
        self._child_responsibilities.clear()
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


def _materialization_symbol_names(symbols) -> tuple[str, ...]:
    if isinstance(symbols, dict):
        return tuple(symbols.keys())
    return tuple(symbols)


def _materialization_symbol_flags(symbols, default_flags: JITSymbolFlags) -> tuple[tuple[str, JITSymbolFlags], ...]:
    if not isinstance(symbols, dict):
        return tuple((name, default_flags) for name in tuple(symbols))

    flags: list[tuple[str, JITSymbolFlags]] = []
    for name, value in symbols.items():
        if isinstance(value, JITEvaluatedSymbol):
            symbol_flags = value.flags
        elif isinstance(value, JITSymbolFlags):
            symbol_flags = value
        else:
            symbol_flags = default_flags
        flags.append((name, symbol_flags))
    return tuple(flags)


def _alias_target_name(value) -> str:
    if isinstance(value, tuple):
        return value[0]
    return value


def _alias_symbol_flags(aliases, default_flags: JITSymbolFlags) -> tuple[tuple[str, JITSymbolFlags], ...]:
    flags: list[tuple[str, JITSymbolFlags]] = []
    for alias, value in dict(aliases).items():
        if isinstance(value, tuple) and len(value) > 1 and isinstance(value[1], JITSymbolFlags):
            symbol_flags = value[1]
        else:
            symbol_flags = default_flags
        flags.append((alias, symbol_flags))
    return tuple(flags)


@dataclass(frozen=True)
class MaterializationUnitInfo:
    """Static description of a Python-owned materialization unit descriptor."""

    kind: str
    symbols: tuple[str, ...] = ()
    symbol_flags: tuple[tuple[str, JITSymbolFlags], ...] = ()
    source_symbols: tuple[str, ...] = ()
    unit_name: str | None = None
    initializer_symbol: str | None = None
    mangle: bool | None = None
    materialize_requested_only: bool = False
    object_name: str | None = None
    source_jitdylib: str | None = None
    match_all_symbols: bool = False
    has_static_symbol_info: bool = True

    def flags_for(self, name: str) -> JITSymbolFlags:
        """Return declared flags for ``name``."""

        for symbol_name, flags in self.symbol_flags:
            if symbol_name == name:
                return flags
        raise KeyError(f"materialization unit does not declare symbol flags for: {name}")

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-compatible representation."""

        return {
            "kind": self.kind,
            "symbols": list(self.symbols),
            "symbol_flags": {
                name: {"raw": _raw_symbol_flags(flags), "target_flags": int(flags.target_flags)}
                for name, flags in self.symbol_flags
            },
            "source_symbols": list(self.source_symbols),
            "unit_name": self.unit_name,
            "initializer_symbol": self.initializer_symbol,
            "mangle": self.mangle,
            "materialize_requested_only": self.materialize_requested_only,
            "object_name": self.object_name,
            "source_jitdylib": self.source_jitdylib,
            "match_all_symbols": self.match_all_symbols,
            "has_static_symbol_info": self.has_static_symbol_info,
        }


class MaterializationUnit:
    """Base class for Python-owned ORC materialization unit descriptors."""

    def describe(self) -> MaterializationUnitInfo:
        """Return static descriptor metadata known before defining the unit."""

        return MaterializationUnitInfo(kind=self.__class__.__name__)

    def define(self, jitdylib: "JITDylib", tracker: "ResourceTracker | None" = None) -> "ResourceTracker":
        """Define this materialization unit in ``jitdylib``."""

        raise NotImplementedError


class CustomMaterializationUnit(MaterializationUnit):
    """Python callback materialization unit descriptor."""

    def __init__(
        self,
        symbols,
        materialize,
        *,
        unit_name: str | None = None,
        mangle: bool = True,
        discard=None,
        materialize_requested_only: bool = False,
        initializer_symbol: str | None = None,
    ) -> None:
        self.symbols = symbols
        self.materialize = materialize
        self.unit_name = unit_name
        self.mangle = mangle
        self.discard = discard
        self.materialize_requested_only = materialize_requested_only
        self.initializer_symbol = initializer_symbol

    def describe(self) -> MaterializationUnitInfo:
        default_flags = JITSymbolFlags(exported=True, callable=True, absolute=True)
        return MaterializationUnitInfo(
            kind=self.__class__.__name__,
            symbols=_materialization_symbol_names(self.symbols),
            symbol_flags=_materialization_symbol_flags(self.symbols, default_flags),
            unit_name=self.unit_name,
            initializer_symbol=self.initializer_symbol,
            mangle=self.mangle,
            materialize_requested_only=self.materialize_requested_only,
        )

    def define(self, jitdylib: "JITDylib", tracker: "ResourceTracker | None" = None) -> "ResourceTracker":
        return jitdylib.define_custom_materialization_unit(
            self.symbols,
            self.materialize,
            unit_name=self.unit_name,
            mangle=self.mangle,
            tracker=tracker,
            discard=self.discard,
            materialize_requested_only=self.materialize_requested_only,
            initializer_symbol=self.initializer_symbol,
        )


class LazyAbsoluteSymbolsMaterializationUnit(MaterializationUnit):
    """Lazy absolute-symbol callback materialization unit descriptor."""

    def __init__(
        self,
        symbols,
        materialize,
        *,
        unit_name: str | None = None,
        exported: bool = True,
        weak: bool = False,
        mangle: bool = True,
        discard=None,
        with_context: bool = False,
        materialize_requested_only: bool = False,
        initializer_symbol: str | None = None,
    ) -> None:
        self.symbols = symbols
        self.materialize = materialize
        self.unit_name = unit_name
        self.exported = exported
        self.weak = weak
        self.mangle = mangle
        self.discard = discard
        self.with_context = with_context
        self.materialize_requested_only = materialize_requested_only
        self.initializer_symbol = initializer_symbol

    def describe(self) -> MaterializationUnitInfo:
        default_flags = JITSymbolFlags(
            exported=self.exported,
            weak=self.weak,
            callable=True,
            absolute=True,
        )
        return MaterializationUnitInfo(
            kind=self.__class__.__name__,
            symbols=_materialization_symbol_names(self.symbols),
            symbol_flags=_materialization_symbol_flags(self.symbols, default_flags),
            unit_name=self.unit_name,
            initializer_symbol=self.initializer_symbol,
            mangle=self.mangle,
            materialize_requested_only=self.materialize_requested_only,
        )

    def define(self, jitdylib: "JITDylib", tracker: "ResourceTracker | None" = None) -> "ResourceTracker":
        return jitdylib.define_lazy_absolute_symbols(
            self.symbols,
            self.materialize,
            unit_name=self.unit_name,
            exported=self.exported,
            weak=self.weak,
            mangle=self.mangle,
            tracker=tracker,
            discard=self.discard,
            with_context=self.with_context,
            materialize_requested_only=self.materialize_requested_only,
            initializer_symbol=self.initializer_symbol,
        )


class BasicIRLayerMaterializationUnit(MaterializationUnit):
    """Descriptor for LLVM's ``BasicIRLayerMaterializationUnit`` path."""

    def __init__(self, module: "ThreadSafeModule") -> None:
        self.module = module

    def describe(self) -> MaterializationUnitInfo:
        return MaterializationUnitInfo(
            kind=self.__class__.__name__,
            has_static_symbol_info=False,
        )

    def define(self, jitdylib: "JITDylib", tracker: "ResourceTracker | None" = None) -> "ResourceTracker":
        return jitdylib.define_ir_materialization_unit(self.module, tracker=tracker)


class BasicObjectLayerMaterializationUnit(MaterializationUnit):
    """Descriptor for LLVM's ``BasicObjectLayerMaterializationUnit`` path."""

    def __init__(self, object: bytes | str, *, object_name: str | None = None) -> None:
        self.object = object
        self.object_name = object_name

    def describe(self) -> MaterializationUnitInfo:
        return MaterializationUnitInfo(
            kind=self.__class__.__name__,
            object_name=self.object_name,
            has_static_symbol_info=False,
        )

    def define(self, jitdylib: "JITDylib", tracker: "ResourceTracker | None" = None) -> "ResourceTracker":
        return jitdylib.define_object_materialization_unit(
            self.object,
            object_name=self.object_name,
            tracker=tracker,
        )


class AbsoluteSymbolsMaterializationUnit(MaterializationUnit):
    """Descriptor for LLVM's ``absoluteSymbols`` materialization unit path."""

    def __init__(self, symbols: dict[str, int | JITEvaluatedSymbol], *, mangle: bool = True) -> None:
        self.symbols = symbols
        self.mangle = mangle

    def describe(self) -> MaterializationUnitInfo:
        default_flags = JITSymbolFlags(exported=True, callable=True, absolute=True)
        return MaterializationUnitInfo(
            kind=self.__class__.__name__,
            symbols=tuple(self.symbols.keys()),
            symbol_flags=_materialization_symbol_flags(self.symbols, default_flags),
            mangle=self.mangle,
        )

    def define(self, jitdylib: "JITDylib", tracker: "ResourceTracker | None" = None) -> "ResourceTracker":
        return jitdylib.define_absolute_symbols(
            self.symbols,
            mangle=self.mangle,
            tracker=tracker,
        )


class AliasMaterializationUnit(MaterializationUnit):
    """Descriptor for LLVM's eager symbol-alias materialization unit path."""

    def __init__(
        self,
        aliases,
        *,
        exported: bool = True,
        weak: bool = False,
        mangle: bool = True,
    ) -> None:
        self.aliases = aliases
        self.exported = exported
        self.weak = weak
        self.mangle = mangle

    def describe(self) -> MaterializationUnitInfo:
        aliases = dict(self.aliases)
        default_flags = JITSymbolFlags(exported=self.exported, weak=self.weak)
        return MaterializationUnitInfo(
            kind=self.__class__.__name__,
            symbols=tuple(aliases.keys()),
            symbol_flags=_alias_symbol_flags(aliases, default_flags),
            source_symbols=tuple(_alias_target_name(value) for value in aliases.values()),
            mangle=self.mangle,
        )

    def define(self, jitdylib: "JITDylib", tracker: "ResourceTracker | None" = None) -> "ResourceTracker":
        return jitdylib.define_aliases(
            self.aliases,
            exported=self.exported,
            weak=self.weak,
            mangle=self.mangle,
            tracker=tracker,
        )


class ReexportsMaterializationUnit(MaterializationUnit):
    """Descriptor for LLVM's eager cross-JITDylib reexports path."""

    def __init__(
        self,
        source: "JITDylib",
        aliases,
        *,
        exported: bool = True,
        weak: bool = False,
        mangle: bool = True,
        match_all_symbols: bool = False,
    ) -> None:
        self.source = source
        self.aliases = aliases
        self.exported = exported
        self.weak = weak
        self.mangle = mangle
        self.match_all_symbols = match_all_symbols

    def describe(self) -> MaterializationUnitInfo:
        aliases = dict(self.aliases)
        default_flags = JITSymbolFlags(exported=self.exported, weak=self.weak)
        source_name = None
        if hasattr(self.source, "name"):
            try:
                source_name = self.source.name
            except Exception:
                source_name = None
        return MaterializationUnitInfo(
            kind=self.__class__.__name__,
            symbols=tuple(aliases.keys()),
            symbol_flags=_alias_symbol_flags(aliases, default_flags),
            source_symbols=tuple(_alias_target_name(value) for value in aliases.values()),
            source_jitdylib=source_name,
            mangle=self.mangle,
            match_all_symbols=self.match_all_symbols,
        )

    def define(self, jitdylib: "JITDylib", tracker: "ResourceTracker | None" = None) -> "ResourceTracker":
        return jitdylib.define_reexports(
            self.source,
            self.aliases,
            exported=self.exported,
            weak=self.weak,
            mangle=self.mangle,
            match_all_symbols=self.match_all_symbols,
            tracker=tracker,
        )


class LazyReexportsMaterializationUnit(MaterializationUnit):
    """Descriptor for LLVM's lazy cross-JITDylib reexports path."""

    def __init__(
        self,
        source: "JITDylib",
        aliases,
        call_through_manager: "LocalLazyCallThroughManager",
        stubs_manager: "LocalIndirectStubsManager",
        *,
        exported: bool = True,
        weak: bool = False,
        mangle: bool = True,
    ) -> None:
        self.source = source
        self.aliases = aliases
        self.call_through_manager = call_through_manager
        self.stubs_manager = stubs_manager
        self.exported = exported
        self.weak = weak
        self.mangle = mangle

    def describe(self) -> MaterializationUnitInfo:
        aliases = dict(self.aliases)
        default_flags = JITSymbolFlags(exported=self.exported, weak=self.weak, callable=True, absolute=True)
        source_name = self.source.name if not self.source.closed else None
        return MaterializationUnitInfo(
            kind=self.__class__.__name__,
            symbols=tuple(aliases.keys()),
            symbol_flags=_alias_symbol_flags(aliases, default_flags),
            source_symbols=tuple(_alias_target_name(value) for value in aliases.values()),
            source_jitdylib=source_name,
            mangle=self.mangle,
        )

    def define(self, jitdylib: "JITDylib", tracker: "ResourceTracker | None" = None) -> "ResourceTracker":
        return jitdylib.define_lazy_reexports(
            self.source,
            self.aliases,
            self.call_through_manager,
            self.stubs_manager,
            exported=self.exported,
            weak=self.weak,
            mangle=self.mangle,
            tracker=tracker,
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


class ExecutionSession:
    """Native borrowed ``llvm::orc::ExecutionSession`` view."""

    def __init__(self, jit: "LLJIT") -> None:
        self._jit = jit
        error = ctypes.c_void_p()
        handle = native().lljit_engine_execution_session(jit._require_open(), ctypes.byref(error))
        if not handle:
            _raise_native(error, "failed to get ExecutionSession")
        self._handle = ctypes.c_void_p(handle)
        self._error_reporter_callback = None
        self._error_reporter_callable = None
        self._error_reporter_last_error = None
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

    def create_jit_dylib(self, name: str) -> "JITDylib":
        """Create a JITDylib through ``ExecutionSession::createJITDylib``."""

        error = ctypes.c_void_p()
        handle = native().lljit_execution_session_create_jitdylib(
            self._require_open(),
            _as_bytes(name, name="name"),
            ctypes.byref(error),
        )
        if not handle:
            _raise_native(error, f"failed to create JITDylib: {name}")
        return self._jit._wrap_jitdylib_handle(handle)

    def create_bare_jit_dylib(self, name: str) -> "JITDylib":
        """Create a JITDylib without running platform setup hooks."""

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

    def set_error_reporter(self, reporter) -> None:
        if reporter is None:
            self.clear_error_reporter()
            return

        def _callback(message, _user_data) -> None:
            try:
                reporter(_decode_native_string(message))
            except Exception as exc:
                self._error_reporter_last_error = exc

        callback = ErrorReporterCallback(_callback)
        error = ctypes.c_void_p()
        ok = native().lljit_execution_session_set_error_reporter(
            self._require_open(),
            callback,
            None,
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to set ExecutionSession error reporter")
        self._error_reporter_callable = reporter
        self._error_reporter_callback = callback
        self._error_reporter_last_error = None

    def clear_error_reporter(self) -> None:
        error = ctypes.c_void_p()
        ok = native().lljit_execution_session_clear_error_reporter(
            self._require_open(),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to clear ExecutionSession error reporter")
        self._error_reporter_callable = None
        self._error_reporter_callback = None
        self._error_reporter_last_error = None

    def register_resource_manager(self, on_remove=None, on_transfer=None, *, with_context: bool = False) -> "ResourceManager":
        if on_remove is None and on_transfer is None:
            raise ValueError("at least one ResourceManager callback is required")

        callback_state = {"last_error": None}

        def _remove_callback(jitdylib_name, resource_key, _user_data) -> int:
            if on_remove is None:
                return 1
            try:
                name = _decode_native_string(jitdylib_name)
                key = int(resource_key)
                if with_context:
                    result = on_remove(ResourceRemoveContext(self, name, key))
                else:
                    result = on_remove(name, key)
                return 0 if result is False else 1
            except Exception as exc:
                callback_state["last_error"] = exc
                return 0

        def _transfer_callback(jitdylib_name, destination_resource_key, source_resource_key, _user_data) -> None:
            if on_transfer is None:
                return
            try:
                name = _decode_native_string(jitdylib_name)
                destination_key = int(destination_resource_key)
                source_key = int(source_resource_key)
                if with_context:
                    on_transfer(ResourceTransferContext(self, name, destination_key, source_key))
                else:
                    on_transfer(name, destination_key, source_key)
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
        self._error_reporter_callable = None
        self._error_reporter_callback = None
        self._error_reporter_last_error = None
        self._closed = True

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass


@dataclass(frozen=True)
class ResourceRemoveContext:
    """Context passed to ``ResourceManager`` remove callbacks."""

    execution_session: ExecutionSession
    jitdylib_name: str
    resource_key: int

    @property
    def jitdylib(self) -> "JITDylib | None":
        """Return the current JITDylib wrapper for this event, if it is still registered."""

        return self.execution_session.get_jit_dylib_by_name(self.jitdylib_name)


@dataclass(frozen=True)
class ResourceTransferContext:
    """Context passed to ``ResourceManager`` transfer callbacks."""

    execution_session: ExecutionSession
    jitdylib_name: str
    destination_resource_key: int
    source_resource_key: int

    @property
    def jitdylib(self) -> "JITDylib | None":
        """Return the current JITDylib wrapper for this event, if it is still registered."""

        return self.execution_session.get_jit_dylib_by_name(self.jitdylib_name)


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
        self._owner._registered_symbols = [
            entry for entry in self._owner._registered_symbols if entry.get("tracker") is not self
        ]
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
        for entry in self._owner._registered_symbols:
            if entry.get("tracker") is self:
                entry["tracker"] = target
                entry["jitdylib_object"] = target._owner
                entry["library"] = target._owner.name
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
        self._generators: list[DefinitionGenerator] = []
        self._registered_symbols: list[dict[str, object]] = []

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
    ) -> ResourceTracker:
        return self.define_absolute_symbol_map(symbols, mangle=mangle, tracker=tracker)

    def define_absolute_symbol_map(
        self,
        symbols: dict[str, int | JITEvaluatedSymbol],
        *,
        mangle: bool = True,
        tracker: ResourceTracker | None = None,
    ) -> ResourceTracker:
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
        for name, address, raw_flag in zip(names, addresses, raw_flags):
            self._registered_symbols.append(
                {
                    "name": name,
                    "address": int(address),
                    "library": self.name,
                    "jitdylib_object": self,
                    "tracker": tracker,
                    "exported": JITSymbolFlags.from_raw(raw_flag).exported,
                    "source": "absolute",
                }
            )
        return tracker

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
    ) -> ResourceTracker:
        if flags is not None:
            return self.define_absolute_symbols(
                {name: JITEvaluatedSymbol(int(address), flags)},
                mangle=mangle,
                tracker=tracker,
            )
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
        self._registered_symbols.append(
            {
                "name": name,
                "address": int(address),
                "library": self.name,
                "jitdylib_object": self,
                "tracker": tracker,
                "exported": bool(exported),
                "source": "absolute",
            }
        )
        return tracker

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

    def define_materialization_unit(
        self,
        unit: MaterializationUnit,
        tracker: ResourceTracker | None = None,
    ) -> ResourceTracker:
        """Define a Python-owned materialization unit descriptor."""

        if not isinstance(unit, MaterializationUnit):
            raise TypeError("unit must be a MaterializationUnit")
        self._require_open()
        return unit.define(self, tracker=tracker)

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
        return tracker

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
        return tracker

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
    ) -> ResourceTracker:
        if flags is not None:
            return self.define_aliases({alias: (aliasee, flags)}, mangle=mangle, tracker=tracker)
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
        return tracker

    def define_aliases(
        self,
        aliases: dict[str, str],
        *,
        exported: bool = True,
        weak: bool = False,
        mangle: bool = True,
        tracker: ResourceTracker | None = None,
    ) -> ResourceTracker:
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
            return tracker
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
        return tracker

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
    ) -> ResourceTracker:
        if flags is not None:
            return self.define_reexports(
                source,
                {alias: (aliasee, flags)},
                mangle=mangle,
                match_all_symbols=match_all_symbols,
                tracker=tracker,
            )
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
        return tracker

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
    ) -> ResourceTracker:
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
            return tracker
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
        return tracker

    def define_lazy_reexports(
        self,
        source: "JITDylib",
        aliases,
        call_through_manager: "LocalLazyCallThroughManager",
        stubs_manager: "LocalIndirectStubsManager",
        *,
        exported: bool = True,
        weak: bool = False,
        mangle: bool = True,
        tracker: ResourceTracker | None = None,
    ) -> ResourceTracker:
        if tracker is None:
            tracker = self.create_resource_tracker()
        default_flags = JITSymbolFlags(exported=exported, weak=weak, callable=True, absolute=True)
        alias_array, aliasee_array, raw_flag_array, raw_target_flag_array, alias_bytes, _aliasee_bytes = (
            _native_alias_arrays_with_flags(dict(aliases), default_flags)
        )
        error = ctypes.c_void_p()
        ok = native().lljit_jitdylib_define_lazy_reexports_with_flags(
            self._require_open(),
            source._require_open(),
            call_through_manager._require_open(),
            stubs_manager._require_open(),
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
            _raise_native(error, "failed to define lazy reexports")
        tracker._lazy_reexports_keepalive = (call_through_manager, stubs_manager)
        return tracker

    def add_generator(self, generator):
        generator.attach(self)
        self._generators.append(generator)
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
        self._close_generators(remove_native=True)
        if self._handle:
            native().lljit_jitdylib_destroy(self._handle)
            self._handle = ctypes.c_void_p()
        self._closed = True

    def _close_generators(self, *, remove_native: bool) -> None:
        for generator in list(self._generators):
            if remove_native and not generator.closed:
                try:
                    generator.remove()
                    continue
                except Exception:
                    pass
            generator.close()
        self._generators.clear()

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


class LocalIndirectStubsManager:
    """Owning wrapper for LLVM's local ``IndirectStubsManager`` implementation."""

    def __init__(self, target_triple: str | None = None) -> None:
        error = ctypes.c_void_p()
        handle = native().lljit_local_indirect_stubs_manager_create(
            _as_optional_bytes(target_triple, name="target_triple"),
            ctypes.byref(error),
        )
        if not handle:
            _raise_native(error, "failed to create local IndirectStubsManager")
        self._handle = ctypes.c_void_p(handle)
        self._closed = False

    @property
    def closed(self) -> bool:
        return self._closed or not self._handle or bool(native().lljit_indirect_stubs_manager_is_closed(self._handle))

    def _require_open(self) -> ctypes.c_void_p:
        if self.closed:
            raise InvalidStateError("LocalIndirectStubsManager is closed")
        return self._handle

    def create_stub(
        self,
        name: str,
        address: int,
        flags: JITSymbolFlags | None = None,
    ) -> None:
        """Create one indirect stub pointing at ``address``."""

        symbol_flags = flags if flags is not None else JITSymbolFlags(exported=True, callable=True)
        error = ctypes.c_void_p()
        ok = native().lljit_indirect_stubs_manager_create_stub(
            self._require_open(),
            _as_bytes(name, name="name"),
            int(address),
            _raw_symbol_flags(symbol_flags),
            int(symbol_flags.target_flags),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to create indirect stub")

    def create_stubs(self, stubs: dict[str, int | JITEvaluatedSymbol]) -> None:
        """Create a batch of indirect stubs from names to addresses/symbols."""

        if not stubs:
            raise ValueError("stub map is empty")
        names = tuple(stubs)
        name_bytes = [_as_bytes(name, name="name") for name in names]
        name_array = (ctypes.c_char_p * len(name_bytes))(*name_bytes)
        addresses: list[int] = []
        raw_flags: list[int] = []
        raw_target_flags: list[int] = []
        for symbol in stubs.values():
            if isinstance(symbol, JITEvaluatedSymbol):
                addresses.append(int(symbol.address))
                raw_flags.append(_raw_symbol_flags(symbol.flags))
                raw_target_flags.append(int(symbol.flags.target_flags))
            else:
                addresses.append(int(symbol))
                raw_flags.append(_raw_symbol_flags(JITSymbolFlags(exported=True, callable=True)))
                raw_target_flags.append(0)
        address_array = (ctypes.c_uint64 * len(addresses))(*addresses)
        raw_flag_array = (ctypes.c_uint32 * len(raw_flags))(*raw_flags)
        raw_target_flag_array = (ctypes.c_uint32 * len(raw_target_flags))(*raw_target_flags)
        error = ctypes.c_void_p()
        ok = native().lljit_indirect_stubs_manager_create_stubs(
            self._require_open(),
            name_array,
            address_array,
            raw_flag_array,
            raw_target_flag_array,
            len(name_bytes),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to create indirect stubs")

    def find_stub(self, name: str, *, exported_stubs_only: bool = True) -> JITEvaluatedSymbol:
        """Return the callable stub symbol for ``name``."""

        result = native().lljit_indirect_stubs_manager_find_stub(
            self._require_open(),
            _as_bytes(name, name="name"),
            int(bool(exported_stubs_only)),
        )
        return _symbol_from_native_result(result, name)

    def find_pointer(self, name: str) -> JITEvaluatedSymbol:
        """Return the implementation-pointer symbol for ``name``."""

        result = native().lljit_indirect_stubs_manager_find_pointer(
            self._require_open(),
            _as_bytes(name, name="name"),
        )
        return _symbol_from_native_result(result, name)

    def update_pointer(self, name: str, address: int) -> None:
        """Update ``name`` to dispatch to a new implementation address."""

        error = ctypes.c_void_p()
        ok = native().lljit_indirect_stubs_manager_update_pointer(
            self._require_open(),
            _as_bytes(name, name="name"),
            int(address),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to update indirect stub pointer")

    def close(self) -> None:
        if self._closed:
            return
        if self._handle:
            native().lljit_indirect_stubs_manager_destroy(self._handle)
            self._handle = ctypes.c_void_p()
        self._closed = True

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass


class LocalLazyCallThroughManager:
    """Owning wrapper for LLVM's local ``LazyCallThroughManager``."""

    def __init__(self, owner: "LLJIT", error_handler_address: int = 0) -> None:
        owner._require_open()
        error = ctypes.c_void_p()
        handle = native().lljit_local_lazy_call_through_manager_create(
            owner._handle,
            int(error_handler_address),
            ctypes.byref(error),
        )
        if not handle:
            _raise_native(error, "failed to create local LazyCallThroughManager")
        self._handle = ctypes.c_void_p(handle)
        self._owner = owner
        self._closed = False
        self._notify_resolved_callbacks = []

    @property
    def closed(self) -> bool:
        return (
            self._closed
            or not self._handle
            or self._owner.closed
            or bool(native().lljit_lazy_call_through_manager_is_closed(self._handle))
        )

    @property
    def last_resolved_address(self) -> int:
        if self.closed:
            return 0
        return int(native().lljit_lazy_call_through_manager_last_resolved_address(self._handle))

    def _require_open(self) -> ctypes.c_void_p:
        if self.closed:
            raise InvalidStateError("LocalLazyCallThroughManager is closed")
        self._owner._require_open()
        return self._handle

    def get_trampoline(
        self,
        source_jitdylib: JITDylib,
        symbol: str,
        *,
        mangle: bool = True,
        notify_resolved=None,
    ) -> int:
        """Return a call-through trampoline for ``symbol`` in ``source_jitdylib``."""

        source_jitdylib._require_open()
        if notify_resolved is None:
            result = native().lljit_lazy_call_through_manager_get_trampoline(
                self._require_open(),
                source_jitdylib._handle,
                _as_bytes(symbol, name="symbol"),
                int(bool(mangle)),
            )
        else:
            def _callback(resolved_address, output, _user_data) -> int:
                try:
                    callback_result = notify_resolved(int(resolved_address))
                    if callback_result is False:
                        native().lljit_transform_output_set_error(
                            output,
                            b"LazyCallThroughManager notify-resolved callback returned False",
                        )
                        return 0
                    return 1
                except Exception as exc:
                    message = str(exc) or exc.__class__.__name__
                    native().lljit_transform_output_set_error(output, _as_bytes(message, name="error"))
                    return 0

            callback = LazyCallThroughNotifyResolvedCallback(_callback)
            self._notify_resolved_callbacks.append((notify_resolved, callback))
            result = native().lljit_lazy_call_through_manager_get_trampoline_with_notify(
                self._require_open(),
                source_jitdylib._handle,
                _as_bytes(symbol, name="symbol"),
                int(bool(mangle)),
                callback,
                None,
            )
        if not result.ok:
            message, kind = take_error(result.error)
            raise exception_type_for_error_kind(kind, LLVMError)(message or "failed to get call-through trampoline")
        return int(result.value)

    def close(self) -> None:
        if self._closed:
            return
        if self._handle:
            native().lljit_lazy_call_through_manager_destroy(self._handle)
            self._handle = ctypes.c_void_p()
        self._notify_resolved_callbacks.clear()
        self._closed = True

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass


@dataclass(frozen=True)
class IRLayerInfo:
    """Stable diagnostic snapshot of an LLJIT-owned IR layer."""

    kind: str
    clone_to_new_context_on_emit: bool
    compiler_kind: str | None = None
    compiler_mangling_options: IRManglingOptions | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "clone_to_new_context_on_emit": self.clone_to_new_context_on_emit,
            "compiler_kind": self.compiler_kind,
            "compiler_mangling_options": (
                None if self.compiler_mangling_options is None else self.compiler_mangling_options.to_dict()
            ),
        }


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

    def describe(self) -> IRLayerInfo:
        """Return a stable diagnostic snapshot for this borrowed IR layer."""

        kind = self.kind
        compiler_kind = None
        compiler_mangling_options = None
        if kind == "IRCompileLayer":
            compiler = self.compiler
            try:
                compiler_kind = compiler.kind
                compiler_mangling_options = compiler.mangling_options
            finally:
                compiler.close()
        return IRLayerInfo(
            kind=kind,
            clone_to_new_context_on_emit=self.clone_to_new_context_on_emit,
            compiler_kind=compiler_kind,
            compiler_mangling_options=compiler_mangling_options,
        )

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


@dataclass(frozen=True)
class ObjectLayerPluginCapabilities:
    """Capability report for built-in object-linking-layer plugin creation."""

    is_object_linking_layer: bool
    supports_eh_frame_registration: bool
    supports_unwind_info_registration: bool
    eh_frame_message: str = ""
    unwind_info_message: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "is_object_linking_layer": self.is_object_linking_layer,
            "supports_eh_frame_registration": self.supports_eh_frame_registration,
            "supports_unwind_info_registration": self.supports_unwind_info_registration,
            "eh_frame_message": self.eh_frame_message,
            "unwind_info_message": self.unwind_info_message,
        }

    @classmethod
    def _from_json(cls, payload: str) -> "ObjectLayerPluginCapabilities":
        value = json.loads(payload)
        return cls(
            is_object_linking_layer=bool(value.get("is_object_linking_layer", False)),
            supports_eh_frame_registration=bool(value.get("supports_eh_frame_registration", False)),
            supports_unwind_info_registration=bool(value.get("supports_unwind_info_registration", False)),
            eh_frame_message=str(value.get("eh_frame_message", "")),
            unwind_info_message=str(value.get("unwind_info_message", "")),
        )


@dataclass(frozen=True)
class ObjectLayerInfo:
    """Stable diagnostic snapshot of an LLJIT-owned object layer."""

    kind: str
    is_jitlink: bool
    plugin_capabilities: ObjectLayerPluginCapabilities

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "is_jitlink": self.is_jitlink,
            "plugin_capabilities": self.plugin_capabilities.to_dict(),
        }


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

    def plugin_capabilities(self) -> ObjectLayerPluginCapabilities:
        result = native().lljit_object_layer_plugin_capabilities(self._require_open())
        payload = _take_string_result(result, "failed to query ObjectLayer plugin capabilities")
        return ObjectLayerPluginCapabilities._from_json(payload)

    def describe(self) -> ObjectLayerInfo:
        """Return a stable diagnostic snapshot for this borrowed object layer."""

        return ObjectLayerInfo(
            kind=self.kind,
            is_jitlink=self.is_jitlink,
            plugin_capabilities=self.plugin_capabilities(),
        )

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
                jd._close_generators(remove_native=False)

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

    def _add_lazy_ir_module(self, jd: JITDylib, module: ThreadSafeModule) -> None:
        self._require_open()
        jd._require_open()
        module._require_unconsumed()
        error = ctypes.c_void_p()
        ok = native().lljit_lazy_jitdylib_add_thread_safe_module(
            jd._handle,
            module._handle,
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to add lazy ThreadSafeModule")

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

    def define_materialization_unit(
        self,
        jd: JITDylib,
        unit: MaterializationUnit,
        tracker: ResourceTracker | None = None,
    ) -> ResourceTracker:
        self._require_open()
        jd._require_open()
        return jd.define_materialization_unit(unit, tracker=tracker)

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

    def create_local_lazy_call_through_manager(
        self,
        error_handler_address: int = 0,
    ) -> LocalLazyCallThroughManager:
        """Create a local lazy call-through manager tied to this engine's session."""

        return LocalLazyCallThroughManager(self, error_handler_address)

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
        return _symbol_lookup_flags_value(flags)

    def _jitdylib_lookup_flags_value(self, flags: str) -> int:
        return _jitdylib_lookup_flags_value(flags)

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
        jitdylibs = list(self._jitdylibs)
        for jd in jitdylibs:
            jd._closed = True
            if jd._handle:
                native().lljit_jitdylib_destroy(jd._handle)
                jd._handle = ctypes.c_void_p()
        self._ir_layer_notify_callbacks.clear()
        if self._handle:
            native().lljit_engine_destroy(self._handle)
            self._handle = ctypes.c_void_p()
        for jd in jitdylibs:
            jd._close_generators(remove_native=False)
        self._jitdylibs.clear()
        self._closed = True

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass


class LLLazyJIT(LLJIT):
    """Low-level ORC ``LLLazyJIT`` wrapper."""

    def add_lazy_ir_module(self, jd: JITDylib, module: ThreadSafeModule) -> None:
        """Add a ``ThreadSafeModule`` through LLVM's ``LLLazyJIT::addLazyIRModule`` path."""

        self._add_lazy_ir_module(jd, module)

    def add_lazy_ir(self, jd: JITDylib, ir: str | bytes, *, source_name: str = "<lljit-lazy-ir>") -> None:
        """Parse and add LLVM IR lazily to ``jd``."""

        self._require_open()
        jd._require_open()
        error = ctypes.c_void_p()
        ok = native().lljit_lazy_engine_add_ir_to_jitdylib(
            self._handle,
            _as_bytes(jd.name, name="jitdylib"),
            _as_bytes(source_name, name="source_name"),
            _as_bytes(ir, name="ir"),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, f"failed to add lazy IR to JITDylib: {jd.name}")

    def add_lazy_bitcode(self, jd: JITDylib, bitcode: bytes, *, source_name: str = "<lljit-lazy-bitcode>") -> None:
        """Parse and add LLVM bitcode lazily to ``jd``."""

        self._require_open()
        jd._require_open()
        bitcode_bytes = _as_bytes(bitcode, name="bitcode")
        error = ctypes.c_void_p()
        ok = native().lljit_lazy_engine_add_bitcode_to_jitdylib(
            self._handle,
            _as_bytes(jd.name, name="jitdylib"),
            _as_bytes(source_name, name="source_name"),
            bitcode_bytes,
            len(bitcode_bytes),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, f"failed to add lazy bitcode to JITDylib: {jd.name}")


@dataclass(frozen=True)
class LLJITNotifyCreatedInfo:
    """Read-only snapshot passed to ``LLJITBuilder`` notify-created callbacks."""

    target_triple: str
    data_layout: DataLayout
    main_jitdylib_name: str

    def to_dict(self) -> dict[str, object]:
        return {
            "target_triple": self.target_triple,
            "data_layout": str(self.data_layout),
            "main_jitdylib_name": self.main_jitdylib_name,
        }


@dataclass(frozen=True)
class LLJITBuilderInfo:
    """Stable diagnostic snapshot of an ``LLJITBuilder`` configuration."""

    target_triple: str | None = None
    data_layout: str | None = None
    cpu: str | None = None
    features: str | None = None
    codegen_opt_level: int | None = None
    use_jitlink: bool | None = None
    link_process_symbols_by_default: bool | None = None
    num_compile_threads: int | None = None
    support_concurrent_compilation: bool | None = None
    platform_setup: str = "default"
    compile_function_creator: str = "default"
    pre_platform_eh_frame_registration_plugin: bool = False
    pre_platform_unwind_info_registration_plugin: bool = False
    process_symbols_jitdylib_setup: str = "default"
    lazy_compile_failure_addr: int | None = None
    lazy_partition_function: str = "default"
    has_jit_target_machine_builder: bool = False
    has_object_cache: bool = False
    has_ir_transform: bool = False
    has_object_transform: bool = False
    has_notify_created_callback: bool = False

    def to_dict(self) -> dict[str, object]:
        return {
            "target_triple": self.target_triple,
            "data_layout": self.data_layout,
            "cpu": self.cpu,
            "features": self.features,
            "codegen_opt_level": self.codegen_opt_level,
            "use_jitlink": self.use_jitlink,
            "link_process_symbols_by_default": self.link_process_symbols_by_default,
            "num_compile_threads": self.num_compile_threads,
            "support_concurrent_compilation": self.support_concurrent_compilation,
            "platform_setup": self.platform_setup,
            "compile_function_creator": self.compile_function_creator,
            "pre_platform_eh_frame_registration_plugin": self.pre_platform_eh_frame_registration_plugin,
            "pre_platform_unwind_info_registration_plugin": self.pre_platform_unwind_info_registration_plugin,
            "process_symbols_jitdylib_setup": self.process_symbols_jitdylib_setup,
            "lazy_compile_failure_addr": self.lazy_compile_failure_addr,
            "lazy_partition_function": self.lazy_partition_function,
            "has_jit_target_machine_builder": self.has_jit_target_machine_builder,
            "has_object_cache": self.has_object_cache,
            "has_ir_transform": self.has_ir_transform,
            "has_object_transform": self.has_object_transform,
            "has_notify_created_callback": self.has_notify_created_callback,
        }


class LLJITBuilder:
    """Builder for low-level ORC LLJIT wrappers."""

    def __init__(self) -> None:
        self._target_triple: str | None = None
        self._data_layout: str | None = None
        self._cpu: str | None = None
        self._features: str | None = None
        self._opt_level: int | None = None
        self._use_jitlink: bool | None = None
        self._process_symbols: bool | None = None
        self._num_compile_threads: int | None = None
        self._support_concurrent_compilation: bool | None = None
        self._platform_setup: str = "default"
        self._compile_function_creator: str = "default"
        self._pre_platform_eh_frame_registration_plugin = False
        self._pre_platform_unwind_info_registration_plugin = False
        self._process_symbols_jitdylib_setup = "default"
        self._lazy_compile_failure_addr: int | None = None
        self._lazy_partition_function: str = "default"
        self._jtmb: JITTargetMachineBuilder | None = None
        self._object_cache = None
        self._ir_transform = None
        self._object_transform = None
        self._notify_created = None

    def set_target_triple(self, triple: str) -> "LLJITBuilder":
        self._target_triple = triple
        return self

    def set_data_layout(self, data_layout: str | DataLayout | None) -> "LLJITBuilder":
        self._data_layout = None if data_layout is None else str(data_layout)
        return self

    def set_cpu(self, cpu: str) -> "LLJITBuilder":
        self._cpu = cpu
        return self

    def set_features(self, features: str) -> "LLJITBuilder":
        self._features = features
        return self

    def set_codegen_opt_level(self, opt_level: int) -> "LLJITBuilder":
        self._opt_level = int(opt_level)
        return self

    def set_jit_link_enabled(self, enabled: bool) -> "LLJITBuilder":
        self._use_jitlink = enabled
        return self

    def set_link_process_symbols_by_default(self, enabled: bool) -> "LLJITBuilder":
        self._process_symbols = bool(enabled)
        return self

    def set_process_symbols_jitdylib_setup(self, setup: str | None) -> "LLJITBuilder":
        """Select ProcessSymbols JITDylib setup policy: ``default`` or ``disabled``."""

        if setup is None:
            self._process_symbols_jitdylib_setup = "default"
            return self
        _enum_value(_PROCESS_SYMBOLS_JITDYLIB_SETUP, setup, name="process_symbols_jitdylib_setup")
        self._process_symbols_jitdylib_setup = setup
        return self

    def set_num_compile_threads(self, count: int) -> "LLJITBuilder":
        count = int(count)
        if count < 0:
            raise ValueError("compile thread count must be non-negative")
        self._num_compile_threads = count
        return self

    def set_support_concurrent_compilation(self, enabled: bool | None) -> "LLJITBuilder":
        self._support_concurrent_compilation = None if enabled is None else bool(enabled)
        return self

    def set_platform_setup(self, setup: str | None) -> "LLJITBuilder":
        """Select LLJIT platform setup policy: ``default``, ``generic``, or ``inactive``."""

        if setup is None:
            self._platform_setup = "default"
            return self
        _enum_value(_PLATFORM_SETUP, setup, name="platform_setup")
        self._platform_setup = setup
        return self

    def set_jit_target_machine_builder(self, jtmb: "JITTargetMachineBuilder") -> "LLJITBuilder":
        self._jtmb = jtmb
        return self

    def set_compile_function_creator(self, creator: str | None) -> "LLJITBuilder":
        """Select LLVM's compile-function creator policy: ``default``, ``simple``, or ``concurrent``."""

        if creator is None:
            self._compile_function_creator = "default"
            return self
        _enum_value(_COMPILE_FUNCTION_CREATOR, creator, name="compile_function_creator")
        self._compile_function_creator = creator
        return self

    def set_pre_platform_object_linking_plugins(
        self,
        *,
        eh_frame_registration: bool = False,
        unwind_info_registration: bool = False,
    ) -> "LLJITBuilder":
        """Install selected object-linking plugins before LLVM platform setup runs."""

        self._pre_platform_eh_frame_registration_plugin = bool(eh_frame_registration)
        self._pre_platform_unwind_info_registration_plugin = bool(unwind_info_registration)
        return self

    def set_object_cache(self, cache) -> "LLJITBuilder":
        self._object_cache = cache
        return self

    def set_ir_transform(self, transform) -> "LLJITBuilder":
        self._ir_transform = transform
        return self

    def set_object_transform(self, transform) -> "LLJITBuilder":
        self._object_transform = transform
        return self

    def set_notify_created(self, callback) -> "LLJITBuilder":
        """Register a read-only callback invoked after native ``LLJIT`` creation."""

        self._notify_created = callback
        return self

    def describe(self) -> LLJITBuilderInfo:
        """Return a stable diagnostic snapshot of the pending builder configuration."""

        return LLJITBuilderInfo(
            target_triple=self._target_triple,
            data_layout=self._data_layout,
            cpu=self._cpu,
            features=self._features,
            codegen_opt_level=self._opt_level,
            use_jitlink=self._use_jitlink,
            link_process_symbols_by_default=self._process_symbols,
            num_compile_threads=self._num_compile_threads,
            support_concurrent_compilation=self._support_concurrent_compilation,
            platform_setup=self._platform_setup,
            compile_function_creator=self._compile_function_creator,
            pre_platform_eh_frame_registration_plugin=self._pre_platform_eh_frame_registration_plugin,
            pre_platform_unwind_info_registration_plugin=self._pre_platform_unwind_info_registration_plugin,
            process_symbols_jitdylib_setup=self._process_symbols_jitdylib_setup,
            lazy_compile_failure_addr=self._lazy_compile_failure_addr,
            lazy_partition_function=self._lazy_partition_function,
            has_jit_target_machine_builder=self._jtmb is not None,
            has_object_cache=self._object_cache is not None,
            has_ir_transform=self._ir_transform is not None,
            has_object_transform=self._object_transform is not None,
            has_notify_created_callback=self._notify_created is not None,
        )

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

    def _notify_created_callback(self):
        notify_created = self._notify_created
        if notify_created is None:
            return None

        def _notify(target_triple, data_layout, main_jitdylib_name, output, _user_data) -> int:
            try:
                info = LLJITNotifyCreatedInfo(
                    target_triple=_decode_native_string(target_triple),
                    data_layout=DataLayout(_decode_native_string(data_layout)),
                    main_jitdylib_name=_decode_native_string(main_jitdylib_name),
                )
                result = notify_created(info)
                if result is False:
                    native().lljit_transform_output_set_error(
                        output,
                        b"LLJIT notify-created callback returned False",
                    )
                    return 0
                return 1
            except Exception as exc:
                message = str(exc) or exc.__class__.__name__
                native().lljit_transform_output_set_error(output, _as_bytes(message, name="error"))
                return 0

        return NotifyCreatedCallback(_notify)

    def _native_options(self) -> EngineOptions:
        return EngineOptions(
            _as_optional_bytes(self._target_triple, name="target_triple"),
            _as_optional_bytes(self._data_layout, name="data_layout"),
            _as_optional_bytes(self._cpu, name="cpu"),
            _as_optional_bytes(self._features, name="features"),
            -1 if self._opt_level is None else int(self._opt_level),
            -1 if self._use_jitlink is None else int(bool(self._use_jitlink)),
            -1 if self._process_symbols is None else int(bool(self._process_symbols)),
            -1 if self._num_compile_threads is None else int(self._num_compile_threads),
            -1 if self._support_concurrent_compilation is None else int(bool(self._support_concurrent_compilation)),
            _PLATFORM_SETUP[self._platform_setup],
            _COMPILE_FUNCTION_CREATOR[self._compile_function_creator],
            int(bool(self._pre_platform_eh_frame_registration_plugin)),
            int(bool(self._pre_platform_unwind_info_registration_plugin)),
            _PROCESS_SYMBOLS_JITDYLIB_SETUP[self._process_symbols_jitdylib_setup],
            0 if self._lazy_compile_failure_addr is None else int(self._lazy_compile_failure_addr),
            _LAZY_PARTITION_FUNCTION[self._lazy_partition_function],
        )

    def create(self) -> LLJIT:
        native_options = self._native_options()
        error = ctypes.c_void_p()
        object_cache_callbacks = self._object_cache_callbacks()
        notify_created_callback = self._notify_created_callback()
        if object_cache_callbacks is not None or notify_created_callback is not None:
            if object_cache_callbacks is not None:
                get_callback, notify_callback = object_cache_callbacks
            else:
                get_callback = ObjectCacheGetCallback()
                notify_callback = ObjectCacheNotifyCallback()
            if notify_created_callback is None:
                notify_created_callback = NotifyCreatedCallback()
            handle = native().lljit_engine_create_with_object_cache(
                ctypes.byref(native_options),
                self._jtmb._require_open() if self._jtmb is not None else None,
                get_callback,
                notify_callback,
                notify_created_callback,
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
        if notify_created_callback is not None:
            jit._notify_created_callback = notify_created_callback
        if self._ir_transform is not None:
            jit.set_ir_transform(self._ir_transform)
        if self._object_transform is not None:
            jit.set_object_transform(self._object_transform)
        return jit


class LLLazyJITBuilder(LLJITBuilder):
    """Builder for low-level ORC ``LLLazyJIT`` wrappers."""

    def set_lazy_compile_failure_addr(self, address: int | None) -> "LLLazyJITBuilder":
        """Set LLVM's lazy-compile failure address, or ``None`` for LLVM's default."""

        if address is None:
            self._lazy_compile_failure_addr = None
            return self
        address = int(address)
        if address < 0:
            raise ValueError("lazy compile failure address must be non-negative")
        self._lazy_compile_failure_addr = address
        return self

    def set_lazy_partition_function(self, partition_function: str | None) -> "LLLazyJITBuilder":
        """Select LLVM's lazy IR partition function.

        Supported values are ``default``, ``compile-requested``, and
        ``compile-whole-module``. ``default`` leaves LLVM's current LLLazyJIT
        default in place.
        """

        if partition_function is None:
            self._lazy_partition_function = "default"
            return self
        _enum_value(_LAZY_PARTITION_FUNCTION, partition_function, name="lazy_partition_function")
        self._lazy_partition_function = partition_function
        return self

    def create(self) -> LLLazyJIT:
        native_options = self._native_options()
        object_cache_callbacks = self._object_cache_callbacks()
        notify_created_callback = self._notify_created_callback()
        if notify_created_callback is None:
            notify_created_callback = NotifyCreatedCallback()
        error = ctypes.c_void_p()
        if object_cache_callbacks is not None:
            get_callback, notify_callback = object_cache_callbacks
            handle = native().lljit_lazy_engine_create_with_object_cache(
                ctypes.byref(native_options),
                self._jtmb._require_open() if self._jtmb is not None else None,
                get_callback,
                notify_callback,
                notify_created_callback,
                None,
                ctypes.byref(error),
            )
        else:
            handle = native().lljit_lazy_engine_create(
                ctypes.byref(native_options),
                self._jtmb._require_open() if self._jtmb is not None else None,
                notify_created_callback,
                None,
                ctypes.byref(error),
            )
        if not handle:
            _raise_native(error, "failed to create LLLazyJIT engine")
        jit = LLLazyJIT(handle)
        if object_cache_callbacks is not None:
            jit._object_cache = self._object_cache
            jit._object_cache_get_callback = object_cache_callbacks[0]
            jit._object_cache_notify_callback = object_cache_callbacks[1]
        if self._notify_created is not None:
            jit._notify_created_callback = notify_created_callback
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
        attached_jitdylib = self._attached_jitdylib
        if attached_jitdylib is not None and self in attached_jitdylib._generators:
            attached_jitdylib._generators.remove(self)
        self._closed = True
        self._handle = ctypes.c_void_p()
        self._attached_jitdylib = None
        if hasattr(self, "_predicate_callback"):
            self._predicate_callback = None
        if hasattr(self, "_callback"):
            self._callback = None

    def close(self) -> None:
        if self._handle:
            native().lljit_definition_generator_destroy(self._handle)
            self._handle = ctypes.c_void_p()
        self._closed = True
        self._attached_jitdylib = None
        if hasattr(self, "_predicate_callback"):
            self._predicate_callback = None
        if hasattr(self, "_callback"):
            self._callback = None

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


class ReexportsGenerator(DefinitionGenerator):
    """Generator that lazily reexports symbols from another ``JITDylib``."""

    def __init__(
        self,
        source: JITDylib,
        *,
        source_lookup_flags: str = JITDylibLookupFlags.MATCH_EXPORTED_SYMBOLS_ONLY,
        predicate=None,
    ) -> None:
        super().__init__()
        self.source = source
        self.source_lookup_flags = source_lookup_flags
        self.predicate = predicate
        self._predicate_callback = None

    def attach(self, jd: JITDylib) -> None:
        if self._handle:
            raise InvalidStateError("DefinitionGenerator is already attached")
        source_flags = _jitdylib_lookup_flags_value(self.source_lookup_flags)
        predicate_callback = DynamicLibrarySymbolPredicateCallback()
        if self.predicate is not None:
            def _predicate(symbol_name, _user_data) -> int:
                try:
                    return 1 if self.predicate(_decode_native_string(symbol_name)) else 0
                except Exception:
                    return 0

            predicate_callback = DynamicLibrarySymbolPredicateCallback(_predicate)
        error = ctypes.c_void_p()
        handle = native().lljit_jitdylib_add_reexports_generator(
            jd._require_open(),
            self.source._require_open(),
            source_flags,
            predicate_callback,
            None,
            ctypes.byref(error),
        )
        if not handle:
            _raise_native(error, "failed to add reexports generator")
        self._handle = ctypes.c_void_p(handle)
        self._attached_jitdylib = jd
        self._predicate_callback = predicate_callback
        self._closed = False


class StaticLibraryDefinitionGenerator(DefinitionGenerator):
    """Generator that loads archive members from a static library on demand."""

    def __init__(self, archive: bytes | str, *, archive_name: str | None = None) -> None:
        super().__init__()
        self.archive = archive
        self.archive_name = archive_name

    def attach(self, jd: JITDylib) -> None:
        if self._handle:
            raise InvalidStateError("DefinitionGenerator is already attached")
        error = ctypes.c_void_p()
        if isinstance(self.archive, bytes):
            handle = native().lljit_jitdylib_add_static_library_generator(
                jd._require_open(),
                _as_optional_bytes(self.archive_name, name="archive_name"),
                self.archive,
                len(self.archive),
                ctypes.byref(error),
            )
            fallback = "failed to add static-library generator from archive bytes"
        else:
            handle = native().lljit_jitdylib_add_static_library_generator_file(
                jd._require_open(),
                _as_bytes(self.archive, name="archive"),
                ctypes.byref(error),
            )
            fallback = f"failed to add static-library generator: {self.archive}"
        if not handle:
            _raise_native(error, fallback)
        self._handle = ctypes.c_void_p(handle)
        self._attached_jitdylib = jd
        self._closed = False


class _ContinueLookupResult:
    pass


_CONTINUE_LOOKUP = _ContinueLookupResult()


@dataclass(frozen=True)
class DefinitionGeneratorContext:
    """Context passed to a Python-backed ORC ``DefinitionGenerator`` callback."""

    jitdylib: JITDylib
    symbols: tuple[str, ...]
    symbol_lookup_flags: dict[str, str]
    lookup_kind: str
    jitdylib_lookup_flags: str

    @property
    def required_symbols(self) -> tuple[str, ...]:
        """Return symbols requested with ``RequiredSymbol`` lookup flags."""

        return tuple(symbol for symbol in self.symbols if self.is_required(symbol))

    @property
    def weakly_referenced_symbols(self) -> tuple[str, ...]:
        """Return symbols requested with ``WeaklyReferencedSymbol`` lookup flags."""

        return tuple(symbol for symbol in self.symbols if self.is_weakly_referenced(symbol))

    def is_weakly_referenced(self, symbol: str) -> bool:
        return self.symbol_lookup_flags.get(symbol) == SymbolLookupFlags.WEAKLY_REFERENCED

    def is_required(self, symbol: str) -> bool:
        return self.symbol_lookup_flags.get(symbol) == SymbolLookupFlags.REQUIRED

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-friendly callback context snapshot."""

        return {
            "jitdylib": self.jitdylib.name,
            "symbols": self.symbols,
            "symbol_lookup_flags": dict(self.symbol_lookup_flags),
            "required_symbols": self.required_symbols,
            "weakly_referenced_symbols": self.weakly_referenced_symbols,
            "lookup_kind": self.lookup_kind,
            "jitdylib_lookup_flags": self.jitdylib_lookup_flags,
        }

    def define_absolute_symbol(self, name: str, address: int, flags: JITSymbolFlags | None = None) -> ResourceTracker:
        """Define one absolute symbol in the generator target JITDylib."""

        symbol = int(address) if flags is None else JITEvaluatedSymbol(int(address), flags)
        return self.define_absolute_symbols({name: symbol})

    def define_absolute_symbols(self, symbols) -> ResourceTracker:
        """Define absolute symbols in the generator target JITDylib without additional mangling."""

        return self.jitdylib.define_absolute_symbols(dict(symbols), mangle=False)

    def continue_lookup(self):
        """Decline this lookup request so later generators or link-order entries can handle it."""

        return _CONTINUE_LOOKUP


class CustomDefinitionGenerator(DefinitionGenerator):
    """Synchronous Python callback definition generator."""

    def __init__(self, callback) -> None:
        super().__init__()
        self.callback = callback
        self._callback = None

    def attach(self, jd: JITDylib) -> None:
        if self._handle:
            raise InvalidStateError("DefinitionGenerator is already attached")

        def _callback(symbols, flags, count, lookup_kind, jitdylib_lookup_flags, output, _user_data) -> int:
            try:
                symbol_names = tuple(_decode_native_string(symbols[index]) for index in range(int(count)))
                flag_map = {
                    symbol: (
                        SymbolLookupFlags.WEAKLY_REFERENCED
                        if int(flags[index]) == 1
                        else SymbolLookupFlags.REQUIRED
                    )
                    for index, symbol in enumerate(symbol_names)
                }
                context = DefinitionGeneratorContext(
                    jitdylib=jd,
                    symbols=symbol_names,
                    symbol_lookup_flags=flag_map,
                    lookup_kind=LookupKind.DLSYM if int(lookup_kind) == 1 else LookupKind.STATIC,
                    jitdylib_lookup_flags=(
                        JITDylibLookupFlags.MATCH_ALL_SYMBOLS
                        if int(jitdylib_lookup_flags) == 1
                        else JITDylibLookupFlags.MATCH_EXPORTED_SYMBOLS_ONLY
                    ),
                )
                generated = self.callback(context)
                if generated is _CONTINUE_LOOKUP:
                    return 1
                if generated is not None:
                    jd.define_absolute_symbols(dict(generated), mangle=False)
                return 1
            except Exception as exc:
                message = str(exc) or exc.__class__.__name__
                native().lljit_transform_output_set_error(output, _as_bytes(message, name="error"))
                return 0

        callback = DefinitionGeneratorCallback(_callback)
        error = ctypes.c_void_p()
        handle = native().lljit_jitdylib_add_callback_generator(
            jd._require_open(),
            callback,
            None,
            ctypes.byref(error),
        )
        if not handle:
            _raise_native(error, "failed to add callback DefinitionGenerator")
        self._handle = ctypes.c_void_p(handle)
        self._attached_jitdylib = jd
        self._callback = callback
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


def generator_from_callback(callback) -> CustomDefinitionGenerator:
    return CustomDefinitionGenerator(callback)


def generator_for_reexports(
    source: JITDylib,
    *,
    source_lookup_flags: str = JITDylibLookupFlags.MATCH_EXPORTED_SYMBOLS_ONLY,
    predicate=None,
) -> ReexportsGenerator:
    return ReexportsGenerator(source, source_lookup_flags=source_lookup_flags, predicate=predicate)


def generator_for_static_library(
    archive: bytes | str,
    *,
    archive_name: str | None = None,
) -> StaticLibraryDefinitionGenerator:
    return StaticLibraryDefinitionGenerator(archive, archive_name=archive_name)


__all__ = [
    "AbsoluteSymbolsMaterializationUnit",
    "AliasMaterializationUnit",
    "BasicIRLayerMaterializationUnit",
    "BasicObjectLayerMaterializationUnit",
    "DataLayout",
    "CtorDtorRunner",
    "CustomMaterializationUnit",
    "CustomDefinitionGenerator",
    "DefinitionGenerator",
    "DefinitionGeneratorContext",
    "DynamicLibrarySearchGenerator",
    "ExecutionSession",
    "IRCompiler",
    "IRLayerInfo",
    "IRLayer",
    "IRManglingOptions",
    "JITDylib",
    "JITDylibLookupFlags",
    "JITEvaluatedSymbol",
    "JITSymbolFlags",
    "JITTargetMachineBuilder",
    "LLJIT",
    "LLJITBuilder",
    "LLJITBuilderInfo",
    "LLJITNotifyCreatedInfo",
    "LLLazyJIT",
    "LLLazyJITBuilder",
    "LocalCXXRuntimeOverrides",
    "LocalIndirectStubsManager",
    "LocalLazyCallThroughManager",
    "LookupKind",
    "MangleAndInterner",
    "LazyAbsoluteSymbolsMaterializationUnit",
    "LazyReexportsMaterializationUnit",
    "MaterializationUnit",
    "MaterializationUnitInfo",
    "MaterializationResponsibility",
    "MCTargetOptions",
    "ObjectLayer",
    "ObjectLayerInfo",
    "ObjectLayerPluginCapabilities",
    "ObjectLinkingLayerPlugin",
    "ReexportsMaterializationUnit",
    "ReexportsGenerator",
    "ResourceManager",
    "ResourceRemoveContext",
    "ResourceTracker",
    "ResourceTransferContext",
    "SymbolLookupFlags",
    "SymbolState",
    "StaticLibraryDefinitionGenerator",
    "TargetOptions",
    "ThreadSafeContext",
    "ThreadSafeModule",
    "generator_for_current_process",
    "generator_for_dynamic_library",
    "generator_for_reexports",
    "generator_for_static_library",
    "generator_from_callback",
    "parse_bitcode",
    "parse_ir",
]
