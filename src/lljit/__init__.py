"""Python facade for the lljit native library."""

from __future__ import annotations

from ._loader import native_library_path
from .diagnostics import (
    default_triple,
    host_target_info,
    llvm_version,
    llvm_version_tuple,
    native_abi_version,
    native_package_version,
)
from .facade import JITFunction, LLJIT
from .verify import SmokeVerification, verify_smoke

__all__ = [
    "JITFunction",
    "LLJIT",
    "SmokeVerification",
    "default_triple",
    "host_target_info",
    "llvm_version",
    "llvm_version_tuple",
    "native_abi_version",
    "native_library_path",
    "native_package_version",
    "verify_smoke",
]
