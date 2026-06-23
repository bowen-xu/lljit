"""Public exception hierarchy for lljit."""

from __future__ import annotations


class LLJITError(Exception):
    """Base class for lljit errors."""


class LLVMError(LLJITError):
    """Base class for errors reported by LLVM."""


class SymbolNotFoundError(LLVMError):
    """Raised when symbol lookup fails."""


class InvalidStateError(LLJITError):
    """Raised when a closed or consumed object is used."""
