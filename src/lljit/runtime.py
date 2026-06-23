"""Runtime integration helpers for language runtimes and host callbacks."""

from __future__ import annotations

import ctypes
from dataclasses import asdict, dataclass, field

from .errors import SymbolNotFoundError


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
    ) -> "RuntimeSpec":
        return RuntimeSpec(
            name=name,
            required_symbols=list(required),
            optional_symbols=list(optional or []),
            personality_symbols=list(personality or []),
            throw_symbols=list(throw or []),
            catch_symbols=list(catch or []),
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


@dataclass
class RuntimeLibrary:
    """Dynamic runtime library descriptor."""

    path: str
    spec: RuntimeSpec | None = None
    report: object | None = None

    def check_symbols(self):
        raise NotImplementedError("dynamic runtime library symbol inspection is not implemented yet")

    def attach(self, jit) -> None:
        jit.load_dynamic_library(self.path)
        if self.spec is not None:
            self.require_symbols(jit)

    def require_symbols(self, jit=None) -> None:
        if jit is None:
            raise NotImplementedError("require_symbols needs a JIT until dynamic library inspection lands")
        missing = [name for name in self.spec.required_symbols if jit.find_symbol(name) is None] if self.spec else []
        if missing:
            raise SymbolNotFoundError(f"missing runtime symbols: {', '.join(missing)}")


def load_dynamic_library(path: str, *, spec: RuntimeSpec | None = None) -> RuntimeLibrary:
    return RuntimeLibrary(path=path, spec=spec)


def attach_dynamic_library(jit, path: str, *, spec: RuntimeSpec | None = None) -> RuntimeLibrary:
    library = RuntimeLibrary(path=path, spec=spec)
    library.attach(jit)
    return library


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
