"""Runtime integration helpers for language runtimes and host callbacks."""

from __future__ import annotations

import ctypes
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .diagnostics import ObjectInspection, inspect_object, inspect_object_file
from .errors import LLVMError, SymbolNotFoundError


@dataclass(frozen=True)
class RuntimeSpec:
    """Language-neutral runtime symbol specification."""

    name: str
    required_symbols: list[str] = field(default_factory=list)
    optional_symbols: list[str] = field(default_factory=list)
    personality_symbols: list[str] = field(default_factory=list)
    throw_symbols: list[str] = field(default_factory=list)
    catch_symbols: list[str] = field(default_factory=list)
    version_symbols: list[str] = field(default_factory=list)

    @staticmethod
    def from_symbols(
        name: str,
        *,
        required: list[str],
        optional: list[str] | None = None,
        personality: list[str] | None = None,
        throw: list[str] | None = None,
        catch: list[str] | None = None,
        version: list[str] | None = None,
    ) -> "RuntimeSpec":
        return RuntimeSpec(
            name=name,
            required_symbols=list(required),
            optional_symbols=list(optional or []),
            personality_symbols=list(personality or []),
            throw_symbols=list(throw or []),
            catch_symbols=list(catch or []),
            version_symbols=list(version or []),
        )


@dataclass(frozen=True)
class SymbolCheckReport:
    """Result of checking required symbols after attaching runtime symbols."""

    ok: bool
    found: dict[str, int]
    missing: list[str]
    library: str | None
    message: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    def format(self) -> str:
        if self.ok:
            return f"symbol check ok: {len(self.found)} found"
        return f"symbol check failed: missing {', '.join(self.missing)}"


@dataclass(frozen=True)
class RuntimeLibraryReport:
    """Result of checking symbols exported by a dynamic runtime library."""

    path: str
    loadable: bool
    found_symbols: list[str]
    missing_symbols: list[str]
    error: str | None = None

    @property
    def ok(self) -> bool:
        """Return whether the library loaded and all required symbols exist."""

        return self.loadable and not self.missing_symbols and self.error is None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

    def format(self) -> str:
        if not self.loadable:
            return f"runtime library load failed: {self.error or self.path}"
        if self.missing_symbols:
            return f"runtime library symbol check failed: missing {', '.join(self.missing_symbols)}"
        return f"runtime library symbol check ok: {len(self.found_symbols)} found"


@dataclass
class RuntimeLibrary:
    """Dynamic runtime library descriptor."""

    path: str
    spec: RuntimeSpec | None = None
    report: RuntimeLibraryReport | None = None

    def check_symbols(self) -> RuntimeLibraryReport:
        report = check_dynamic_library_symbols(self.path, spec=self.spec)
        self.report = report
        return report

    def attach(self, jit) -> None:
        jit.load_dynamic_library(self.path)
        if self.spec is not None:
            self.require_symbols(jit)

    def require_symbols(self, jit=None) -> None:
        if self.spec is None:
            return
        if jit is None:
            report = self.check_symbols()
            if not report.loadable:
                raise LLVMError(report.error or f"runtime library cannot be loaded: {self.path}")
            if report.missing_symbols:
                raise SymbolNotFoundError(f"missing runtime symbols: {', '.join(report.missing_symbols)}")
            return
        from .diagnostics import check_required_symbols

        report = check_required_symbols(jit, self.spec.required_symbols)
        if not report.ok:
            raise SymbolNotFoundError(report.message)


def load_dynamic_library(path: str, *, spec: RuntimeSpec | None = None) -> RuntimeLibrary:
    return RuntimeLibrary(path=path, spec=spec)


def attach_dynamic_library(jit, path: str, *, spec: RuntimeSpec | None = None) -> RuntimeLibrary:
    library = RuntimeLibrary(path=path, spec=spec)
    library.attach(jit)
    return library


def check_dynamic_library_symbols(
    path: str | Path,
    *,
    spec: RuntimeSpec | None = None,
    required: list[str] | None = None,
    optional: list[str] | None = None,
) -> RuntimeLibraryReport:
    """Check runtime-symbol coverage from a local dynamic library.

    This uses platform dynamic-loader lookup through ``ctypes``. It reports
    load failures separately from missing symbols so runtime diagnostics can
    distinguish a bad library path from an incomplete ABI.
    """

    library_path = str(path)
    required_symbols = list(required if required is not None else (spec.required_symbols if spec else []))
    optional_symbols = list(optional if optional is not None else (spec.optional_symbols if spec else []))
    requested_symbols = tuple(dict.fromkeys([*required_symbols, *optional_symbols]))
    try:
        library = ctypes.CDLL(library_path)
    except OSError as exc:
        return RuntimeLibraryReport(
            path=library_path,
            loadable=False,
            found_symbols=[],
            missing_symbols=required_symbols,
            error=str(exc) or exc.__class__.__name__,
        )

    found = [symbol for symbol in requested_symbols if _dynamic_library_has_symbol(library, symbol)]
    missing = [symbol for symbol in required_symbols if symbol not in found]
    return RuntimeLibraryReport(
        path=library_path,
        loadable=True,
        found_symbols=found,
        missing_symbols=missing,
        error=None,
    )


def attach_symbols(
    jit,
    symbols: dict[str, int],
    *,
    name: str | None = None,
    required: list[str] | None = None,
) -> SymbolCheckReport:
    """Attach absolute symbols to a JIT and report required-symbol coverage."""

    jit.add_symbols(symbols)
    required_symbols = list(required or symbols.keys())
    found = {symbol: address for symbol, address in symbols.items() if symbol in required_symbols}
    missing = [symbol for symbol in required_symbols if symbol not in found]
    return SymbolCheckReport(
        ok=not missing,
        found=found,
        missing=missing,
        library=name,
        message="ok" if not missing else f"missing symbols: {', '.join(missing)}",
    )


def check_object_symbols(
    object: ObjectInspection | bytes | str | Path,
    *,
    spec: RuntimeSpec | None = None,
    required: list[str] | None = None,
    optional: list[str] | None = None,
    library: str | None = None,
    defined_only: bool = True,
) -> SymbolCheckReport:
    """Check runtime-symbol coverage from LLVM object-file inspection.

    Symbol names are matched both exactly and with one leading underscore
    stripped. This keeps reports stable across Mach-O and ELF-style object
    symbol spelling.
    """

    inspection = _object_inspection(object)
    required_symbols = list(required if required is not None else (spec.required_symbols if spec else []))
    optional_symbols = list(optional if optional is not None else (spec.optional_symbols if spec else []))
    requested_symbols = tuple(dict.fromkeys([*required_symbols, *optional_symbols]))
    available = _object_symbol_index(inspection, defined_only=defined_only)

    found = {
        symbol: available[symbol]
        for symbol in requested_symbols
        if symbol in available
    }
    missing = [symbol for symbol in required_symbols if symbol not in found]
    return SymbolCheckReport(
        ok=not missing,
        found=found,
        missing=missing,
        library=library if library is not None else (spec.name if spec is not None else None),
        message="ok" if not missing else f"missing symbols: {', '.join(missing)}",
    )


def _object_inspection(object: ObjectInspection | bytes | str | Path) -> ObjectInspection:
    if isinstance(object, ObjectInspection):
        return object
    if isinstance(object, bytes):
        return inspect_object(object)
    return inspect_object_file(object)


def _object_symbol_index(inspection: ObjectInspection, *, defined_only: bool) -> dict[str, int]:
    symbols: dict[str, int] = {}
    for symbol in inspection.symbols:
        if defined_only and not symbol.defined:
            continue
        address = int(symbol.address or symbol.value)
        for name in _object_symbol_aliases(symbol.name):
            symbols.setdefault(name, address)
    return symbols


def _object_symbol_aliases(name: str) -> tuple[str, ...]:
    if name.startswith("_") and len(name) > 1:
        return (name, name[1:])
    return (name,)


def address_of_ctypes_function(fn) -> int:
    """Return the address of a ctypes function/callback.

    The caller must keep ``fn`` alive for as long as JIT code can call it.
    """

    address = ctypes.cast(fn, ctypes.c_void_p).value
    if address is None:
        raise ValueError("ctypes function has no address")
    return int(address)


def address_of_symbol(name: str, *, library_path: str | None = None) -> int | None:
    """Best-effort lookup of a process or dynamic-library symbol address."""

    library = ctypes.CDLL(None if library_path is None else library_path)
    try:
        symbol = getattr(library, name)
    except AttributeError:
        return None
    address = ctypes.cast(symbol, ctypes.c_void_p).value
    return None if address is None else int(address)


def _dynamic_library_has_symbol(library, name: str) -> bool:
    try:
        getattr(library, name)
        return True
    except AttributeError:
        pass
    try:
        ctypes.c_void_p.in_dll(library, name)
        return True
    except (AttributeError, ValueError):
        return False
