"""Staged typed construct/chip/module adapter, not tested against a live game."""
from bridge_engine import Snapshot
from grant_dispatch import WorldMismatch
from grant_retry import GrantReceipts

class MultiUnlockAdapter:
    def __init__(self, *, challenge, read_state, observed_checks, request_construct, request_upgrade, request_recipe=None, request_resource=None, resource_tag=None):
        self.challenge=challenge;self.read_state=read_state;self.observed_checks=observed_checks
        self.request_construct=request_construct;self.request_upgrade=request_upgrade;self.request_recipe=request_recipe;self.request_resource=request_resource;self.resource_tag=resource_tag;self.receipts=GrantReceipts()

    def saved_key(self,index,unlock):
        if unlock.startswith('resource:'):
            _,name,amount=unlock.split(':')
            return f'resource:{self.resource_tag}:{index}:{amount}'
        return unlock

    def snapshot(self):
        world=self.challenge();saved=self.read_state()
        unlocks=({f'construct:{name}' for name in saved.constructs} |
                 {f'chip:{name}' for name in saved.chips} |
                 {f'module:{name}' for name in saved.modules} |
                 {f'recipe:{name}' for name in saved.recipes} |
                 set(getattr(saved,'resource_receipts',())))
        return Snapshot(world,saved.world_id,frozenset(unlocks),frozenset(self.observed_checks(saved)),self.receipts.awaiting_save())

    def request_grant(self,expected_world,index,unlock):
        if self.challenge()!=expected_world:raise WorldMismatch('world changed before request')
        kind,separator,name=unlock.partition(':')
        if not separator or not name:raise ValueError('Expected a typed unlock ID')
        if kind=='construct':self.request_construct(world_id=expected_world,item_index=index,unlock=name)
        elif kind in ('chip','module'):self.request_upgrade(world_id=expected_world,item_index=index,kind=kind,unlock=name)
        elif kind=='recipe' and self.request_recipe is not None:self.request_recipe(world_id=expected_world,item_index=index,unlock=name)
        elif kind=='resource' and self.request_resource is not None:
            item,sep,amount=name.partition(':')
            if not sep or not amount.isdigit():raise ValueError('Invalid resource bundle')
            self.request_resource(world_id=expected_world,item_index=index,tag=self.resource_tag,item=item,amount=int(amount))
        else:raise ValueError('Unknown unlock type')
        self.receipts.add(index)
