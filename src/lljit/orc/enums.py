"""Small ORC enum/value helpers exposed to Python users."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class JITSymbolFlags:
    """Python representation of common ORC JIT symbol flags."""

    exported: bool = True
    weak: bool = False
    callable: bool = True
    materialization_side_effects_only: bool = False
    common: bool = False
    absolute: bool = False
    has_error: bool = False
    raw: int = 0
    target_flags: int = 0

    @classmethod
    def from_raw(cls, raw: int, target_flags: int = 0) -> "JITSymbolFlags":
        """Create flags from LLVM's raw ``JITSymbolFlags`` bitset."""

        return cls(
            exported=bool(raw & 0x10),
            weak=bool(raw & 0x02),
            callable=bool(raw & 0x20),
            materialization_side_effects_only=bool(raw & 0x40),
            common=bool(raw & 0x04),
            absolute=bool(raw & 0x08),
            has_error=bool(raw & 0x01),
            raw=int(raw),
            target_flags=int(target_flags),
        )


@dataclass(frozen=True)
class JITEvaluatedSymbol:
    """Address and flags for a resolved JIT symbol."""

    address: int
    flags: JITSymbolFlags = JITSymbolFlags()


class LookupKind:
    """Lookup kind names matching ORC concepts."""

    STATIC = "static"
    DLSYM = "dlsym"


class SymbolLookupFlags:
    """Symbol lookup flag names matching ORC concepts."""

    REQUIRED = "required"
    WEAKLY_REFERENCED = "weakly_referenced"


class SymbolState:
    """Symbol state names matching ORC materialization states."""

    NEVER_SEARCHED = "never_searched"
    MATERIALIZING = "materializing"
    RESOLVED = "resolved"
    EMITTED = "emitted"
    READY = "ready"


class JITDylibLookupFlags:
    """JITDylib lookup flag names matching ORC concepts."""

    MATCH_EXPORTED_SYMBOLS_ONLY = "match_exported_symbols_only"
    MATCH_ALL_SYMBOLS = "match_all_symbols"
