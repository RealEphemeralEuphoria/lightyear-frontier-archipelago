"""Shared upgrade-gate sink rules for preparation and bridge validation."""
from __future__ import annotations

BOOTSTRAP_CHIP_CASEFOLD = 'sproutvolley0'


def is_bootstrap_chip_sink(kind: str, name) -> bool:
    return kind == 'chip' and isinstance(name, str) and name.casefold() == BOOTSTRAP_CHIP_CASEFOLD


def is_allowed_upgrade_sink(kind: str, sink, gated_casefold, owned_casefold) -> bool:
    if not isinstance(sink, str) or not sink:
        return False
    key = sink.casefold()
    if key in gated_casefold:
        return False
    return key in owned_casefold or is_bootstrap_chip_sink(kind, sink)
