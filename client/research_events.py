"""Map world-scoped research callbacks to enabled AP candidate checks."""
from pathlib import Path

def event_checks(path,world_id,enabled):
    """enabled maps (pool, chip) to location; incomplete records are ignored."""
    try:lines=Path(path).read_bytes().decode('utf8').splitlines(keepends=True)
    except FileNotFoundError:return frozenset()
    result=set()
    for line in lines:
        if not line.endswith('\n'):continue
        fields=line.rstrip('\r\n').split('\t')
        if len(fields)!=3 or fields[0]!=world_id:continue
        location=enabled.get((fields[1],fields[2]))
        if location is not None:result.add(location)
    return frozenset(result)
