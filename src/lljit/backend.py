"""Narrow native LLVM backend helpers for Cy integration."""

from __future__ import annotations

import ctypes
import json
from contextlib import nullcontext
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from ._loader import cy_support_runtime_archive_path as _cy_support_runtime_archive_path
from ._loader import native, take_bytes_result, take_string_result


@dataclass(frozen=True)
class CyEHSupportReport:
    """Cy-shaped EH support summary for the backend adapter."""

    supported: bool
    jitlink: bool
    eh_frame_registration: bool
    platform_unwind: bool
    safe_entry: bool
    message: str
    runtime_symbols: bool = False
    cy_runtime_eh: bool = False


@dataclass(frozen=True)
class CyExecutableLinkerReport:
    """Cy-shaped final-artifact linker capability summary."""

    available: bool
    backend: str
    missing: tuple[str, ...]
    message: str
    strict_no_external_linker: bool = True
    details: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class CySupportRuntimeInfo:
    """Build-time metadata for the Cy support runtime embedded in ``lljit_native``."""

    available: bool
    sources: tuple[str, ...]
    source_count: int
    source_hash: str
    symbol_count: int


def _as_bytes(value: str | bytes, *, name: str) -> bytes:
    if isinstance(value, bytes):
        return value
    if isinstance(value, str):
        return value.encode("utf-8")
    raise TypeError(f"{name} must be str or bytes")


def _stage(profiler, name: str, **meta):
    if profiler is not None and hasattr(profiler, "stage"):
        return profiler.stage(name, **meta)
    return nullcontext()


def _event(profiler, name: str, **meta) -> None:
    if profiler is not None and hasattr(profiler, "event"):
        profiler.event(name, **meta)


def optimize_ir(ir: str | bytes, *, opt_level: int = 0, module_name: str | None = None) -> str:
    """Optimize textual LLVM IR through the native LLVM PassBuilder pipeline."""

    level = int(opt_level)
    if level < 0 or level > 3:
        raise ValueError(f"Invalid optimization level: {opt_level}")
    if level == 0:
        return ir.decode("utf-8") if isinstance(ir, bytes) else ir
    result = native().lljit_optimize_ir(
        None if module_name is None else _as_bytes(module_name, name="module_name"),
        _as_bytes(ir, name="ir"),
        level,
    )
    return take_string_result(result)


def verify_ir(ir: str | bytes, *, module_name: str | None = None) -> str:
    """Parse and verify textual LLVM IR through the native LLVM verifier."""

    result = native().lljit_verify_ir(
        None if module_name is None else _as_bytes(module_name, name="module_name"),
        _as_bytes(ir, name="ir"),
    )
    return take_string_result(result)


def link_ir_modules(
    main_ir: str | bytes,
    modules: Sequence[str | bytes] = (),
    *,
    opt_level: int = 0,
    module_name: str | None = None,
) -> str:
    """Link textual LLVM IR modules and optionally optimize the resulting module."""

    level = int(opt_level)
    if level < 0 or level > 3:
        raise ValueError(f"Invalid optimization level: {opt_level}")
    payloads = [_as_bytes(main_ir, name="main_ir")]
    payloads.extend(_as_bytes(module, name="modules") for module in modules)
    array_type = ctypes.c_char_p * len(payloads)
    array = array_type(*payloads)
    result = native().lljit_link_ir_modules(
        None if module_name is None else _as_bytes(module_name, name="module_name"),
        array,
        len(payloads),
        level,
    )
    return take_string_result(result)


def emit_object(ir: str | bytes, *, opt_level: int = 0, module_name: str | None = None) -> bytes:
    """Emit a native object file from textual LLVM IR."""

    level = int(opt_level)
    if level < 0 or level > 3:
        raise ValueError(f"Invalid optimization level: {opt_level}")
    result = native().lljit_emit_object(
        None if module_name is None else _as_bytes(module_name, name="module_name"),
        _as_bytes(ir, name="ir"),
        level,
    )
    return take_bytes_result(result)


def emit_object_file(
    ir: str | bytes,
    output_path: str | Path,
    *,
    opt_level: int = 0,
    module_name: str | None = None,
) -> None:
    """Emit a native object file from textual LLVM IR and write it to disk."""

    Path(output_path).write_bytes(emit_object(ir, opt_level=opt_level, module_name=module_name))


def cy_ir_builder_probe() -> str:
    """Return minimal LLVM IR produced by the native C++ LLVM IRBuilder path.

    This is a Cy producer-backend capability probe, not a general Python IR
    construction API. It proves the native layer can construct and verify LLVM
    IR through official C++ LLVM APIs while the full Cy producer provider is
    still being implemented.
    """

    return take_string_result(native().lljit_cy_ir_builder_probe())


def create_static_archive(output_path: str | Path, object_paths: Sequence[str | Path]) -> int:
    """Create a deterministic static archive from object files in-process."""

    output = Path(output_path)
    objects = [Path(path) for path in object_paths]
    if not objects:
        raise ValueError("create_static_archive requires at least one object file")
    payloads = [_as_bytes(str(path), name="object_paths") for path in objects]
    array_type = ctypes.c_char_p * len(payloads)
    array = array_type(*payloads)
    result = native().lljit_create_static_archive(
        _as_bytes(str(output), name="output_path"),
        array,
        len(payloads),
    )
    if not result.ok:
        from ._loader import take_error_message

        raise RuntimeError(take_error_message(result.error))
    return int(result.value)


def _parse_final_linker_capability_payload(payload: dict, *, artifact_kind: str) -> CyExecutableLinkerReport:
    missing = payload.get("missing", ())
    if not isinstance(missing, list):
        raise RuntimeError(f"invalid {artifact_kind} linker capability payload")
    details = payload.get("details", {})
    if not isinstance(details, dict):
        raise RuntimeError(f"invalid {artifact_kind} linker capability details")
    return CyExecutableLinkerReport(
        available=bool(payload.get("available", False)),
        backend=str(payload.get("backend", "lljit")),
        missing=tuple(str(item) for item in missing),
        message=str(payload.get("message", "")),
        strict_no_external_linker=bool(payload.get("strict_no_external_linker", True)),
        details=dict(details),
    )


def executable_linker_capabilities() -> CyExecutableLinkerReport:
    """Report whether final executable linking is available in-process."""

    payload = json.loads(take_string_result(native().lljit_executable_linker_capabilities()))
    return _parse_final_linker_capability_payload(payload, artifact_kind="executable")


def shared_library_linker_capabilities() -> CyExecutableLinkerReport:
    """Report whether final shared-library linking is available in-process."""

    payload = json.loads(take_string_result(native().lljit_shared_library_linker_capabilities()))
    return _parse_final_linker_capability_payload(payload, artifact_kind="shared-library")


def _path_array(paths: Sequence[str | Path]):
    payloads = [_as_bytes(str(path), name="extra_objects") for path in paths]
    if not payloads:
        return None, 0
    array_type = ctypes.c_char_p * len(payloads)
    return array_type(*payloads), len(payloads)


def link_executable(
    obj_path: str | Path,
    exe_path: str | Path,
    *,
    extra_objects: Sequence[str | Path] = (),
) -> int:
    """Link an executable in-process once the native linker backend exists."""

    array, count = _path_array(extra_objects)
    result = native().lljit_link_executable(
        _as_bytes(str(obj_path), name="obj_path"),
        _as_bytes(str(exe_path), name="exe_path"),
        array,
        count,
    )
    if not result.ok:
        from ._loader import take_error_message

        raise RuntimeError(take_error_message(result.error))
    return int(result.value)


def planned_executable_linker_args(
    obj_path: str | Path,
    exe_path: str | Path,
    *,
    extra_objects: Sequence[str | Path] = (),
) -> tuple[str, ...]:
    """Return the in-process Mach-O LLD arguments for diagnostics/tests.

    This does not invoke the linker and is available even when this build does
    not contain LLD. It exists so Cy can verify the planned final-artifact link
    inputs without falling back to ``clang++``.
    """

    array, count = _path_array(extra_objects)
    payload = json.loads(take_string_result(native().lljit_executable_linker_arguments(
        _as_bytes(str(obj_path), name="obj_path"),
        _as_bytes(str(exe_path), name="exe_path"),
        array,
        count,
    )))
    if not isinstance(payload, list):
        raise RuntimeError("invalid executable linker argument payload")
    return tuple(str(item) for item in payload)


def link_shared_library(
    obj_path: str | Path,
    shared_library_path: str | Path,
    *,
    extra_objects: Sequence[str | Path] = (),
) -> int:
    """Link a shared library in-process once the native linker backend exists."""

    array, count = _path_array(extra_objects)
    result = native().lljit_link_shared_library(
        _as_bytes(str(obj_path), name="obj_path"),
        _as_bytes(str(shared_library_path), name="shared_library_path"),
        array,
        count,
    )
    if not result.ok:
        from ._loader import take_error_message

        raise RuntimeError(take_error_message(result.error))
    return int(result.value)


def planned_shared_library_linker_args(
    obj_path: str | Path,
    shared_library_path: str | Path,
    *,
    extra_objects: Sequence[str | Path] = (),
) -> tuple[str, ...]:
    """Return the planned in-process Mach-O LLD dylib arguments."""

    array, count = _path_array(extra_objects)
    payload = json.loads(take_string_result(native().lljit_shared_library_linker_arguments(
        _as_bytes(str(obj_path), name="obj_path"),
        _as_bytes(str(shared_library_path), name="shared_library_path"),
        array,
        count,
    )))
    if not isinstance(payload, list):
        raise RuntimeError("invalid shared-library linker argument payload")
    return tuple(str(item) for item in payload)


def _cy_eh_support_report_from_diagnostics(report) -> CyEHSupportReport:
    validated = getattr(report, "validated_capabilities", None)
    reported = validated or getattr(report, "reported_capabilities", None)
    probe = getattr(report, "probe", None)
    return CyEHSupportReport(
        supported=bool(getattr(report, "ok", False)),
        jitlink=bool(getattr(reported, "jitlink_enabled", False)),
        eh_frame_registration=bool(getattr(reported, "supports_eh_frame_registration", False)),
        platform_unwind=bool(getattr(reported, "supports_platform_unwind", False)),
        safe_entry=bool(getattr(probe, "safe_entry_caught_uncaught_exception", False)),
        message=str(getattr(report, "message", "")),
    )


_CY_RUNTIME_EH_PROBE_IR = r"""
%cy_str = type { ptr, i64 }
%cy_eh_exception_object = type { i64, %cy_str, ptr }

declare void @cy_throw(ptr)
declare ptr @cy_begin_catch(ptr)
declare void @cy_end_catch()
declare i64 @cy_caught_exception_type_id(ptr)
declare i32 @__cy_personality_v0(i32, i32, i64, ptr, ptr)

@cy_probe_message = private unnamed_addr constant [1 x i8] zeroinitializer

define i64 @main() personality ptr @__cy_personality_v0 {
entry:
  %object = alloca %cy_eh_exception_object, align 8
  %type_id = getelementptr inbounds %cy_eh_exception_object, ptr %object, i32 0, i32 0
  store i64 42, ptr %type_id, align 8
  %message = getelementptr inbounds %cy_eh_exception_object, ptr %object, i32 0, i32 1
  %message_ptr = getelementptr inbounds %cy_str, ptr %message, i32 0, i32 0
  store ptr @cy_probe_message, ptr %message_ptr, align 8
  %message_len = getelementptr inbounds %cy_str, ptr %message, i32 0, i32 1
  store i64 0, ptr %message_len, align 8
  %payload = getelementptr inbounds %cy_eh_exception_object, ptr %object, i32 0, i32 2
  store ptr null, ptr %payload, align 8
  invoke void @cy_throw(ptr %object)
          to label %unexpected unwind label %catch

unexpected:
  ret i64 0

catch:
  %lp = landingpad { ptr, i32 }
          catch ptr null
  %exn = extractvalue { ptr, i32 } %lp, 0
  %caught = call ptr @cy_begin_catch(ptr %exn)
  %caught_type = call i64 @cy_caught_exception_type_id(ptr %caught)
  call void @cy_end_catch()
  ret i64 %caught_type
}
"""


def probe_cy_eh_support() -> CyEHSupportReport:
    """Return a compact Cy-oriented EH support report.

    This probes both the generic JITLink/native-unwind path and Cy's actual
    runtime exception ABI. The second step matters because cy-lang depends on
    ``cy_throw`` plus ``__cy_personality_v0`` being available as built-in LLJIT
    runtime symbols, not merely on a generic C++ throw/catch fixture.
    """

    try:
        from .diagnostics import explain_eh_capabilities

        generic = _cy_eh_support_report_from_diagnostics(explain_eh_capabilities())
        if not generic.supported:
            return generic
        if not cy_support_runtime_symbols():
            return CyEHSupportReport(
                supported=False,
                jitlink=generic.jitlink,
                eh_frame_registration=generic.eh_frame_registration,
                platform_unwind=generic.platform_unwind,
                safe_entry=generic.safe_entry,
                message="lljit native library was not built with Cy support runtime symbols",
                runtime_symbols=False,
                cy_runtime_eh=False,
            )
        result = run_ir(
            _CY_RUNTIME_EH_PROBE_IR,
            opt_level=0,
            module_name="cy_runtime_eh_probe",
            require_eh=True,
        )
        if result != 42:
            return CyEHSupportReport(
                supported=False,
                jitlink=generic.jitlink,
                eh_frame_registration=generic.eh_frame_registration,
                platform_unwind=generic.platform_unwind,
                safe_entry=generic.safe_entry,
                message=f"Cy runtime EH probe returned {result}, expected 42",
                runtime_symbols=True,
                cy_runtime_eh=False,
            )
        return CyEHSupportReport(
            supported=True,
            jitlink=generic.jitlink,
            eh_frame_registration=generic.eh_frame_registration,
            platform_unwind=generic.platform_unwind,
            safe_entry=generic.safe_entry,
            message=f"{generic.message}; Cy runtime EH validated",
            runtime_symbols=True,
            cy_runtime_eh=True,
        )
    except Exception as exc:
        return CyEHSupportReport(
            supported=False,
            jitlink=False,
            eh_frame_registration=False,
            platform_unwind=False,
            safe_entry=False,
            runtime_symbols=False,
            cy_runtime_eh=False,
            message=f"{type(exc).__name__}: {exc}",
        )


def run_ir(
    ir: str | bytes,
    *,
    opt_level: int = 0,
    module_name: str = "<cy-jit>",
    entry_symbol: str = "main",
    require_eh: bool = False,
    use_jitlink: bool = True,
    profiler=None,
) -> int:
    """Run a linked Cy LLVM IR module through the Cy-shaped LLJIT path.

    This intentionally hides the generic facade engine lifecycle from cy-lang:
    create the engine, attach Cy runtime symbols, validate EH when requested,
    add the module, call the safe ``i64()`` entrypoint, and close the engine.
    """

    level = int(opt_level)
    if level < 0 or level > 3:
        raise ValueError(f"Invalid optimization level: {opt_level}")

    from .diagnostics import require_eh as require_eh_capabilities
    from .facade import EntrySignature, LLJIT, LLJITOptions

    with _stage(
        profiler,
        "support.lljit.create_engine",
        opt_level=level,
        use_jitlink=use_jitlink,
        process_symbols=True,
    ):
        engine = LLJIT(
            LLJITOptions(
                opt_level=level,
                use_jitlink=use_jitlink,
                process_symbols=True,
            )
        )
    try:
        with _stage(profiler, "support.lljit.attach_runtime"):
            symbols = attach_cy_support_runtime(engine)
            _event(profiler, "support.lljit.runtime_symbols", symbol_count=len(symbols))
        if require_eh:
            with _stage(profiler, "support.lljit.require_eh"):
                require_eh_capabilities(engine)
        with _stage(profiler, "support.lljit.parse_verify_ir", module=module_name):
            verify_ir(ir, module_name=module_name)
        with _stage(profiler, "support.lljit.add_module", module=module_name):
            engine.add_ir(module_name, _as_bytes(ir, name="ir"))
        with _stage(profiler, "support.lljit.lookup_entry", entry_symbol=entry_symbol):
            entry = engine.entry_function(entry_symbol, EntrySignature.i64_0())
        with _stage(profiler, "support.lljit.run_entry", entry_symbol=entry_symbol):
            return int(entry.call_or_raise())
    finally:
        with _stage(profiler, "support.lljit.destroy_engine"):
            engine.close()


def cy_support_runtime_symbols() -> dict[str, int]:
    """Return Cy support-runtime symbols compiled into the native backend.

    An empty mapping means this ``lljit`` build was not configured with
    ``LLJIT_ENABLE_CY_SUPPORT_RUNTIME``. Callers that require strict Cy runtime
    support should treat that as a capability failure instead of falling back to
    per-run ``support.ll`` linking.
    """

    payload = json.loads(take_string_result(native().lljit_cy_support_runtime_symbols()))
    if not payload.get("available", False):
        return {}
    symbols = payload.get("symbols", {})
    if not isinstance(symbols, dict):
        raise RuntimeError("invalid Cy support runtime symbol payload")
    return {str(name): int(address) for name, address in symbols.items()}


def cy_support_runtime_info() -> CySupportRuntimeInfo:
    """Return build metadata for the Cy support runtime compiled into the backend."""

    payload = json.loads(take_string_result(native().lljit_cy_support_runtime_info()))
    sources = payload.get("sources", ())
    if not isinstance(sources, list):
        raise RuntimeError("invalid Cy support runtime info payload")
    symbols = cy_support_runtime_symbols()
    return CySupportRuntimeInfo(
        available=bool(payload.get("available", False)),
        sources=tuple(str(source) for source in sources),
        source_count=int(payload.get("source_count", len(sources))),
        source_hash=str(payload.get("source_hash", "")),
        symbol_count=len(symbols),
    )


def cy_support_runtime_archive_path() -> str | None:
    """Return the package-built Cy support runtime archive for final linking."""

    return _cy_support_runtime_archive_path()


def cy_support_runtime_link_artifacts() -> tuple[str, ...]:
    """Return support runtime artifacts required by file-producing Cy links."""

    archive = cy_support_runtime_archive_path()
    if not archive:
        return ()
    return (archive,)


def attach_cy_support_runtime(jit, *, required: bool = True) -> dict[str, int]:
    """Attach built-in Cy support-runtime symbols to a facade ``LLJIT`` engine."""

    symbols = cy_support_runtime_symbols()
    if required and not symbols:
        raise RuntimeError("lljit native library was not built with Cy support runtime symbols")
    if symbols:
        jit.add_symbols(symbols, mangle=True)
    return symbols
