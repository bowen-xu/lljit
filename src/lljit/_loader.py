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


def _library_names() -> list[str]:
    if sys.platform == "darwin":
        return ["liblljit_native.dylib"]
    if sys.platform.startswith("linux"):
        return ["liblljit_native.so"]
    if sys.platform == "win32":
        return ["lljit_native.dll"]
    return []


def _find_native_library() -> Path:
    package_dir = Path(__file__).resolve().parent
    names = _library_names()
    candidates = [package_dir / name for name in names]
    for entry in sys.path:
        if not entry:
            continue
        base = Path(entry)
        candidates.extend(base / "lljit" / name for name in names)
    source_root = package_dir.parents[1] if len(package_dir.parents) > 1 else package_dir
    candidates.extend(source_root.glob("build/*/liblljit_native.*"))
    for candidate in candidates:
        if candidate.exists():
            return candidate
    searched = ", ".join(str(path) for path in candidates) or "<unsupported platform>"
    raise NativeLibraryNotFoundError(f"could not find lljit native library; searched: {searched}")


def _load_native() -> ctypes.CDLL:
    path = _find_native_library()
    lib = ctypes.CDLL(str(path))
    lib.lljit_native_abi_version.restype = ctypes.c_uint32
    lib.lljit_native_package_version.restype = ctypes.c_char_p
    lib.lljit_llvm_version.restype = ctypes.c_char_p
    lib.lljit_llvm_version_major.restype = ctypes.c_uint32
    lib.lljit_llvm_version_minor.restype = ctypes.c_uint32
    lib.lljit_llvm_version_patch.restype = ctypes.c_uint32
    lib.lljit_default_triple.restype = ctypes.c_char_p
    lib.lljit_error_message.argtypes = [ctypes.c_void_p]
    lib.lljit_error_message.restype = ctypes.c_char_p
    lib.lljit_error_destroy.argtypes = [ctypes.c_void_p]
    lib.lljit_error_destroy.restype = None
    lib.lljit_engine_create.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
    lib.lljit_engine_create.restype = ctypes.c_void_p
    lib.lljit_engine_destroy.argtypes = [ctypes.c_void_p]
    lib.lljit_engine_destroy.restype = None
    lib.lljit_engine_add_ir.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_char_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    lib.lljit_engine_add_ir.restype = ctypes.c_int
    lib.lljit_engine_lookup.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    lib.lljit_engine_lookup.restype = U64Result
    return lib


_NATIVE = _load_native()


def native_library_path() -> str:
    """Return the absolute path to the loaded native library."""

    return str(_find_native_library())


def native() -> ctypes.CDLL:
    """Return the loaded ctypes handle for internal package modules."""

    return _NATIVE


def take_error_message(error: int | ctypes.c_void_p | None) -> str:
    """Read and destroy a native error object."""

    if not error:
        return ""
    ptr = error.value if isinstance(error, ctypes.c_void_p) else int(error)
    try:
        message = _NATIVE.lljit_error_message(ctypes.c_void_p(ptr))
        return "" if message is None else message.decode("utf-8")
    finally:
        _NATIVE.lljit_error_destroy(ctypes.c_void_p(ptr))
