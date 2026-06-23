"""Public exception hierarchy for lljit."""

from __future__ import annotations


class LLJITError(Exception):
    """Base class for lljit errors."""


class LLVMError(LLJITError):
    """Base class for errors reported by LLVM."""


class UnsupportedLLVMVersionError(LLJITError):
    """Raised when the loaded LLVM major version is unsupported."""


class ModuleParseError(LLVMError):
    """Raised when textual LLVM IR cannot be parsed."""


class BitcodeParseError(LLVMError):
    """Raised when LLVM bitcode cannot be parsed."""


class LinkError(LLVMError):
    """Raised when object linking or materialization fails."""


class SymbolNotFoundError(LLVMError):
    """Raised when symbol lookup fails."""


class MaterializationError(LLVMError):
    """Raised when ORC materialization fails."""


class InvalidStateError(LLJITError):
    """Raised when a closed or consumed object is used."""


class CallbackError(LLJITError):
    """Raised when a Python callback used by native code fails."""


class UncaughtJITExceptionError(LLJITError):
    """Raised when a safe JIT entry catches an uncaught native exception."""


LLVM_ERROR_KIND_GENERIC = 0
LLVM_ERROR_KIND_SYMBOLS_NOT_FOUND = 1
LLVM_ERROR_KIND_FAILED_TO_MATERIALIZE = 2
LLVM_ERROR_KIND_MISSING_SYMBOL_DEFINITIONS = 3
LLVM_ERROR_KIND_UNEXPECTED_SYMBOL_DEFINITIONS = 4
LLVM_ERROR_KIND_SYMBOLS_COULD_NOT_BE_REMOVED = 5
LLVM_ERROR_KIND_RESOURCE_TRACKER_DEFUNCT = 6
LLVM_ERROR_KIND_JITDYLIB_DEFUNCT = 7
LLVM_ERROR_KIND_UNSATISFIED_SYMBOL_DEPENDENCIES = 8


_MATERIALIZATION_ERROR_KINDS = {
    LLVM_ERROR_KIND_FAILED_TO_MATERIALIZE,
    LLVM_ERROR_KIND_MISSING_SYMBOL_DEFINITIONS,
    LLVM_ERROR_KIND_UNEXPECTED_SYMBOL_DEFINITIONS,
    LLVM_ERROR_KIND_UNSATISFIED_SYMBOL_DEPENDENCIES,
}


def exception_type_for_error_kind(kind: int, fallback: type[LLVMError] = LLVMError) -> type[LLVMError]:
    """Map native LLVM/ORC error kinds to the public Python exception hierarchy."""

    if kind == LLVM_ERROR_KIND_SYMBOLS_NOT_FOUND:
        return SymbolNotFoundError
    if kind in _MATERIALIZATION_ERROR_KINDS:
        return MaterializationError
    return fallback
