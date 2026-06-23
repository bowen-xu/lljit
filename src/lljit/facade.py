"""Stable Python facade for LLJIT workflows."""

from __future__ import annotations

import ctypes
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

from ._loader import EngineOptions, native, take_error, take_error_message
from .errors import (
    InvalidStateError,
    LLVMError,
    LinkError,
    SymbolNotFoundError,
    UncaughtJITExceptionError,
    exception_type_for_error_kind,
)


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


def _require_live_owner(owner: object) -> None:
    if bool(getattr(owner, "closed", False)):
        raise InvalidStateError("JIT callable owner is closed")


@dataclass(frozen=True)
class LLJITOptions:
    """Options for constructing an LLJIT engine.

    ``use_jitlink`` is wired through to the native builder, but EH capability
    probing remains conservative until platform-specific validation lands.
    """

    target_triple: str | None = None
    cpu: str | None = None
    features: str | None = None
    opt_level: int | None = None
    use_jitlink: bool | None = None
    process_symbols: bool = False
    auto_mangle: bool = True


@dataclass(frozen=True)
class EHCapabilities:
    """Runtime EH and unwind capability report for an engine."""

    jitlink_enabled: bool
    supports_eh_frame_registration: bool
    supports_platform_unwind: bool
    supports_native_throw_through_jit: bool
    platform_abi: str


@dataclass(frozen=True)
class JITFunction:
    """Owner-retaining wrapper around a no-throw JIT function pointer."""

    symbol: str | None
    address: int
    owner: object
    restype: object
    argtypes: tuple[object, ...]
    no_throw: bool = True

    def __post_init__(self) -> None:
        fn_type = ctypes.CFUNCTYPE(self.restype, *self.argtypes)
        object.__setattr__(self, "_ctype_fn", fn_type(self.address))

    def __call__(self, *args):
        _require_live_owner(self.owner)
        return self._ctype_fn(*args)

    def as_ctypes(self):
        """Return the underlying ctypes callable."""

        return self._ctype_fn


@dataclass(frozen=True)
class EntrySignature:
    """Supported native safe-entry signature."""

    result: str
    args: tuple[str, ...] = ()

    @staticmethod
    def void_0() -> "EntrySignature":
        return EntrySignature("void", ())

    @staticmethod
    def i32_0() -> "EntrySignature":
        return EntrySignature("i32", ())

    @staticmethod
    def i64_0() -> "EntrySignature":
        return EntrySignature("i64", ())

    @staticmethod
    def i64_i64() -> "EntrySignature":
        return EntrySignature("i64", ("i64",))

    @staticmethod
    def i64_i64_i64() -> "EntrySignature":
        return EntrySignature("i64", ("i64", "i64"))

    @staticmethod
    def ptr_0() -> "EntrySignature":
        return EntrySignature("ptr", ())


@dataclass(frozen=True)
class EntryResult:
    """Result returned by a native safe-entry wrapper."""

    ok: bool
    value: object | None = None
    uncaught_exception: bool = False
    error: LLVMError | None = None
    raw_status: int = 0

    def unwrap(self):
        """Return the value or raise the captured error."""

        if self.ok:
            return self.value
        if self.uncaught_exception:
            raise UncaughtJITExceptionError(str(self.error) if self.error else "uncaught JIT exception")
        if self.error:
            raise self.error
        raise LLVMError("JIT entry call failed")


@dataclass(frozen=True)
class EntryFunction:
    """Owner-retaining safe-entry wrapper for may-throw JIT entrypoints."""

    symbol: str | None
    address: int
    owner: object
    signature: EntrySignature

    def __call__(self, *args) -> EntryResult:
        _require_live_owner(self.owner)
        lib = native()
        result: object
        if self.signature == EntrySignature.void_0():
            if args:
                raise TypeError("void_0 entry expects no arguments")
            result = lib.lljit_call_void_0_catching(self.address)
            return _entry_result(result, None)
        if self.signature == EntrySignature.i32_0():
            if args:
                raise TypeError("i32_0 entry expects no arguments")
            result = lib.lljit_call_i32_0_catching(self.address)
            return _entry_result(result, int(result.value))
        if self.signature == EntrySignature.i64_0():
            if args:
                raise TypeError("i64_0 entry expects no arguments")
            result = lib.lljit_call_i64_0_catching(self.address)
            return _entry_result(result, int(result.value))
        if self.signature == EntrySignature.ptr_0():
            if args:
                raise TypeError("ptr_0 entry expects no arguments")
            result = lib.lljit_call_ptr_0_catching(self.address)
            return _entry_result(result, int(result.value))
        if self.signature == EntrySignature.i64_i64():
            if len(args) != 1:
                raise TypeError("i64_i64 entry expects one argument")
            result = lib.lljit_call_i64_i64_catching(self.address, int(args[0]))
            return _entry_result(result, int(result.value))
        if self.signature == EntrySignature.i64_i64_i64():
            if len(args) != 2:
                raise TypeError("i64_i64_i64 entry expects two arguments")
            result = lib.lljit_call_i64_i64_i64_catching(self.address, int(args[0]), int(args[1]))
            return _entry_result(result, int(result.value))
        raise NotImplementedError(f"unsupported entry signature: {self.signature}")

    def call_or_raise(self, *args):
        """Call the entrypoint and return its value or raise on failure."""

        return self(*args).unwrap()


def _entry_result(native_result, value: object | None) -> EntryResult:
    if native_result.error:
        message, kind = take_error(native_result.error)
        error_type = exception_type_for_error_kind(kind)
        error = error_type(message)
    else:
        error = None
    return EntryResult(
        ok=bool(native_result.ok),
        value=value if native_result.ok else None,
        uncaught_exception=bool(native_result.uncaught_exception),
        error=error,
        raw_status=int(native_result.ok),
    )


class RuntimeLibrary:
    """Handle for a runtime dynamic library attached to a JIT library."""

    def __init__(self, path: str, owner: object) -> None:
        self.path = path
        self.owner = owner


class Library:
    """High-level wrapper around a named ORC JITDylib."""

    def __init__(self, engine: "LLJIT", name: str, jitdylib_handle: int) -> None:
        self._engine = engine
        self._name = name
        self._jitdylib_handle = ctypes.c_void_p(jitdylib_handle)
        self._resource_tracker_handle = ctypes.c_void_p()
        self._closed = False
        self._create_resource_tracker()

    @property
    def name(self) -> str:
        return self._name

    @property
    def closed(self) -> bool:
        return self._closed or self._engine.closed

    @property
    def engine(self) -> "LLJIT":
        return self._engine

    def _require_open(self) -> None:
        if self.closed:
            raise InvalidStateError(f"JIT library is closed: {self._name}")

    def _require_jitdylib(self) -> ctypes.c_void_p:
        self._require_open()
        if not self._jitdylib_handle:
            raise InvalidStateError(f"JIT library has no native JITDylib handle: {self._name}")
        return self._jitdylib_handle

    def _require_tracker(self) -> ctypes.c_void_p:
        self._require_open()
        if not self._resource_tracker_handle:
            raise InvalidStateError(f"JIT library has no resource tracker: {self._name}")
        return self._resource_tracker_handle

    def _create_resource_tracker(self) -> None:
        error = ctypes.c_void_p()
        handle = native().lljit_jitdylib_create_resource_tracker(self._jitdylib_handle, ctypes.byref(error))
        if not handle:
            _raise_native(error, f"failed to create ResourceTracker for library: {self._name}")
        self._resource_tracker_handle = ctypes.c_void_p(handle)

    def add_ir(self, ir: str | bytes, *, verify: bool = True) -> "Library":
        """Add textual LLVM IR to this library.

        The resulting symbols remain valid while this library and its owning
        engine remain alive. ``verify`` is reserved for a future verifier toggle.
        """

        del verify
        self._require_open()
        self._engine._add_ir_to_library(self, self._name, ir)
        return self

    def add_bitcode(self, data: bytes) -> "Library":
        self._require_open()
        self._engine._add_bitcode_to_library(self, self._name, data)
        return self

    def add_object(self, data: bytes) -> "Library":
        self._require_open()
        self._engine._add_object_to_library(self, self._name, data)
        return self

    def add_object_file(self, path: str) -> "Library":
        self._require_open()
        self._engine._add_object_file_to_library(self, path)
        return self

    def link_static_library(self, archive: bytes | str, *, archive_name: str | None = None) -> "Library":
        self._require_open()
        self._engine._link_static_library_to_library(self, archive, archive_name=archive_name)
        return self

    def add_symbol(
        self,
        name: str,
        address: int,
        *,
        exported: bool = True,
        weak: bool = False,
        mangle: bool | None = None,
    ) -> None:
        self._require_open()
        self._engine.add_symbol(name, address, library=self, exported=exported, weak=weak, mangle=mangle)

    def add_symbols(
        self,
        symbols: Mapping[str, int],
        *,
        exported: bool = True,
        mangle: bool | None = None,
    ) -> None:
        self._require_open()
        self._engine.add_symbols(symbols, library=self, exported=exported, mangle=mangle)

    def add_process_symbols(self, *, global_prefix: str | None = None) -> None:
        self._require_open()
        self._engine.add_process_symbols(library=self, global_prefix=global_prefix)

    def load_dynamic_library(self, path: str, *, global_prefix: str | None = None) -> RuntimeLibrary:
        self._require_open()
        return self._engine.load_dynamic_library(path, library=self, global_prefix=global_prefix)

    def set_link_order(
        self,
        link_against: list[str | "Library"],
        *,
        link_against_self_first: bool = True,
    ) -> None:
        self._require_open()
        self._engine._set_library_link_order(
            self,
            link_against,
            link_against_self_first=link_against_self_first,
        )

    def get_link_order(self) -> list[str]:
        self._require_open()
        return self._engine._get_library_link_order(self)

    def lookup(self, symbol: str, *, mangle: bool | None = None) -> int:
        self._require_open()
        return self._engine.lookup(symbol, library=self, mangle=mangle)

    def lookup_many(self, symbols: list[str], *, mangle: bool | None = None) -> dict[str, int]:
        return {symbol: self.lookup(symbol, mangle=mangle) for symbol in symbols}

    def find_symbol(self, symbol: str, *, mangle: bool | None = None) -> int | None:
        try:
            return self.lookup(symbol, mangle=mangle)
        except SymbolNotFoundError:
            return None

    def function(self, symbol: str, restype, argtypes, *, mangle: bool | None = None) -> JITFunction:
        return JITFunction(symbol, self.lookup(symbol, mangle=mangle), self, restype, tuple(argtypes))

    def entry_function(self, symbol: str, signature: EntrySignature, *, mangle: bool | None = None) -> EntryFunction:
        return EntryFunction(symbol, self.lookup(symbol, mangle=mangle), self, signature)

    def unload(self) -> None:
        """Remove resources owned by this library's ResourceTracker."""

        if self._closed:
            return
        error = ctypes.c_void_p()
        ok = native().lljit_resource_tracker_remove(self._require_tracker(), ctypes.byref(error))
        if not ok:
            _raise_native(error, f"failed to unload JIT library: {self._name}")
        self._dispose_native_handles()
        self._closed = True

    def _dispose_native_handles(self) -> None:
        if self._resource_tracker_handle:
            native().lljit_resource_tracker_destroy(self._resource_tracker_handle)
            self._resource_tracker_handle = ctypes.c_void_p()
        if self._jitdylib_handle:
            native().lljit_jitdylib_destroy(self._jitdylib_handle)
            self._jitdylib_handle = ctypes.c_void_p()


class LLJIT:
    """High-level LLJIT facade.

    No-throw functions can be called through :meth:`function`. Entry points that
    may throw across JIT frames should use :meth:`entry_function`, which enters
    through a native catching wrapper instead of a Python ``ctypes`` frame.
    """

    def __init__(
        self,
        options: LLJITOptions | None = None,
        *,
        target_triple: str | None = None,
        cpu: str | None = None,
        features: str | None = None,
        opt_level: int | None = None,
        use_jitlink: bool | None = None,
        process_symbols: bool | None = None,
        auto_mangle: bool | None = None,
    ) -> None:
        if options is None:
            options = LLJITOptions()
        options = LLJITOptions(
            target_triple=target_triple if target_triple is not None else options.target_triple,
            cpu=cpu if cpu is not None else options.cpu,
            features=features if features is not None else options.features,
            opt_level=opt_level if opt_level is not None else options.opt_level,
            use_jitlink=use_jitlink if use_jitlink is not None else options.use_jitlink,
            process_symbols=options.process_symbols if process_symbols is None else bool(process_symbols),
            auto_mangle=options.auto_mangle if auto_mangle is None else bool(auto_mangle),
        )
        self._options = options
        self._auto_mangle = options.auto_mangle
        native_options = EngineOptions(
            _as_optional_bytes(options.target_triple, name="target_triple"),
            None,
            _as_optional_bytes(options.cpu, name="cpu"),
            _as_optional_bytes(options.features, name="features"),
            -1 if options.opt_level is None else int(options.opt_level),
            -1 if options.use_jitlink is None else int(bool(options.use_jitlink)),
            1 if options.process_symbols else -1,
            -1,
            -1,
            -1,
            2,
            0,
            0,
            1,
            0,
            0,
        )
        error = ctypes.c_void_p()
        handle = native().lljit_engine_create_with_options(ctypes.byref(native_options), ctypes.byref(error))
        if not handle:
            _raise_native(error, "failed to create LLJIT engine")
        self._handle = ctypes.c_void_p(handle)
        self._closed = False
        self._libraries: dict[str, Library] = {}
        error = ctypes.c_void_p()
        main_jitdylib = native().lljit_engine_main_jitdylib(self._handle, ctypes.byref(error))
        if not main_jitdylib:
            native().lljit_engine_destroy(self._handle)
            self._handle = ctypes.c_void_p()
            _raise_native(error, "failed to get main JITDylib")
        self._registered_symbols: list[dict[str, object]] = []
        self._main_library = Library(
            self,
            self._decode(native().lljit_engine_main_jitdylib_name(self._handle)),
            main_jitdylib,
        )
        self._libraries[self._main_library.name] = self._main_library

    def __enter__(self) -> "LLJIT":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    @staticmethod
    def _decode(value: bytes | None) -> str:
        return "" if value is None else value.decode("utf-8")

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def options(self) -> LLJITOptions:
        """Return the effective construction options after keyword overrides."""

        return self._options

    @property
    def target_triple(self) -> str:
        handle = self._require_open()
        return self._decode(native().lljit_engine_target_triple(handle))

    @property
    def data_layout(self) -> str:
        handle = self._require_open()
        return self._decode(native().lljit_engine_data_layout(handle))

    @property
    def main_library(self) -> Library:
        self._require_open()
        return self._main_library

    def _require_open(self) -> ctypes.c_void_p:
        if self._closed or not self._handle:
            raise InvalidStateError("LLJIT engine is closed")
        return self._handle

    def _library_name_arg(self, library: str | Library | None) -> bytes | None:
        if library is None:
            return None
        if isinstance(library, Library):
            library._require_open()
            return _as_bytes(library.name, name="library")
        return _as_bytes(library, name="library")

    def _resolve_library(self, library: str | Library | None) -> Library:
        if library is None:
            return self._main_library
        if isinstance(library, Library):
            library._require_open()
            return library
        return self.get_library(library)

    def list_libraries(self) -> list[str]:
        self._require_open()
        return [name for name, library in self._libraries.items() if not library.closed]

    def create_library(
        self,
        name: str,
        *,
        link_against: list[str | Library] | None = None,
        replace: bool = False,
    ) -> Library:
        """Create a named JITDylib."""

        self._require_open()
        existing = self._libraries.get(name)
        if existing is not None:
            if not replace and not existing.closed:
                raise InvalidStateError(f"JIT library already exists: {name}")
            if not existing.closed:
                existing.unload()
            error = ctypes.c_void_p()
            handle = native().lljit_engine_get_jitdylib_handle(
                self._handle,
                _as_bytes(name, name="name"),
                ctypes.byref(error),
            )
            if not handle:
                _raise_native(error, f"failed to get JIT library: {name}")
            library = Library(self, name, handle)
            self._libraries[name] = library
            if link_against is not None:
                library.set_link_order(link_against)
            return library
        error = ctypes.c_void_p()
        handle = native().lljit_engine_create_jitdylib_handle(
            self._handle,
            _as_bytes(name, name="name"),
            ctypes.byref(error),
        )
        if not handle:
            _raise_native(error, f"failed to create JIT library: {name}")
        library = Library(self, name, handle)
        self._libraries[name] = library
        if link_against is not None:
            library.set_link_order(link_against)
        return library

    def get_library(self, name: str) -> Library:
        self._require_open()
        library = self._libraries.get(name)
        if library is None or library.closed:
            raise InvalidStateError(f"JIT library not found: {name}")
        return library

    def remove_library(self, name: str | Library) -> None:
        library = name if isinstance(name, Library) else self.get_library(name)
        library.unload()

    def _set_library_link_order(
        self,
        library: Library,
        link_against: list[str | Library],
        *,
        link_against_self_first: bool = True,
    ) -> None:
        self._require_open()
        library._require_open()
        targets = [self._resolve_library(target) for target in link_against]
        handles = (ctypes.c_void_p * len(targets))()
        for index, target in enumerate(targets):
            handles[index] = target._require_jitdylib()
        error = ctypes.c_void_p()
        ok = native().lljit_jitdylib_set_link_order(
            library._require_jitdylib(),
            handles,
            len(targets),
            int(bool(link_against_self_first)),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, f"failed to set JIT library link order: {library.name}")

    def _get_library_link_order(self, library: Library) -> list[str]:
        self._require_open()
        library._require_open()
        value = native().lljit_jitdylib_link_order_names(library._require_jitdylib())
        text = "" if value is None else value.decode("utf-8")
        return [name for name in text.split(",") if name]

    def add_ir(
        self,
        name: str,
        ir: str | bytes,
        *,
        library: str | Library | None = None,
        verify: bool = True,
    ) -> Library:
        target = self._resolve_library(library)
        self._add_ir_to_library(target, name, ir, verify=verify)
        return target

    def add_bitcode(
        self,
        name: str,
        data: bytes,
        *,
        library: str | Library | None = None,
    ) -> Library:
        target = self._resolve_library(library)
        self._add_bitcode_to_library(target, name, data)
        return target

    def add_object(
        self,
        name: str,
        data: bytes,
        *,
        library: str | Library | None = None,
    ) -> Library:
        target = self._resolve_library(library)
        self._add_object_to_library(target, name, data)
        return target

    def add_object_file(
        self,
        name: str,
        path: str,
        *,
        library: str | Library | None = None,
    ) -> Library:
        del name
        target = self._resolve_library(library)
        self._add_object_file_to_library(target, path)
        return target

    def link_static_library(
        self,
        archive: bytes | str,
        *,
        library: str | Library | None = None,
        archive_name: str | None = None,
    ) -> Library:
        target = self._resolve_library(library)
        self._link_static_library_to_library(target, archive, archive_name=archive_name)
        return target

    def _add_ir_to_library(self, library: Library, name: str, ir: str | bytes, *, verify: bool = True) -> None:
        del verify
        self._require_open()
        error = ctypes.c_void_p()
        ok = native().lljit_jitdylib_add_ir(
            library._require_jitdylib(),
            _as_bytes(name, name="name"),
            _as_bytes(ir, name="ir"),
            library._require_tracker(),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to add LLVM IR module")

    def _add_bitcode_to_library(self, library: Library, name: str, data: bytes) -> None:
        self._require_open()
        error = ctypes.c_void_p()
        payload = _as_bytes(data, name="data")
        ok = native().lljit_jitdylib_add_bitcode(
            library._require_jitdylib(),
            _as_bytes(name, name="name"),
            payload,
            len(payload),
            library._require_tracker(),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to add LLVM bitcode module")

    def _add_object_to_library(self, library: Library, name: str, data: bytes) -> None:
        self._require_open()
        error = ctypes.c_void_p()
        payload = _as_bytes(data, name="data")
        ok = native().lljit_jitdylib_add_object(
            library._require_jitdylib(),
            _as_bytes(name, name="name"),
            payload,
            len(payload),
            library._require_tracker(),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to add object data", LinkError)

    def _add_object_file_to_library(self, library: Library, path: str) -> None:
        self._require_open()
        error = ctypes.c_void_p()
        ok = native().lljit_jitdylib_add_object_file(
            library._require_jitdylib(),
            str(Path(path)).encode("utf-8"),
            library._require_tracker(),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to add object file", LinkError)

    def _link_static_library_to_library(
        self,
        library: Library,
        archive: bytes | str,
        *,
        archive_name: str | None = None,
    ) -> None:
        self._require_open()
        error = ctypes.c_void_p()
        if isinstance(archive, bytes):
            ok = native().lljit_jitdylib_link_static_library(
                library._require_jitdylib(),
                _as_optional_bytes(archive_name, name="archive_name"),
                archive,
                len(archive),
                ctypes.byref(error),
            )
        else:
            ok = native().lljit_jitdylib_link_static_library_file(
                library._require_jitdylib(),
                str(Path(archive)).encode("utf-8"),
                ctypes.byref(error),
            )
        if not ok:
            _raise_native(error, "failed to link static library", LinkError)

    def add_symbol(
        self,
        name: str,
        address: int,
        *,
        library: str | Library | None = None,
        exported: bool = True,
        weak: bool = False,
        mangle: bool | None = None,
    ) -> None:
        handle = self._require_open()
        target = self._resolve_library(library)
        error = ctypes.c_void_p()
        ok = native().lljit_jitdylib_define_absolute_symbol(
            target._require_jitdylib(),
            _as_bytes(name, name="name"),
            int(address),
            int(bool(exported)),
            int(bool(weak)),
            int(self._auto_mangle if mangle is None else bool(mangle)),
            target._require_tracker(),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, f"failed to add symbol: {name}")
        self._registered_symbols.append(
            {
                "name": name,
                "address": int(address),
                "library": target.name,
                "library_object": target,
                "exported": bool(exported),
                "source": "absolute",
            }
        )

    def add_symbols(
        self,
        symbols: Mapping[str, int],
        *,
        library: str | Library | None = None,
        exported: bool = True,
        mangle: bool | None = None,
    ) -> None:
        for name, address in symbols.items():
            self.add_symbol(name, address, library=library, exported=exported, mangle=mangle)

    def add_process_symbols(
        self,
        *,
        library: str | Library | None = None,
        global_prefix: str | None = None,
    ) -> None:
        handle = self._require_open()
        target = self._resolve_library(library)
        error = ctypes.c_void_p()
        ok = native().lljit_engine_add_process_symbols_to_jitdylib(
            handle,
            _as_bytes(target.name, name="library"),
            _as_optional_bytes(global_prefix, name="global_prefix"),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, "failed to expose current-process symbols")

    def load_dynamic_library(
        self,
        path: str,
        *,
        library: str | Library | None = None,
        global_prefix: str | None = None,
    ) -> RuntimeLibrary:
        handle = self._require_open()
        target = self._resolve_library(library)
        error = ctypes.c_void_p()
        ok = native().lljit_engine_add_dynamic_library_to_jitdylib(
            handle,
            _as_bytes(target.name, name="library"),
            str(Path(path)).encode("utf-8"),
            _as_optional_bytes(global_prefix, name="global_prefix"),
            ctypes.byref(error),
        )
        if not ok:
            _raise_native(error, f"failed to load dynamic library: {path}")
        return RuntimeLibrary(path, target)

    def lookup(
        self,
        symbol: str,
        *,
        library: str | Library | None = None,
        mangle: bool | None = None,
    ) -> int:
        handle = self._require_open()
        names: list[bytes | None]
        if library is None:
            names = [None]
            names.extend(_as_bytes(lib.name, name="library") for lib in self._libraries.values() if lib is not self._main_library and not lib.closed)
        else:
            names = [self._library_name_arg(library)]
        last_message = ""
        last_kind = 0
        for library_name in names:
            result = native().lljit_engine_lookup_in_jitdylib(
                handle,
                library_name,
                _as_bytes(symbol, name="symbol"),
                int(self._auto_mangle if mangle is None else bool(mangle)),
            )
            if result.ok:
                return int(result.value)
            last_message, last_kind = take_error(result.error)
        raise exception_type_for_error_kind(last_kind, SymbolNotFoundError)(last_message or f"symbol not found: {symbol}")

    def lookup_many(
        self,
        symbols: list[str],
        *,
        library: str | Library | None = None,
        mangle: bool | None = None,
    ) -> dict[str, int]:
        return {symbol: self.lookup(symbol, library=library, mangle=mangle) for symbol in symbols}

    def find_symbol(
        self,
        symbol: str,
        *,
        library: str | Library | None = None,
        mangle: bool | None = None,
    ) -> int | None:
        try:
            return self.lookup(symbol, library=library, mangle=mangle)
        except SymbolNotFoundError:
            return None

    def function(
        self,
        symbol: str,
        restype,
        argtypes: Sequence[object],
        *,
        library: str | Library | None = None,
        mangle: bool | None = None,
    ) -> JITFunction:
        owner = self._resolve_library(library) if library is not None else self
        return JITFunction(symbol, self.lookup(symbol, library=library, mangle=mangle), owner, restype, tuple(argtypes))

    def ctypes_function(self, address: int, restype, argtypes, *, owner=None) -> JITFunction:
        return JITFunction(None, int(address), owner if owner is not None else self, restype, tuple(argtypes))

    def entry_function(
        self,
        symbol_or_address: str | int,
        signature: EntrySignature,
        *,
        library: str | Library | None = None,
        mangle: bool | None = None,
        owner=None,
    ) -> EntryFunction:
        if isinstance(symbol_or_address, int):
            symbol = None
            address = symbol_or_address
        else:
            symbol = symbol_or_address
            address = self.lookup(symbol_or_address, library=library, mangle=mangle)
        return EntryFunction(symbol, address, owner if owner is not None else self, signature)

    def eh_capabilities(self) -> EHCapabilities:
        handle = self._require_open()
        caps = native().lljit_engine_eh_capabilities(handle)
        return EHCapabilities(
            jitlink_enabled=bool(caps.jitlink_enabled),
            supports_eh_frame_registration=bool(caps.supports_eh_frame_registration),
            supports_platform_unwind=bool(caps.supports_platform_unwind),
            supports_native_throw_through_jit=bool(caps.supports_native_throw_through_jit),
            platform_abi=self._decode(caps.platform_abi),
        )

    def require_eh(self) -> EHCapabilities:
        caps = self.eh_capabilities()
        if not caps.supports_native_throw_through_jit:
            raise LLVMError("native throw-through-JIT EH support is not available in this build")
        return caps

    def _clear_library(self, library: Library) -> None:
        handle = self._require_open()
        error = ctypes.c_void_p()
        ok = native().lljit_engine_clear_jitdylib(handle, _as_bytes(library.name, name="library"), ctypes.byref(error))
        if not ok:
            _raise_native(error, f"failed to unload JIT library: {library.name}")

    def close(self) -> None:
        """Destroy the native LLJIT engine and invalidate child libraries."""

        if self._closed:
            return
        for library in self._libraries.values():
            library._dispose_native_handles()
            library._closed = True
        if self._handle:
            native().lljit_engine_destroy(self._handle)
            self._handle = ctypes.c_void_p()
        self._closed = True

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass
