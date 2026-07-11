"""JITDylib and indirection primitives."""

from __future__ import annotations

from lljit.orc._common import (
    AbsoluteDiscardCallback,
    AbsoluteMaterializationCallback,
    InvalidStateError,
    JITEvaluatedSymbol,
    JITSymbolFlags,
    LLVMError,
    LazyCallThroughNotifyResolvedCallback,
    _as_bytes,
    _as_optional_bytes,
    _decode_native_string,
    _materialization_result_flags,
    _materialization_result_strings,
    _native_alias_arrays,
    _native_alias_arrays_with_flags,
    _raise_native,
    _raw_symbol_flags,
    _set_materialization_absolute_symbol,
    _symbol_from_native_result,
    _take_string_result,
    ctypes,
    exception_type_for_error_kind,
    native,
    take_error,
)
from lljit.orc._core import (
    DefinitionGenerator,
    MaterializationContext,
    MaterializationUnit,
    ResourceTracker,
    _materialization_context_from_result,
)
from lljit.orc._target import (
    IRManglingOptions,
    ThreadSafeModule,
)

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
