"""Environment and native-library diagnostics."""

from __future__ import annotations

import ctypes
import difflib
import itertools
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ._loader import native, native_library_path as _native_library_path, take_error_message, take_string_result
from .errors import LLVMError


def _decode(value: bytes | None) -> str:
    if value is None:
        return ""
    return value.decode("utf-8")


def _decode_optional(value: bytes | None) -> str | None:
    decoded = _decode(value)
    return decoded or None


def llvm_version() -> str:
    """Return the LLVM version used to build the native library."""

    return _decode(native().lljit_llvm_version())


def native_abi_version() -> int:
    """Return the version of lljit's native C ABI."""

    return int(native().lljit_native_abi_version())


def native_package_version() -> str:
    """Return the package version compiled into the native library."""

    return _decode(native().lljit_native_package_version())


def llvm_config_path() -> str | None:
    """Return the llvm-config path recorded at native build time, if known."""

    return _decode_optional(native().lljit_llvm_config_path())


def native_build_type() -> str | None:
    """Return the CMake build type recorded in the native library, if known."""

    return _decode_optional(native().lljit_native_build_type())


def native_compiler_id() -> str | None:
    """Return the CMake C++ compiler id recorded in the native library, if known."""

    return _decode_optional(native().lljit_native_compiler_id())


def native_compiler_version() -> str | None:
    """Return the C++ compiler version recorded in the native library, if known."""

    return _decode_optional(native().lljit_native_compiler_version())


def native_library_path() -> str:
    """Return the absolute path to the loaded native library."""

    return _native_library_path()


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


def supported_targets() -> list[str]:
    """Return LLVM target names registered by the native library."""

    targets = json.loads(take_string_result(native().lljit_supported_targets()))
    return [str(target) for target in targets]


@dataclass(frozen=True)
class HostTargetInfo:
    """Host target information for the loaded LLVM build."""

    triple: str
    cpu: str
    features: str
    data_layout: str
    object_format: str
    llvm_version: str

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible dictionary."""

        return {
            "triple": self.triple,
            "cpu": self.cpu,
            "features": self.features,
            "data_layout": self.data_layout,
            "object_format": self.object_format,
            "llvm_version": self.llvm_version,
        }


def host_target_info() -> HostTargetInfo:
    """Return host target information from LLVM's host target-machine builder."""

    try:
        from . import orc

        jtmb = orc.JITTargetMachineBuilder.detect_host()
        triple = jtmb.target_triple
        return HostTargetInfo(
            triple=triple,
            cpu=jtmb.cpu,
            features=jtmb.features,
            data_layout=str(jtmb.default_data_layout),
            object_format=_object_format_from_triple(triple),
            llvm_version=llvm_version(),
        )
    except Exception:
        triple = default_triple()
        return HostTargetInfo(
            triple=triple,
            cpu="",
            features="",
            data_layout="",
            object_format=_object_format_from_triple(triple),
            llvm_version=llvm_version(),
        )


def _object_format_from_triple(triple: str) -> str:
    normalized = triple.lower()
    if "windows" in normalized or "win32" in normalized or "mingw" in normalized:
        return "coff"
    if "darwin" in normalized or "apple" in normalized or "macho" in normalized:
        return "mach-o"
    if "wasm" in normalized:
        return "wasm"
    if "elf" in normalized or "linux" in normalized or "freebsd" in normalized or "openbsd" in normalized:
        return "elf"
    return "unknown"


@dataclass(frozen=True)
class BuildInfo:
    """Build and runtime metadata for the loaded lljit native library."""

    lljit_version: str
    llvm_version: str
    native_library_path: str
    native_abi_version: int
    llvm_config_path: str | None = None
    build_type: str | None = None
    compiler_id: str | None = None
    compiler_version: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible dictionary."""

        return {
            "lljit_version": self.lljit_version,
            "llvm_version": self.llvm_version,
            "native_library_path": self.native_library_path,
            "native_abi_version": self.native_abi_version,
            "llvm_config_path": self.llvm_config_path,
            "build_type": self.build_type,
            "compiler_id": self.compiler_id,
            "compiler_version": self.compiler_version,
        }


def build_info() -> BuildInfo:
    """Return metadata for the loaded Python/native lljit build."""

    return BuildInfo(
        lljit_version=native_package_version(),
        llvm_version=llvm_version(),
        native_library_path=native_library_path(),
        native_abi_version=native_abi_version(),
        llvm_config_path=llvm_config_path(),
        build_type=native_build_type(),
        compiler_id=native_compiler_id(),
        compiler_version=native_compiler_version(),
    )


@dataclass(frozen=True)
class LibraryInfo:
    """Diagnostic snapshot for a JIT library tracked by an engine."""

    name: str
    closed: bool
    symbol_count: int | None = None
    resource_count: int | None = None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible dictionary."""

        return {
            "name": self.name,
            "closed": self.closed,
            "symbol_count": self.symbol_count,
            "resource_count": self.resource_count,
        }


def list_libraries(jit: Any) -> list[LibraryInfo]:
    """Return libraries currently tracked by a facade or low-level LLJIT engine."""

    libraries = getattr(jit, "_libraries", None)
    if isinstance(libraries, dict):
        return [
            LibraryInfo(name=str(name), closed=bool(getattr(library, "closed", False)))
            for name, library in libraries.items()
        ]

    jitdylibs = getattr(jit, "_jitdylibs", None)
    if isinstance(jitdylibs, list):
        result: list[LibraryInfo] = []
        seen: set[str] = set()
        for jitdylib in jitdylibs:
            name = _safe_library_name(jitdylib)
            if name in seen:
                continue
            seen.add(name)
            result.append(LibraryInfo(name=name, closed=bool(getattr(jitdylib, "closed", False))))
        return result

    names = getattr(jit, "list_libraries", lambda: [])()
    return [LibraryInfo(name=str(name), closed=False) for name in names]


@dataclass(frozen=True)
class RegisteredSymbolInfo:
    """Diagnostic snapshot for a symbol explicitly registered through Python."""

    name: str
    address: int
    library: str | None
    exported: bool
    source: str

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible dictionary."""

        return {
            "name": self.name,
            "address": self.address,
            "library": self.library,
            "exported": self.exported,
            "source": self.source,
        }


def list_registered_symbols(jit: Any) -> list[RegisteredSymbolInfo]:
    """Return explicit absolute-symbol registrations known to Python wrappers.

    This is intentionally limited to symbols that were registered through the
    Python API as absolute symbols. IR/object symbols and generator-provided
    symbols are not enumerated here because ORC may not materialize or expose
    them without a lookup.
    """

    entries: list[Any] = []
    registered = getattr(jit, "_registered_symbols", None)
    if isinstance(registered, list):
        entries.extend(registered)

    jitdylibs = getattr(jit, "_jitdylibs", None)
    if isinstance(jitdylibs, list):
        for jitdylib in jitdylibs:
            jd_entries = getattr(jitdylib, "_registered_symbols", None)
            if isinstance(jd_entries, list):
                entries.extend(jd_entries)

    result = [_registered_symbol_info(entry) for entry in entries if _registered_symbol_is_live(entry)]
    return sorted(result, key=lambda item: ((item.library or ""), item.name, item.address))


def _registered_symbol_is_live(entry: Any) -> bool:
    if not isinstance(entry, dict):
        return False
    owner = entry.get("library_object") or entry.get("jitdylib_object")
    if bool(getattr(owner, "closed", False)):
        return False
    tracker = entry.get("tracker")
    if tracker is not None and bool(getattr(tracker, "closed", False)):
        return False
    return True


def _registered_symbol_info(entry: dict[str, Any]) -> RegisteredSymbolInfo:
    library = entry.get("library")
    return RegisteredSymbolInfo(
        name=str(entry.get("name", "")),
        address=int(entry.get("address", 0)),
        library=None if library is None else str(library),
        exported=bool(entry.get("exported", False)),
        source=str(entry.get("source", "unknown")),
    )


def _safe_library_name(library: Any) -> str:
    try:
        return str(library.name)
    except Exception:
        return "<unknown>"


_EH_PROBE_IR = """
declare void @lljit_eh_test_throw_i64(i64)
declare void @lljit_eh_test_note_cleanup()
declare i32 @__gxx_personality_v0(...)
declare ptr @__cxa_begin_catch(ptr)
declare void @__cxa_end_catch()
declare void @__cxa_rethrow()

define i64 @lljit_eh_probe_catch() personality ptr @__gxx_personality_v0 {
entry:
  invoke void @lljit_eh_test_throw_i64(i64 7)
          to label %normal unwind label %lpad

normal:
  ret i64 0

lpad:
  %lp = landingpad { ptr, i32 }
          catch ptr null
  %exn = extractvalue { ptr, i32 } %lp, 0
  %caught = call ptr @__cxa_begin_catch(ptr %exn)
  call void @__cxa_end_catch()
  ret i64 42
}

define i64 @lljit_eh_probe_uncaught() #0 {
entry:
  call void @lljit_eh_test_throw_i64(i64 9)
  ret i64 0
}

define i64 @lljit_eh_probe_nested_inner() #0 {
entry:
  call void @lljit_eh_test_throw_i64(i64 17)
  ret i64 0
}

define i64 @lljit_eh_probe_nested_outer() personality ptr @__gxx_personality_v0 {
entry:
  %value = invoke i64 @lljit_eh_probe_nested_inner()
          to label %normal unwind label %lpad

normal:
  ret i64 %value

lpad:
  %lp = landingpad { ptr, i32 }
          catch ptr null
  %exn = extractvalue { ptr, i32 } %lp, 0
  %caught = call ptr @__cxa_begin_catch(ptr %exn)
  call void @__cxa_end_catch()
  ret i64 84
}

define i64 @lljit_eh_probe_cleanup_resume() personality ptr @__gxx_personality_v0 {
entry:
  invoke void @lljit_eh_test_throw_i64(i64 11)
          to label %normal unwind label %cleanup

normal:
  ret i64 0

cleanup:
  %lp = landingpad { ptr, i32 }
          cleanup
  call void @lljit_eh_test_note_cleanup() #1
  resume { ptr, i32 } %lp
}

define i64 @lljit_eh_probe_rethrow() personality ptr @__gxx_personality_v0 {
entry:
  invoke void @lljit_eh_test_throw_i64(i64 13)
          to label %normal unwind label %catch

normal:
  ret i64 0

catch:
  %lp = landingpad { ptr, i32 }
          catch ptr null
  %exn = extractvalue { ptr, i32 } %lp, 0
  %caught = call ptr @__cxa_begin_catch(ptr %exn)
  invoke void @__cxa_rethrow() #2
          to label %rethrow_return unwind label %cleanup

rethrow_return:
  unreachable

cleanup:
  %cleanup_lp = landingpad { ptr, i32 }
          cleanup
  call void @lljit_eh_test_note_cleanup() #1
  call void @__cxa_end_catch()
  resume { ptr, i32 } %cleanup_lp
}

attributes #0 = { uwtable }
attributes #1 = { nounwind }
attributes #2 = { noreturn }
"""

_EH_PROBE_COUNTER = itertools.count()


@dataclass(frozen=True)
class EHProbeReport:
    """Result of a real throw-through-JIT EH probe."""

    ok: bool
    message: str
    jitlink_enabled: bool
    platform_abi: str
    jit_landingpad_caught: bool
    safe_entry_ok: bool
    safe_entry_uncaught_exception: bool
    safe_entry_caught_uncaught_exception: bool
    nested_jit_landingpad_caught: bool
    cleanup_ran: bool
    cleanup_count: int
    cleanup_resume_caught_by_safe_entry: bool
    rethrow_caught_by_safe_entry: bool
    rethrow_cleanup_ran: bool
    rethrow_cleanup_count: int
    return_value: int | None
    nested_return_value: int | None
    error: str | None
    uncaught_error: str | None
    nested_error: str | None
    cleanup_error: str | None
    rethrow_error: str | None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible dictionary."""

        return {
            "ok": self.ok,
            "message": self.message,
            "jitlink_enabled": self.jitlink_enabled,
            "platform_abi": self.platform_abi,
            "jit_landingpad_caught": self.jit_landingpad_caught,
            "safe_entry_ok": self.safe_entry_ok,
            "safe_entry_uncaught_exception": self.safe_entry_uncaught_exception,
            "safe_entry_caught_uncaught_exception": self.safe_entry_caught_uncaught_exception,
            "nested_jit_landingpad_caught": self.nested_jit_landingpad_caught,
            "cleanup_ran": self.cleanup_ran,
            "cleanup_count": self.cleanup_count,
            "cleanup_resume_caught_by_safe_entry": self.cleanup_resume_caught_by_safe_entry,
            "rethrow_caught_by_safe_entry": self.rethrow_caught_by_safe_entry,
            "rethrow_cleanup_ran": self.rethrow_cleanup_ran,
            "rethrow_cleanup_count": self.rethrow_cleanup_count,
            "return_value": self.return_value,
            "nested_return_value": self.nested_return_value,
            "error": self.error,
            "uncaught_error": self.uncaught_error,
            "nested_error": self.nested_error,
            "cleanup_error": self.cleanup_error,
            "rethrow_error": self.rethrow_error,
        }

    def format_summary(self) -> str:
        """Return a compact human-readable summary."""

        return (
            f"ok={self.ok} jitlink={self.jitlink_enabled} platform={self.platform_abi} "
            f"landingpad={self.jit_landingpad_caught} safe_entry_uncaught={self.safe_entry_caught_uncaught_exception} "
            f"nested={self.nested_jit_landingpad_caught} cleanup={self.cleanup_ran} "
            f"rethrow={self.rethrow_caught_by_safe_entry} value={self.return_value} "
            f"message={self.message}"
        )

    def format(self) -> str:
        """Return a compact human-readable summary."""

        return self.format_summary()


@dataclass(frozen=True)
class EHCapabilityReport:
    """Combined EH capability report from static engine state and runtime probe evidence."""

    ok: bool
    message: str
    reported_capabilities: Any
    validated_capabilities: Any | None
    missing: tuple[str, ...]
    probe: EHProbeReport

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible dictionary."""

        reported = self.reported_capabilities
        validated = self.validated_capabilities
        return {
            "ok": self.ok,
            "message": self.message,
            "reported_capabilities": {
                "jitlink_enabled": bool(reported.jitlink_enabled),
                "supports_eh_frame_registration": bool(reported.supports_eh_frame_registration),
                "supports_platform_unwind": bool(reported.supports_platform_unwind),
                "supports_native_throw_through_jit": bool(reported.supports_native_throw_through_jit),
                "platform_abi": reported.platform_abi,
            },
            "validated_capabilities": None if validated is None else {
                "jitlink_enabled": bool(validated.jitlink_enabled),
                "supports_eh_frame_registration": bool(validated.supports_eh_frame_registration),
                "supports_platform_unwind": bool(validated.supports_platform_unwind),
                "supports_native_throw_through_jit": bool(validated.supports_native_throw_through_jit),
                "platform_abi": validated.platform_abi,
            },
            "missing": list(self.missing),
            "probe": self.probe.to_dict(),
        }

    def format_summary(self) -> str:
        """Return a compact human-readable summary."""

        missing = ",".join(self.missing) if self.missing else "none"
        return f"ok={self.ok} missing={missing} probe=({self.probe.format_summary()})"

    def format(self) -> str:
        """Return a compact human-readable summary."""

        return self.format_summary()

    def require(self):
        """Return validated EH capabilities or raise with this report's missing capability details."""

        if self.validated_capabilities is not None:
            return self.validated_capabilities
        missing = ",".join(self.missing) if self.missing else "unknown"
        detail = self.probe.error or self.probe.message
        raise LLVMError(f"{self.message}: missing={missing}: {detail}")


def probe_eh(jit: Any | None = None) -> EHProbeReport:
    """Run a minimal native throw-through-JIT landingpad probe.

    The probe registers native C++ EH helper addresses in an LLJIT engine,
    materializes a small LLVM IR function with ``invoke`` / ``landingpad``, and
    enters through the native safe-entry wrapper so C++ exceptions never cross a
    Python ``ctypes`` frame.
    """

    from .facade import EntrySignature, LLJIT

    owns_jit = jit is None
    engine = jit if jit is not None else LLJIT(use_jitlink=True)
    try:
        caps = engine.eh_capabilities()
        if not caps.jitlink_enabled:
            return EHProbeReport(
                ok=False,
                message="JITLink is not enabled for this LLJIT engine",
                jitlink_enabled=False,
                platform_abi=caps.platform_abi,
                jit_landingpad_caught=False,
                safe_entry_ok=False,
                safe_entry_uncaught_exception=False,
                safe_entry_caught_uncaught_exception=False,
                nested_jit_landingpad_caught=False,
                cleanup_ran=False,
                cleanup_count=0,
                cleanup_resume_caught_by_safe_entry=False,
                rethrow_caught_by_safe_entry=False,
                rethrow_cleanup_ran=False,
                rethrow_cleanup_count=0,
                return_value=None,
                nested_return_value=None,
                error=None,
                uncaught_error=None,
                nested_error=None,
                cleanup_error=None,
                rethrow_error=None,
            )

        lib = native()
        probe_library = engine.create_library(f"lljit_eh_probe_{next(_EH_PROBE_COUNTER)}")
        engine.add_symbols(
            {
                "lljit_eh_test_throw_i64": int(lib.lljit_eh_test_throw_i64_address()),
                "__gxx_personality_v0": int(lib.lljit_eh_test_personality_address()),
                "__cxa_begin_catch": int(lib.lljit_eh_test_cxa_begin_catch_address()),
                "__cxa_end_catch": int(lib.lljit_eh_test_cxa_end_catch_address()),
                "__cxa_rethrow": int(lib.lljit_eh_test_cxa_rethrow_address()),
                "lljit_eh_test_note_cleanup": int(lib.lljit_eh_test_cleanup_marker_address()),
            },
            library=probe_library,
        )
        engine.add_ir("lljit_eh_probe", _EH_PROBE_IR, library=probe_library)
        entry = engine.entry_function("lljit_eh_probe_catch", EntrySignature.i64_0(), library=probe_library)
        result = entry()
        value = int(result.value) if result.value is not None else None
        error = str(result.error) if result.error else None
        caught = bool(result.ok and not result.uncaught_exception and value == 42)
        uncaught_entry = engine.entry_function("lljit_eh_probe_uncaught", EntrySignature.i64_0(), library=probe_library)
        uncaught_result = uncaught_entry()
        uncaught_error = str(uncaught_result.error) if uncaught_result.error else None
        safe_entry_caught_uncaught = bool(
            not uncaught_result.ok
            and uncaught_result.uncaught_exception
            and uncaught_error
        )
        nested_entry = engine.entry_function("lljit_eh_probe_nested_outer", EntrySignature.i64_0(), library=probe_library)
        nested_result = nested_entry()
        nested_value = int(nested_result.value) if nested_result.value is not None else None
        nested_error = str(nested_result.error) if nested_result.error else None
        nested_caught = bool(nested_result.ok and not nested_result.uncaught_exception and nested_value == 84)
        lib.lljit_eh_test_cleanup_counter_reset()
        cleanup_entry = engine.entry_function("lljit_eh_probe_cleanup_resume", EntrySignature.i64_0(), library=probe_library)
        cleanup_result = cleanup_entry()
        cleanup_count = int(lib.lljit_eh_test_cleanup_counter_value())
        cleanup_error = str(cleanup_result.error) if cleanup_result.error else None
        cleanup_ran = cleanup_count >= 1
        cleanup_resume_caught = bool(
            cleanup_ran
            and not cleanup_result.ok
            and cleanup_result.uncaught_exception
            and cleanup_error
        )
        lib.lljit_eh_test_cleanup_counter_reset()
        rethrow_entry = engine.entry_function("lljit_eh_probe_rethrow", EntrySignature.i64_0(), library=probe_library)
        rethrow_result = rethrow_entry()
        rethrow_cleanup_count = int(lib.lljit_eh_test_cleanup_counter_value())
        rethrow_error = str(rethrow_result.error) if rethrow_result.error else None
        rethrow_cleanup_ran = rethrow_cleanup_count >= 1
        rethrow_caught = bool(
            rethrow_cleanup_ran
            and not rethrow_result.ok
            and rethrow_result.uncaught_exception
            and rethrow_error
        )
        ok = caught and safe_entry_caught_uncaught and nested_caught and cleanup_resume_caught and rethrow_caught
        return EHProbeReport(
            ok=ok,
            message="JIT landingpad, nested JIT unwind, cleanup, rethrow, and safe entry handled native C++ exceptions" if ok else "EH probe did not validate all exception paths",
            jitlink_enabled=bool(caps.jitlink_enabled),
            platform_abi=caps.platform_abi,
            jit_landingpad_caught=caught,
            safe_entry_ok=bool(result.ok),
            safe_entry_uncaught_exception=bool(result.uncaught_exception),
            safe_entry_caught_uncaught_exception=safe_entry_caught_uncaught,
            nested_jit_landingpad_caught=nested_caught,
            cleanup_ran=cleanup_ran,
            cleanup_count=cleanup_count,
            cleanup_resume_caught_by_safe_entry=cleanup_resume_caught,
            rethrow_caught_by_safe_entry=rethrow_caught,
            rethrow_cleanup_ran=rethrow_cleanup_ran,
            rethrow_cleanup_count=rethrow_cleanup_count,
            return_value=value,
            nested_return_value=nested_value,
            error=error,
            uncaught_error=uncaught_error,
            nested_error=nested_error,
            cleanup_error=cleanup_error,
            rethrow_error=rethrow_error,
        )
    except Exception as exc:
        caps = engine.eh_capabilities()
        return EHProbeReport(
            ok=False,
            message="EH probe failed before completion",
            jitlink_enabled=bool(caps.jitlink_enabled),
            platform_abi=caps.platform_abi,
            jit_landingpad_caught=False,
            safe_entry_ok=False,
            safe_entry_uncaught_exception=False,
            safe_entry_caught_uncaught_exception=False,
            nested_jit_landingpad_caught=False,
            cleanup_ran=False,
            cleanup_count=0,
            cleanup_resume_caught_by_safe_entry=False,
            rethrow_caught_by_safe_entry=False,
            rethrow_cleanup_ran=False,
            rethrow_cleanup_count=0,
            return_value=None,
            nested_return_value=None,
            error=str(exc) or exc.__class__.__name__,
            uncaught_error=None,
            nested_error=None,
            cleanup_error=None,
            rethrow_error=None,
        )
    finally:
        if owns_jit:
            engine.close()


def explain_eh_capabilities(jit: Any | None = None) -> EHCapabilityReport:
    """Explain whether an LLJIT engine can support native throw-through-JIT EH."""

    from .facade import EHCapabilities, LLJIT

    owns_jit = jit is None
    engine = jit if jit is not None else LLJIT(use_jitlink=True)
    try:
        reported = engine.eh_capabilities()
        probe = probe_eh(engine)
        missing: list[str] = []
        if not reported.jitlink_enabled:
            missing.append("jitlink")
        if not probe.jit_landingpad_caught:
            missing.append("jit_landingpad_catch")
        if not probe.safe_entry_caught_uncaught_exception:
            missing.append("safe_entry_catch")
        if not probe.nested_jit_landingpad_caught:
            missing.append("nested_jit_unwind")
        if not probe.cleanup_resume_caught_by_safe_entry:
            missing.append("cleanup_resume")
        if not probe.rethrow_caught_by_safe_entry:
            missing.append("rethrow")
        validated = None
        if probe.ok:
            validated = EHCapabilities(
                jitlink_enabled=True,
                supports_eh_frame_registration=True,
                supports_platform_unwind=True,
                supports_native_throw_through_jit=True,
                platform_abi=reported.platform_abi,
            )
        return EHCapabilityReport(
            ok=probe.ok,
            message="native throw-through-JIT EH validated" if probe.ok else "native throw-through-JIT EH is not validated",
            reported_capabilities=reported,
            validated_capabilities=validated,
            missing=tuple(missing),
            probe=probe,
        )
    finally:
        if owns_jit:
            engine.close()


def require_eh(jit: Any | None = None):
    """Return validated EH capabilities or raise if throw-through-JIT EH is unavailable."""

    return explain_eh_capabilities(jit).require()


@dataclass(frozen=True)
class LookupFailureReport:
    """Structured explanation for an ORC lookup request."""

    requested: tuple[str, ...]
    found: tuple[str, ...]
    missing: tuple[str, ...]
    searched_jitdylibs: tuple[str, ...]
    available_similar_symbols: tuple[str, ...]
    missing_runtime_candidates: tuple[str, ...]
    lookup_error: str | None
    session_dump: str
    jitdylib_dumps: dict[str, str]

    @property
    def ok(self) -> bool:
        """Return whether every requested symbol was visible to the lookup."""

        return not self.missing and self.lookup_error is None

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible dictionary."""

        return {
            "ok": self.ok,
            "requested": list(self.requested),
            "found": list(self.found),
            "missing": list(self.missing),
            "searched_jitdylibs": list(self.searched_jitdylibs),
            "available_similar_symbols": list(self.available_similar_symbols),
            "missing_runtime_candidates": list(self.missing_runtime_candidates),
            "lookup_error": self.lookup_error,
            "session_dump": self.session_dump,
            "jitdylib_dumps": dict(self.jitdylib_dumps),
        }

    def format_summary(self) -> str:
        """Return a compact human-readable summary."""

        searched = ",".join(self.searched_jitdylibs) if self.searched_jitdylibs else "none"
        found = ",".join(self.found) if self.found else "none"
        missing = ",".join(self.missing) if self.missing else "none"
        similar = ",".join(self.available_similar_symbols) if self.available_similar_symbols else "none"
        runtime = ",".join(self.missing_runtime_candidates) if self.missing_runtime_candidates else "none"
        error = self.lookup_error or "none"
        return f"ok={self.ok} searched={searched} found={found} missing={missing} similar={similar} runtime={runtime} error={error}"

    def format(self) -> str:
        """Return a compact human-readable summary."""

        return self.format_summary()


def _normalize_lookup_symbols(symbols: str | Any) -> tuple[str, ...]:
    if isinstance(symbols, str):
        return (symbols,)
    names = tuple(symbols)
    if not names:
        raise ValueError("symbol list is empty")
    for name in names:
        if not isinstance(name, str):
            raise TypeError("symbol names must be strings")
    return names


def _normalize_lookup_jitdylibs(jd_or_order: Any) -> tuple[Any, ...]:
    from . import orc

    if isinstance(jd_or_order, orc.JITDylib):
        return (jd_or_order,)
    raw_order = tuple(jd_or_order)
    if not raw_order:
        raise ValueError("lookup search order is empty")
    jitdylibs = []
    for entry in raw_order:
        jd = entry[0] if isinstance(entry, tuple) else entry
        if not isinstance(jd, orc.JITDylib):
            raise TypeError("lookup search order entries must be JITDylib objects or (JITDylib, flags) tuples")
        jitdylibs.append(jd)
    return tuple(jitdylibs)


def _safe_dump(owner: str, dump) -> str:
    try:
        return dump()
    except Exception as exc:
        return f"<failed to dump {owner}: {exc or exc.__class__.__name__}>"


def explain_lookup_failure(
    jit: Any,
    jd_or_order: Any,
    symbols: str | Any | None = None,
    *,
    mangle: bool = True,
    library: Any | None = None,
    lookup_kind: str | None = None,
    default_jitdylib_flags: str | None = None,
) -> LookupFailureReport:
    """Explain a lookup request without forcing low-level ORC materialization.

    Low-level ``lljit.orc.LLJIT`` calls use ``(jit, jd_or_order, symbols)`` and
    perform a weak ``lookup_flags`` query. Stable facade ``lljit.LLJIT`` calls
    use ``(jit, symbols, library=...)`` and inspect visible facade libraries
    through public facade methods.
    """

    if symbols is None and not hasattr(jit, "lookup_flags"):
        return _explain_facade_lookup_failure(jit, jd_or_order, library=library, mangle=mangle)
    if symbols is None:
        raise TypeError("low-level ORC lookup diagnostics require jd_or_order and symbols")
    return _explain_orc_lookup_failure(
        jit,
        jd_or_order,
        symbols,
        mangle=mangle,
        lookup_kind=lookup_kind,
        default_jitdylib_flags=default_jitdylib_flags,
    )


def _explain_orc_lookup_failure(
    jit: Any,
    jd_or_order: Any,
    symbols: str | Any,
    *,
    mangle: bool,
    lookup_kind: str | None,
    default_jitdylib_flags: str | None,
) -> LookupFailureReport:
    from . import orc

    requested = _normalize_lookup_symbols(symbols)
    jitdylibs = _normalize_lookup_jitdylibs(jd_or_order)
    lookup_kwargs: dict[str, Any] = {
        "mangle": mangle,
        "default_symbol_flags": orc.SymbolLookupFlags.WEAKLY_REFERENCED,
    }
    if lookup_kind is not None:
        lookup_kwargs["lookup_kind"] = lookup_kind
    if default_jitdylib_flags is not None:
        lookup_kwargs["default_jitdylib_flags"] = default_jitdylib_flags

    lookup_error = None
    found_flags = {}
    try:
        found_flags = jit.lookup_flags(jd_or_order, requested, **lookup_kwargs)
    except Exception as exc:
        lookup_error = str(exc) or exc.__class__.__name__

    found = tuple(name for name in requested if name in found_flags)
    missing = tuple(name for name in requested if name not in found_flags)
    searched = tuple(jd.name for jd in jitdylibs)
    session = getattr(jit, "execution_session", None)
    session_dump = "" if session is None else _safe_dump("ExecutionSession", session.dump)
    jitdylib_dumps = {jd.name: _safe_dump(f"JITDylib {jd.name}", jd.dump) for jd in jitdylibs}
    return LookupFailureReport(
        requested=requested,
        found=found,
        missing=missing,
        searched_jitdylibs=searched,
        available_similar_symbols=_similar_registered_symbols(jit, missing, searched),
        missing_runtime_candidates=_missing_runtime_candidates(missing),
        lookup_error=lookup_error,
        session_dump=session_dump,
        jitdylib_dumps=jitdylib_dumps,
    )


def _explain_facade_lookup_failure(
    jit: Any,
    symbols: str | Any,
    *,
    library: Any | None,
    mangle: bool,
) -> LookupFailureReport:
    requested = _normalize_lookup_symbols(symbols)
    searched = _facade_lookup_library_names(jit, library)
    found: list[str] = []
    lookup_error = None
    for symbol in requested:
        try:
            if jit.find_symbol(symbol, library=library, mangle=mangle) is not None:
                found.append(symbol)
        except Exception as exc:
            lookup_error = str(exc) or exc.__class__.__name__
            break
    found_tuple = tuple(found)
    missing = tuple(symbol for symbol in requested if symbol not in found_tuple)
    return LookupFailureReport(
        requested=requested,
        found=found_tuple,
        missing=missing,
        searched_jitdylibs=searched,
        available_similar_symbols=_similar_registered_symbols(jit, missing, searched),
        missing_runtime_candidates=_missing_runtime_candidates(missing),
        lookup_error=lookup_error,
        session_dump="",
        jitdylib_dumps={},
    )


def _facade_lookup_library_names(jit: Any, library: Any | None) -> tuple[str, ...]:
    if library is not None:
        if isinstance(library, str):
            return (library,)
        name = getattr(library, "name", None)
        return (str(name),) if name is not None else (str(library),)
    try:
        return tuple(jit.list_libraries())
    except Exception:
        return ()


def _similar_registered_symbols(
    jit: Any,
    missing: tuple[str, ...],
    searched_libraries: tuple[str, ...],
    *,
    limit: int = 8,
) -> tuple[str, ...]:
    if not missing:
        return ()
    try:
        registered = list_registered_symbols(jit)
    except Exception:
        return ()
    searched = set(searched_libraries)
    candidates = sorted(
        {
            symbol.name
            for symbol in registered
            if not searched or symbol.library in searched
        }
    )
    if not candidates:
        return ()

    ranked: dict[str, float] = {}
    normalized_candidates = {candidate: _lookup_similarity_key(candidate) for candidate in candidates}
    for missing_symbol in missing:
        missing_key = _lookup_similarity_key(missing_symbol)
        close = difflib.get_close_matches(missing_key, normalized_candidates.values(), n=limit, cutoff=0.55)
        close_set = set(close)
        for candidate, candidate_key in normalized_candidates.items():
            score = difflib.SequenceMatcher(None, missing_key, candidate_key).ratio()
            if (
                candidate_key in close_set
                or missing_key in candidate_key
                or candidate_key in missing_key
            ) and score >= 0.45:
                ranked[candidate] = max(ranked.get(candidate, 0.0), score)
    return tuple(
        name for name, _score in sorted(ranked.items(), key=lambda item: (-item[1], item[0]))[:limit]
    )


def _lookup_similarity_key(symbol: str) -> str:
    return symbol.lstrip("_").lower()


def _missing_runtime_candidates(missing: tuple[str, ...]) -> tuple[str, ...]:
    candidates: list[str] = []
    for symbol in missing:
        key = _lookup_similarity_key(symbol)
        if (
            key.startswith("cxa_")
            or key.startswith("gxx_")
            or key.startswith("unwind_")
            or key.startswith("cy_")
            or "personality" in key
            or "throw" in key
            or "catch" in key
            or "rethrow" in key
        ):
            candidates.append(symbol)
    return tuple(dict.fromkeys(candidates))


def check_required_symbols(
    jit: Any,
    symbols: str | Any,
    *,
    library: Any | None = None,
    mangle: bool = True,
):
    """Check whether required symbols are visible through a facade or low-level LLJIT engine."""

    from .runtime import SymbolCheckReport

    requested = _normalize_lookup_symbols(symbols)
    found: dict[str, int] = {}
    lookup_error = None
    if hasattr(jit, "find_symbol") and not hasattr(jit, "lookup_flags"):
        for symbol in requested:
            try:
                address = jit.find_symbol(symbol, library=library, mangle=mangle)
            except Exception as exc:
                lookup_error = str(exc) or exc.__class__.__name__
                break
            if address is not None:
                found[symbol] = int(address)
    elif hasattr(jit, "lookup_many"):
        target = library if library is not None else getattr(jit, "main_jit_dylib", None)
        if callable(target):
            target = target()
        if target is None:
            raise TypeError("low-level ORC symbol checks require a JITDylib/search order or main_jit_dylib")
        try:
            found_symbols = jit.lookup_many(target, list(requested), mangle=mangle, weakly_referenced=True)
            found = {name: int(symbol.address) for name, symbol in found_symbols.items()}
        except Exception as exc:
            lookup_error = str(exc) or exc.__class__.__name__
    else:
        raise TypeError("jit must be a facade LLJIT or low-level ORC LLJIT engine")

    missing = [symbol for symbol in requested if symbol not in found]
    if lookup_error:
        message = f"symbol check failed: {lookup_error}"
    else:
        message = "ok" if not missing else f"missing symbols: {', '.join(missing)}"
    return SymbolCheckReport(
        ok=not missing and lookup_error is None,
        found=found,
        missing=missing,
        library=_symbol_check_library_name(jit, library),
        message=message,
    )


def _symbol_check_library_name(jit: Any, library: Any | None) -> str | None:
    if library is not None:
        names = _facade_lookup_library_names(jit, library)
        return ",".join(names) if names else None
    if hasattr(jit, "main_library"):
        try:
            return str(jit.main_library.name)
        except Exception:
            return None
    target = getattr(jit, "main_jit_dylib", None)
    if callable(target):
        try:
            return str(target().name)
        except Exception:
            return None
    return None


def check_runtime_library(
    path: str | Path,
    symbols: str | Any,
):
    """Check whether a dynamic runtime library exports the required symbols."""

    from .runtime import check_dynamic_library_symbols

    return check_dynamic_library_symbols(path, required=list(_normalize_lookup_symbols(symbols)))


@dataclass(frozen=True)
class SectionInfo:
    """A section reported by LLVM object-file inspection."""

    name: str
    address: int
    size: int
    index: int
    text: bool
    data: bool
    bss: bool
    virtual: bool
    debug: bool

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "SectionInfo":
        return cls(
            name=str(value.get("name", "")),
            address=int(value.get("address", 0)),
            size=int(value.get("size", 0)),
            index=int(value.get("index", 0)),
            text=bool(value.get("text", False)),
            data=bool(value.get("data", False)),
            bss=bool(value.get("bss", False)),
            virtual=bool(value.get("virtual", False)),
            debug=bool(value.get("debug", False)),
        )


@dataclass(frozen=True)
class SymbolInfo:
    """A symbol reported by LLVM object-file inspection."""

    name: str
    address: int
    value: int
    size: int
    alignment: int
    type: str
    flags: int
    defined: bool
    global_symbol: bool
    weak: bool
    exported: bool
    absolute: bool

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "SymbolInfo":
        return cls(
            name=str(value.get("name", "")),
            address=int(value.get("address", 0)),
            value=int(value.get("value", 0)),
            size=int(value.get("size", 0)),
            alignment=int(value.get("alignment", 0)),
            type=str(value.get("type", "unknown")),
            flags=int(value.get("flags", 0)),
            defined=bool(value.get("defined", False)),
            global_symbol=bool(value.get("global", False)),
            weak=bool(value.get("weak", False)),
            exported=bool(value.get("exported", False)),
            absolute=bool(value.get("absolute", False)),
        )


@dataclass(frozen=True)
class RelocationInfo:
    """A relocation reported by LLVM object-file inspection."""

    section: str
    offset: int
    type: int
    type_name: str
    symbol: str

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "RelocationInfo":
        return cls(
            section=str(value.get("section", "")),
            offset=int(value.get("offset", 0)),
            type=int(value.get("type", 0)),
            type_name=str(value.get("type_name", "")),
            symbol=str(value.get("symbol", "")),
        )


@dataclass(frozen=True)
class ObjectInspection:
    """Structured inspection result for a relocatable object file."""

    format: str
    triple: str
    arch: str
    relocatable: bool
    sections: tuple[SectionInfo, ...]
    symbols: tuple[SymbolInfo, ...]
    relocations: tuple[RelocationInfo, ...]
    has_eh_frame: bool
    has_compact_unwind: bool
    has_exception_table: bool
    has_unwind_info: bool

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "ObjectInspection":
        return cls(
            format=str(value.get("format", "")),
            triple=str(value.get("triple", "")),
            arch=str(value.get("arch", "")),
            relocatable=bool(value.get("relocatable", False)),
            sections=tuple(SectionInfo.from_dict(item) for item in value.get("sections", [])),
            symbols=tuple(SymbolInfo.from_dict(item) for item in value.get("symbols", [])),
            relocations=tuple(RelocationInfo.from_dict(item) for item in value.get("relocations", [])),
            has_eh_frame=bool(value.get("has_eh_frame", False)),
            has_compact_unwind=bool(value.get("has_compact_unwind", False)),
            has_exception_table=bool(value.get("has_exception_table", False)),
            has_unwind_info=bool(value.get("has_unwind_info", False)),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible dictionary."""

        return {
            "format": self.format,
            "triple": self.triple,
            "arch": self.arch,
            "relocatable": self.relocatable,
            "sections": [section.__dict__ for section in self.sections],
            "symbols": [symbol.__dict__ for symbol in self.symbols],
            "relocations": [relocation.__dict__ for relocation in self.relocations],
            "has_eh_frame": self.has_eh_frame,
            "has_compact_unwind": self.has_compact_unwind,
            "has_exception_table": self.has_exception_table,
            "has_unwind_info": self.has_unwind_info,
        }

    def format_summary(self) -> str:
        """Return a compact human-readable summary."""

        return (
            f"{self.format} {self.arch} relocatable={self.relocatable} "
            f"symbols={len(self.symbols)} sections={len(self.sections)} "
            f"relocations={len(self.relocations)} unwind={self.has_unwind_info}"
        )


def _take_json_result(result: Any) -> dict[str, Any]:
    if not result.ok:
        raise LLVMError(take_error_message(result.error))
    if not result.value:
        return {}
    try:
        raw = ctypes.string_at(result.value).decode("utf-8")
    finally:
        native().lljit_string_destroy(result.value)
    return json.loads(raw)


def inspect_object(data: bytes) -> ObjectInspection:
    """Inspect object bytes without invoking external LLVM tools."""

    payload = bytes(data)
    result = native().lljit_inspect_object(payload, len(payload))
    return ObjectInspection.from_dict(_take_json_result(result))


def inspect_object_file(path: str | Path) -> ObjectInspection:
    """Inspect an object file without invoking external LLVM tools."""

    result = native().lljit_inspect_object_file(str(path).encode("utf-8"))
    return ObjectInspection.from_dict(_take_json_result(result))


def _inspect_object_input(object: bytes | str | Path) -> ObjectInspection:
    if isinstance(object, bytes):
        return inspect_object(object)
    return inspect_object_file(object)


def dump_symbols(object: bytes | str | Path) -> tuple[SymbolInfo, ...]:
    """Return symbols from object bytes or an object file."""

    return _inspect_object_input(object).symbols


def dump_sections(object: bytes | str | Path) -> tuple[SectionInfo, ...]:
    """Return sections from object bytes or an object file."""

    return _inspect_object_input(object).sections


def dump_relocations(object: bytes | str | Path) -> tuple[RelocationInfo, ...]:
    """Return relocations from object bytes or an object file."""

    return _inspect_object_input(object).relocations
