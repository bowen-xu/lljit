"""Environment and native-library diagnostics."""

from __future__ import annotations

import ctypes
import itertools
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ._loader import native, take_error_message
from .errors import LLVMError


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
    cleanup_ran: bool
    cleanup_count: int
    cleanup_resume_caught_by_safe_entry: bool
    rethrow_caught_by_safe_entry: bool
    rethrow_cleanup_ran: bool
    rethrow_cleanup_count: int
    return_value: int | None
    error: str | None
    uncaught_error: str | None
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
            "cleanup_ran": self.cleanup_ran,
            "cleanup_count": self.cleanup_count,
            "cleanup_resume_caught_by_safe_entry": self.cleanup_resume_caught_by_safe_entry,
            "rethrow_caught_by_safe_entry": self.rethrow_caught_by_safe_entry,
            "rethrow_cleanup_ran": self.rethrow_cleanup_ran,
            "rethrow_cleanup_count": self.rethrow_cleanup_count,
            "return_value": self.return_value,
            "error": self.error,
            "uncaught_error": self.uncaught_error,
            "cleanup_error": self.cleanup_error,
            "rethrow_error": self.rethrow_error,
        }

    def format_summary(self) -> str:
        """Return a compact human-readable summary."""

        return (
            f"ok={self.ok} jitlink={self.jitlink_enabled} platform={self.platform_abi} "
            f"landingpad={self.jit_landingpad_caught} safe_entry_uncaught={self.safe_entry_caught_uncaught_exception} "
            f"cleanup={self.cleanup_ran} rethrow={self.rethrow_caught_by_safe_entry} value={self.return_value} "
            f"message={self.message}"
        )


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
                cleanup_ran=False,
                cleanup_count=0,
                cleanup_resume_caught_by_safe_entry=False,
                rethrow_caught_by_safe_entry=False,
                rethrow_cleanup_ran=False,
                rethrow_cleanup_count=0,
                return_value=None,
                error=None,
                uncaught_error=None,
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
        ok = caught and safe_entry_caught_uncaught and cleanup_resume_caught and rethrow_caught
        return EHProbeReport(
            ok=ok,
            message="JIT landingpad, cleanup, rethrow, and safe entry handled native C++ exceptions" if ok else "EH probe did not validate all exception paths",
            jitlink_enabled=bool(caps.jitlink_enabled),
            platform_abi=caps.platform_abi,
            jit_landingpad_caught=caught,
            safe_entry_ok=bool(result.ok),
            safe_entry_uncaught_exception=bool(result.uncaught_exception),
            safe_entry_caught_uncaught_exception=safe_entry_caught_uncaught,
            cleanup_ran=cleanup_ran,
            cleanup_count=cleanup_count,
            cleanup_resume_caught_by_safe_entry=cleanup_resume_caught,
            rethrow_caught_by_safe_entry=rethrow_caught,
            rethrow_cleanup_ran=rethrow_cleanup_ran,
            rethrow_cleanup_count=rethrow_cleanup_count,
            return_value=value,
            error=error,
            uncaught_error=uncaught_error,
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
            cleanup_ran=False,
            cleanup_count=0,
            cleanup_resume_caught_by_safe_entry=False,
            rethrow_caught_by_safe_entry=False,
            rethrow_cleanup_ran=False,
            rethrow_cleanup_count=0,
            return_value=None,
            error=str(exc) or exc.__class__.__name__,
            uncaught_error=None,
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

    report = explain_eh_capabilities(jit)
    if report.validated_capabilities is None:
        detail = report.probe.error or report.probe.message
        raise LLVMError(f"{report.message}: {detail}")
    return report.validated_capabilities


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


def dump_symbols(path: str | Path) -> tuple[SymbolInfo, ...]:
    """Return symbols from an object file."""

    return inspect_object_file(path).symbols


def dump_sections(path: str | Path) -> tuple[SectionInfo, ...]:
    """Return sections from an object file."""

    return inspect_object_file(path).sections


def dump_relocations(path: str | Path) -> tuple[RelocationInfo, ...]:
    """Return relocations from an object file."""

    return inspect_object_file(path).relocations
