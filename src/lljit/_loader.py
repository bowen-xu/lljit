"""Locate and load the LLJIT native C ABI library."""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

from lljit._loader_types import (
    AbsoluteDiscardCallback,
    AbsoluteMaterializationCallback,
    BytesResult,
    CallResultI32,
    CallResultI64,
    CallResultPtr,
    CallResultVoid,
    DefinitionGeneratorCallback,
    DynamicLibrarySymbolPredicateCallback,
    EngineOptions,
    ErrorReporterCallback,
    IRLayerNotifyCompiledCallback,
    IRTransformCallback,
    LazyCallThroughNotifyResolvedCallback,
    NativeEHCapabilities,
    NativeIRManglingOptions,
    NativeLibraryNotFoundError,
    NativeMCTargetOptions,
    NativeTargetOptions,
    NotifyCreatedCallback,
    ObjectCacheGetCallback,
    ObjectCacheNotifyCallback,
    ObjectTransformCallback,
    ResourceManagerRemoveCallback,
    ResourceManagerTransferCallback,
    StringResult,
    SymbolResult,
    U64Result,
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
    """Load the library, then bind each C-API domain in a reviewable step."""

    from lljit._loader_bindings_ir import bind_ir_api
    from lljit._loader_bindings_materialization import bind_materialization_api
    from lljit._loader_bindings_engine import bind_engine_api
    from lljit._loader_bindings_session import bind_session_api
    from lljit._loader_bindings_lookup import bind_lookup_api

    path = _find_native_library()
    lib = ctypes.CDLL(str(path))
    bind_ir_api(lib)
    bind_materialization_api(lib)
    bind_engine_api(lib)
    bind_session_api(lib)
    bind_lookup_api(lib)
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
