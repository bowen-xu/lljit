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

    def to_raw(self) -> int:
        """Return LLVM's raw ``JITSymbolFlags`` bitset for these fields."""

        raw = int(self.raw)
        if self.has_error:
            raw |= 0x01
        if self.weak:
            raw |= 0x02
        if self.common:
            raw |= 0x04
        if self.absolute:
            raw |= 0x08
        if self.exported:
            raw |= 0x10
        if self.callable:
            raw |= 0x20
        if self.materialization_side_effects_only:
            raw |= 0x40
        return raw

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-friendly representation of the symbol flags."""

        return {
            "exported": self.exported,
            "weak": self.weak,
            "callable": self.callable,
            "materialization_side_effects_only": self.materialization_side_effects_only,
            "common": self.common,
            "absolute": self.absolute,
            "has_error": self.has_error,
            "raw": self.to_raw(),
            "target_flags": int(self.target_flags),
        }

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

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> "JITSymbolFlags":
        """Create flags from a mapping produced by ``to_dict``."""

        return cls(
            exported=bool(data.get("exported", True)),
            weak=bool(data.get("weak", False)),
            callable=bool(data.get("callable", True)),
            materialization_side_effects_only=bool(data.get("materialization_side_effects_only", False)),
            common=bool(data.get("common", False)),
            absolute=bool(data.get("absolute", False)),
            has_error=bool(data.get("has_error", False)),
            raw=int(data.get("raw", 0)),
            target_flags=int(data.get("target_flags", 0)),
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
