"""LLJIT engines and builders."""

from __future__ import annotations

from lljit.orc._common import (
    DataLayout,
    EngineOptions,
    IRTransformCallback,
    InvalidStateError,
    JITDylibLookupFlags,
    JITEvaluatedSymbol,
    JITSymbolFlags,
    LookupKind,
    NotifyCreatedCallback,
    ObjectCacheGetCallback,
    ObjectCacheNotifyCallback,
    ObjectTransformCallback,
    SymbolLookupFlags,
    SymbolNotFoundError,
    SymbolState,
    _COMPILE_FUNCTION_CREATOR,
    _LAZY_PARTITION_FUNCTION,
    _LOOKUP_KIND,
    _PLATFORM_SETUP,
    _PROCESS_SYMBOLS_JITDYLIB_SETUP,
    _SYMBOL_STATE,
    _as_bytes,
    _as_optional_bytes,
    _decode_native_string,
    _enum_value,
    _jitdylib_lookup_flags_value,
    _raise_native,
    _symbol_from_native_result,
    _symbol_lookup_flags_value,
    _take_error,
    _take_string_result,
    ctypes,
    dataclass,
    exception_type_for_error_kind,
    json,
    native,
    take_error,
)
from lljit.orc._core import (
    ExecutionSession,
    JITTargetMachineBuilder,
    MaterializationUnit,
    ResourceManager,
    ResourceTracker,
)
from lljit.orc._layers import (
    IRLayer,
    ObjectLayer,
)
from lljit.orc._dylib import (
    JITDylib,
    LocalLazyCallThroughManager,
)
from lljit.orc._target import (
    ThreadSafeModule,
)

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
