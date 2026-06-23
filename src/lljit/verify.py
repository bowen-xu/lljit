"""User-facing verification helpers."""

from __future__ import annotations

from dataclasses import dataclass

from ._loader import native_library_path
from .diagnostics import (
    default_triple,
    llvm_version,
    llvm_version_tuple,
    native_abi_version,
    native_package_version,
)


@dataclass(frozen=True)
class SmokeVerification:
    """Result of a local lljit smoke verification."""

    ok: bool
    native_library: str
    native_abi_version: int
    native_package_version: str
    llvm_version: str
    llvm_version_tuple: tuple[int, int, int]
    default_triple: str

    def format(self) -> str:
        status = "ok" if self.ok else "failed"
        return "\n".join(
            [
                f"lljit smoke verification: {status}",
                f"native library: {self.native_library}",
                f"native ABI version: {self.native_abi_version}",
                f"native package version: {self.native_package_version}",
                f"LLVM version: {self.llvm_version}",
                f"LLVM version tuple: {self.llvm_version_tuple}",
                f"default triple: {self.default_triple}",
            ]
        )


def verify_smoke() -> SmokeVerification:
    """Verify that Python can load and call the native lljit library."""

    version = llvm_version()
    version_tuple = llvm_version_tuple()
    triple = default_triple()
    abi_version = native_abi_version()
    package_version = native_package_version()
    path = native_library_path()
    ok = bool(version and triple and path and abi_version >= 1 and str(version_tuple[0]) in version)
    return SmokeVerification(
        ok=ok,
        native_library=path,
        native_abi_version=abi_version,
        native_package_version=package_version,
        llvm_version=version,
        llvm_version_tuple=version_tuple,
        default_triple=triple,
    )
