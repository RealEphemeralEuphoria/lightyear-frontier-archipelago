"""Experimental adapter wiring a correlated grant transport to BridgeEngine.

Not wired to game events or actual save snapshots. Callers must supply a
save-bound event source, fresh save snapshots, and a fresh identity challenge.
The game must recheck WorldId at grant execution. Single client only.
"""
from dataclasses import dataclass
from bridge_engine import Snapshot
from correlated_bridge import request_grant
from grant_dispatch import WorldMismatch
from grant_retry import GrantReceipts

@dataclass(frozen=True)
class SavedState:
    world_id: str
    unlocks: frozenset
    observed_checks: frozenset

class CorrelatedAdapter:
    def __init__(self, *, challenge, read_saved_state, transport_dir, request=request_grant):
        self.challenge=challenge;self.read_saved_state=read_saved_state
        self.transport_dir=transport_dir;self.request=request;self.receipts=GrantReceipts()
    def snapshot(self):
        live=self.challenge()
        saved=self.read_saved_state()
        return Snapshot(live,saved.world_id,saved.unlocks,saved.observed_checks,self.receipts.awaiting_save())
    def request_grant(self,expected_world,index,name):
        # Early client-side check is useful but insufficient; the game adapter
        # must repeat this comparison immediately before making the actual call.
        if self.challenge()!=expected_world: raise WorldMismatch('world changed before request')
        self.request(self.transport_dir,world_id=expected_world,item_index=index,unlock=name)
        # Correlated invocation receipt only; BridgeEngine still waits for a
        # subsequent saved snapshot containing the unlocked blueprint.
        self.receipts.add(index)
