"""Environment and native-library diagnostics."""

from __future__ import annotations

from dataclasses import dataclass

from ._loader import native


def _decode(value: bytes | None) -> str:
    if value is None:
        return ""
    return value.decode("utf-8")


def llvm_version() -> str:
    """Return the LLVM version used to build the native library."""

    return _decode(native().lljit_llvm_version())


def native_abi_version() -> int:
    """Return the version of lljit's native C ABI."""

    return int(native().lljit_native_abi_version())


def native_package_version() -> str:
    """Return the package version compiled into the native library."""

    return _decode(native().lljit_native_package_version())


def llvm_version_tuple() -> tuple[int, int, int]:
    """Return the LLVM version as ``(major, minor, patch)``."""

    lib = native()
    return (
        int(lib.lljit_llvm_version_major()),
        int(lib.lljit_llvm_version_minor()),
        int(lib.lljit_llvm_version_patch()),
    )


def default_triple() -> str:
    """Return LLVM's default target triple for this host."""

    return _decode(native().lljit_default_triple())


@dataclass(frozen=True)
class HostTargetInfo:
    """Minimal host target information available in the smoke build."""

    triple: str
    llvm_version: str


def host_target_info() -> HostTargetInfo:
    """Return minimal host target information."""

    return HostTargetInfo(triple=default_triple(), llvm_version=llvm_version())
