"""Names persisted by the game alongside each resource bundle."""
import hashlib
import re
from collections import defaultdict

_MARKER = re.compile(r'^APResource_([0-9a-f]{12})_(\d+)_(\d+)_(\d+)$', re.IGNORECASE)

class ResourceRecoveryError(RuntimeError):
    pass

def session_tag(seed, slot, world):
    return hashlib.sha256('\0'.join((seed, slot, world)).encode('utf8')).hexdigest()[:12]

def complete_receipts(names):
    groups=defaultdict(set)
    for name in names:
        match=_MARKER.fullmatch(name)
        if not match:continue
        tag,index,unit,total=match.groups()
        index=int(index);unit=int(unit);total=int(total)
        if not 1 <= total <= 100 or not 1 <= unit <= total:continue
        groups[(tag.lower(),index,total)].add(unit)
    return frozenset(f'resource:{tag}:{index}:{total}' for (tag,index,total),units in groups.items()
                     if len(units)==total)
