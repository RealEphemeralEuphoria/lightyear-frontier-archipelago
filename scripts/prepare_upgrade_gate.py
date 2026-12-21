#!/usr/bin/env python3
"""Construct a staged chip/module gate config from slot IDs and saved unlocks."""
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'client'))
from upgrade_rules import is_bootstrap_chip_sink

def make_upgrade_config(*, upgrades, known, saved, sinks=None, experimental_locked_chip_sink=False):
    sinks=dict(sinks or {});lines=[]
    pairs=[(row['kind'],row['game_id']) for row in upgrades]
    if any(kind not in ('chip','module') or not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9_]+',name) for kind,name in pairs):
        raise ValueError('Invalid upgrade ID')
    for kind in ('chip','module'):
        lookup={}
        for name in known[kind]:
            if name.casefold() in lookup:raise ValueError('Ambiguous '+kind+' FNames')
            lookup[name.casefold()]=name
        incoming=[name for item_kind,name in pairs if item_kind==kind]
        if any(name.casefold() not in lookup for name in incoming):raise ValueError('Unknown '+kind+' ID')
        selected={lookup[name.casefold()] for name in incoming}
        if len(selected)!=len(incoming):raise ValueError('Duplicate upgrade IDs')
        if not selected:continue
        saved_names={name.casefold() for name in saved[kind]}
        if any(name.casefold() in saved_names for name in selected):raise ValueError('Gated '+kind+' IDs must start locked')
        available={name for name in known[kind] if name.casefold() in saved_names}-selected
        requested=sinks.get(kind)
        sink=lookup.get(requested.casefold()) if isinstance(requested,str) and requested else (sorted(available)[0] if available else None)
        # The first redirected unlock grants a selected unshuffled chip. One
        # replacement was verified in a disposable world; generic bridge and
        # full-seed behavior remain experimental.
        bootstrap=(kind=='chip' and experimental_locked_chip_sink and requested
                   and sink is not None and sink not in selected and is_bootstrap_chip_sink(kind,sink))
        if sink not in available and not bootstrap:raise ValueError('No already-unlocked '+kind+' replacement available; cannot safely prepare this gate')
        lines.append(kind+'_sink\t'+sink+'\n')
        lines.extend(kind+'\t'+name+'\n' for name in sorted(selected))
    if not lines:raise ValueError('No upgrades selected')
    return ''.join(lines)
