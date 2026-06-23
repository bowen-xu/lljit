"""ORC symbol value objects."""

from __future__ import annotations

from .enums import JITEvaluatedSymbol, JITSymbolFlags

SymbolMap = dict[str, JITEvaluatedSymbol]
SymbolAliasMap = dict[str, str]

__all__ = [
    "JITEvaluatedSymbol",
    "JITSymbolFlags",
    "SymbolAliasMap",
    "SymbolMap",
]
