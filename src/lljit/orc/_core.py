"""Materialization, session, resources, and generators."""

from __future__ import annotations

from lljit.orc._common import (
    DataLayout,
    DefinitionGeneratorCallback,
    DynamicLibrarySymbolPredicateCallback,
    ErrorReporterCallback,
    InvalidStateError,
    JITDylibLookupFlags,
    JITEvaluatedSymbol,
    JITSymbolFlags,
    LLVMError,
    LookupKind,
    ResourceManagerRemoveCallback,
    ResourceManagerTransferCallback,
    SymbolLookupFlags,
    _as_bytes,
    _as_optional_bytes,
    _decode_native_string,
    _delegate_materialization_absolute_symbol,
    _jitdylib_lookup_flags_value,
    _materialization_result_flags,
    _materialization_result_strings,
    _native_string_array,
    _raise_native,
    _raw_symbol_flags,
    _set_materialization_absolute_symbol,
    _take_error,
    _take_string_result,
    ctypes,
    dataclass,
    field,
    native,
)
from lljit.orc._target import (
    TargetOptions,
    ThreadSafeModule,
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
