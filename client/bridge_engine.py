"""Experimental core joining a bound AP journal to a game adapter.

The adapter must produce fresh snapshots of the loaded world, use a save-bound
event source, and recheck identity on the game thread before executing a grant.
The experimental client uses this engine; game-side coverage and progression
rules remain incomplete. Do not supply unscoped probe logs to this module.
"""
from dataclasses import dataclass
from grant_dispatch import WorldMismatch, process_one
from resource_transport import ResourceGrantDeferred
from session import SessionError

@dataclass(frozen=True)
class Snapshot:
    live_world_id: str
    saved_world_id: str
    saved_unlocks: frozenset
    observed_checks: frozenset
    grant_receipts: frozenset = frozenset()

class BridgeEngine:
    def __init__(self, session, adapter, registry, *, noop_items=frozenset()):
        self.session=session
        self.adapter=adapter
        self.registry=dict(registry)
        self.noop_items=frozenset(noop_items)
        if self.noop_items.intersection(self.registry):
            raise ValueError('An item cannot be both a test token and a blueprint')

    def tick(self):
        """Journal observed checks and process one pending grant.

        Returns AP packets to send. `adapter.request_grant` must be idempotent
        and fail closed if the currently loaded WorldId changes. A return from
        that method is not treated as confirmation; a later saved snapshot is.
        """
        if not self.session.connected or self.session.journal is None:
            raise SessionError('AP session not connected')
        snapshot=self.adapter.snapshot()
        expected=self.session.journal.binding()[2]
        if not expected or snapshot.live_world_id!=expected or snapshot.saved_world_id!=expected:
            raise WorldMismatch('live or saved world does not match AP session')
        # The adapter must authenticate and correlate these receipts to this
        # game session; a bare historical log line is not sufficient.
        for index in snapshot.grant_receipts:
            if not self.session.journal.has_intent(index):
                raise SessionError('Game returned a receipt without a matching grant intent')
            self.session.journal.record_receipt(index)
        unknown=snapshot.observed_checks-self.session.valid_locations
        if unknown: raise SessionError('Game adapter returned checks outside this slot')
        prior=set(self.session.journal.checks())
        new=snapshot.observed_checks-prior
        packets=[]
        if new:packets.append(self.session.observe_checks(sorted(new)))
        # A seed can contain hundreds of effect-free filler items. Drain those
        # and already-confirmed grants in the same tick, but stop immediately
        # after requesting a new game-side effect: the snapshot predates it.
        status='idle';last_confirmed=None
        for _ in range(256):
            try:
                status=process_one(self.session.journal,
                    runtime_world_id=snapshot.live_world_id,saved_world_id=snapshot.saved_world_id,
                    saved_unlocks=snapshot.saved_unlocks,registry=self.registry,
                    request=lambda index,name:self.adapter.request_grant(expected,index,name),
                    awaiting_save=snapshot.grant_receipts,noop_items=self.noop_items,
                    saved_key=getattr(self.adapter,'saved_key',lambda index,unlock:unlock))
            except ResourceGrantDeferred:
                status='deferred'
                break
            if status in ('confirmed','confirmed_noop'):last_confirmed=status
            else:
                if status=='idle' and last_confirmed is not None:status=last_confirmed
                break
        return packets,status
