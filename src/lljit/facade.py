"""Stable Python facade for the minimal LLJIT interface."""

from __future__ import annotations

import ctypes
from dataclasses import dataclass
from typing import Sequence

from ._loader import native, take_error_message
from .errors import InvalidStateError, LLVMError, SymbolNotFoundError


def _as_bytes(value: str | bytes, *, name: str) -> bytes:
    if isinstance(value, bytes):
        return value
    if isinstance(value, str):
        return value.encode("utf-8")
    raise TypeError(f"{name} must be str or bytes")


@dataclass(frozen=True)
class JITFunction:
    """Owner-retaining wrapper around a JIT function pointer."""

    symbol: str
    address: int
    owner: object
    restype: object
    argtypes: tuple[object, ...]
    no_throw: bool = True

    def __post_init__(self) -> None:
        fn_type = ctypes.CFUNCTYPE(self.restype, *self.argtypes)
        object.__setattr__(self, "_ctype_fn", fn_type(self.address))

    def __call__(self, *args):
        return self._ctype_fn(*args)

    def as_ctypes(self):
        """Return the underlying ctypes callable."""

        return self._ctype_fn


class LLJIT:
    """Minimal high-level LLJIT facade.

    This initial implementation supports the smallest useful loop:
    create an engine, add LLVM IR, look up a symbol, and call it from Python.
    """

    def __init__(self) -> None:
        error = ctypes.c_void_p()
        handle = native().lljit_engine_create(ctypes.byref(error))
        if not handle:
            raise LLVMError(take_error_message(error) or "failed to create LLJIT engine")
        self._handle = ctypes.c_void_p(handle)
        self._closed = False

    def __enter__(self) -> "LLJIT":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    @property
    def closed(self) -> bool:
        return self._closed

    def _require_open(self) -> ctypes.c_void_p:
        if self._closed or not self._handle:
            raise InvalidStateError("LLJIT engine is closed")
        return self._handle

    def add_ir(self, name: str, ir: str | bytes) -> "LLJIT":
        """Add an LLVM IR module to the main JITDylib."""

        handle = self._require_open()
        error = ctypes.c_void_p()
        ok = native().lljit_engine_add_ir(
            handle,
            _as_bytes(name, name="name"),
            _as_bytes(ir, name="ir"),
            ctypes.byref(error),
        )
        if not ok:
            raise LLVMError(take_error_message(error) or "failed to add LLVM IR module")
        return self

    def lookup(self, symbol: str) -> int:
        """Look up a JIT symbol by its unmangled LLVM IR name."""

        handle = self._require_open()
        result = native().lljit_engine_lookup(handle, _as_bytes(symbol, name="symbol"))
        if not result.ok:
            message = take_error_message(result.error)
            raise SymbolNotFoundError(message or f"symbol not found: {symbol}")
        return int(result.value)

    def function(self, symbol: str, restype, argtypes: Sequence[object]) -> JITFunction:
        """Look up a no-throw JIT function and return an owner-retaining wrapper."""

        return JITFunction(
            symbol=symbol,
            address=self.lookup(symbol),
            owner=self,
            restype=restype,
            argtypes=tuple(argtypes),
        )

    def close(self) -> None:
        """Destroy the native LLJIT engine."""

        if self._closed:
            return
        if self._handle:
            native().lljit_engine_destroy(self._handle)
            self._handle = ctypes.c_void_p()
        self._closed = True

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass
