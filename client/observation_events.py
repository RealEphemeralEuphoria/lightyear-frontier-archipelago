"""Parse experimental quest observations; does not submit checks to Archipelago."""
from dataclasses import dataclass
from pathlib import Path

@dataclass(frozen=True)
class QuestCompletionCandidate:
    world_id: str
    quest: str
    objective_id: str

def quest_completion_candidates(path, *, world_id):
    """Read complete, explicitly world-scoped candidate events (not AP checks)."""
    try: lines=Path(path).read_bytes().decode('utf8').splitlines(keepends=True)
    except FileNotFoundError:return []
    found=[]
    for line in lines:
        if not line.endswith('\n'):continue
        fields=line.rstrip('\r\n').split('\t')
        if len(fields)!=3 or fields[0]!=world_id or any(not field or field=='None' for field in fields):continue
        found.append(QuestCompletionCandidate(*fields))
    return found
