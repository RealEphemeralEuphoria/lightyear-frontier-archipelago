"""Parse experimental quest observations; does not submit checks to Archipelago."""
from dataclasses import dataclass
from pathlib import Path

@dataclass(frozen=True)
class ObjectiveEvent:
    quest: str
    objective_id: str
    progress: int
    completed: bool

@dataclass(frozen=True)
class ArtifactCandidate:
    region: str
    value: int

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

def artifact_candidates(path):
    """Parse observed identities; these are not yet verified AP checks."""
    try: lines=Path(path).read_bytes().decode('utf8').splitlines(keepends=True)
    except FileNotFoundError: return []
    found=[]
    for line in lines:
        if not line.endswith('\n'): continue
        fields=line.rstrip('\r\n').split('\t')
        if len(fields)!=3 or fields[0]!='artifact_candidate' or not fields[1] or fields[1]=='None': continue
        try: value=int(fields[2])
        except ValueError: continue
        # IDs are signed int32 coordinate sums; valid world positions can
        # produce negative values.
        if -(2**31)<=value<2**31: found.append(ArtifactCandidate(fields[1],value))
    return found

def objective_events(path):
    """Reject old incomplete lines and unknown boolean encodings rather than guessing."""
    try: lines=Path(path).read_bytes().decode('utf8').splitlines(keepends=True)
    except FileNotFoundError: return []
    events=[]
    for line in lines:
        if not line.endswith('\n'): continue
        fields=line.rstrip('\r\n').split('\t')
        if len(fields)!=5 or fields[0]!='objective': continue
        _,quest,objective,progress,completed=fields
        if not quest or not objective or '<' in quest or '<' in objective or completed not in ('true','false'): continue
        try: value=int(progress)
        except ValueError: continue
        events.append(ObjectiveEvent(quest,objective,value,completed=='true'))
    return events
