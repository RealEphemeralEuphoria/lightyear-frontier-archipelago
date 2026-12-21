"""Turn persisted item discoveries into AP checks for the experimental bridge.

Only use explicit IDs from the configured slot. Only wheat delivery tiers from 0 to 2
have been checked against live events; quests need a separate source. The
caller still must verify live WorldId on the game thread.
"""
from correlated_adapter import SavedState
from saved_state import read_state
from save_checks import saved_checks

class DiscoverySnapshot:
    def __init__(self,save_path,checks,*,delivery_checks=None,milestone_checks=None,objective_checks=None,objective_successors=None,objective_completed_quests=None,artifact_checks=None,region_checks=None,research_checks=None,reader=read_state):
        self.save_path=save_path
        self.checks=dict(checks)
        if any(not isinstance(name,str) or not name or not isinstance(location,int) or isinstance(location,bool) for name,location in self.checks.items()):
            raise ValueError('discovery mapping must contain item names and integer location IDs')
        if len(set(self.checks.values()))!=len(self.checks):
            raise ValueError('discovery location IDs must be unique')
        if len({name.casefold() for name in self.checks})!=len(self.checks):
            raise ValueError('discovery FNames must be unique ignoring case')
        self.delivery_checks={group:dict(tiers) for group,tiers in (delivery_checks or {}).items()}
        self.milestone_checks=dict(milestone_checks or {})
        self.objective_checks=dict(objective_checks or {})
        self.objective_successors=dict(objective_successors or {})
        self.objective_completed_quests=set(objective_completed_quests or ())
        self.artifact_checks=dict(artifact_checks or {})
        self.region_checks=dict(region_checks or {})
        self.research_checks=dict(research_checks or {})
        if any(not isinstance(name,str) or not name for name in self.delivery_checks):raise ValueError('invalid delivery group')
        if any(not isinstance(name,str) or not name for name in self.milestone_checks):raise ValueError('invalid milestone mapping')
        if len({name.casefold() for name in self.delivery_checks})!=len(self.delivery_checks):raise ValueError('delivery FNames must be unique ignoring case')
        if len({name.casefold() for name in self.milestone_checks})!=len(self.milestone_checks):raise ValueError('milestone FNames must be unique ignoring case')
        ids=list(self.checks.values())
        for name,location in self.region_checks.items():
            if not isinstance(name,str) or not name or not isinstance(location,int) or isinstance(location,bool):raise ValueError('invalid region mapping')
            ids.append(location)
        for name,location in self.research_checks.items():
            if not isinstance(name,str) or not name or not isinstance(location,int) or isinstance(location,bool):raise ValueError('invalid research mapping')
            ids.append(location)
        for value,location in self.artifact_checks.items():
            if not isinstance(value,int) or isinstance(value,bool) or not isinstance(location,int) or isinstance(location,bool):raise ValueError('invalid artifact mapping')
            ids.append(location)
        artifact_values=sorted(self.artifact_checks)
        if any(b-a<=2 for a,b in zip(artifact_values,artifact_values[1:])):raise ValueError('artifact value match ranges overlap')
        for milestone,location in self.milestone_checks.items():
            if not isinstance(milestone,str) or not milestone or not isinstance(location,int) or isinstance(location,bool):
                raise ValueError('invalid milestone mapping')
            ids.append(location)
        for key,value in self.objective_checks.items():
            if not isinstance(key,tuple) or len(key)!=3 or key[0] not in ('shared','personal') or any(not isinstance(x,str) or not x for x in key):
                raise ValueError('invalid quest objective key')
            if not isinstance(value,tuple) or len(value)!=2:
                raise ValueError('invalid quest objective mapping')
            threshold,location=value
            if not isinstance(threshold,int) or isinstance(threshold,bool) or threshold<1 or not isinstance(location,int) or isinstance(location,bool):
                raise ValueError('invalid quest threshold or location')
            ids.append(location)
        for key,successors in self.objective_successors.items():
            if key not in self.objective_checks or not isinstance(successors,(tuple,list)) or not successors or any(not isinstance(s,str) or not s for s in successors):
                raise ValueError('invalid objective successor mapping')
        if not self.objective_completed_quests<=self.objective_checks.keys():raise ValueError('completed quest rule requires an objective mapping')
        for group,tiers in self.delivery_checks.items():
            if not isinstance(group,str) or not group: raise ValueError('invalid delivery group')
            for tier,location in tiers.items():
                if not isinstance(tier,int) or isinstance(tier,bool) or tier<0 or not isinstance(location,int) or isinstance(location,bool):
                    raise ValueError('invalid delivery tier or location')
                ids.append(location)
        if len(set(ids))!=len(ids):raise ValueError('location IDs must be unique across check categories')
        self.reader=reader
    def __call__(self):
        state=self.reader(self.save_path)
        checks=saved_checks(state,discovery_checks=self.checks,delivery_checks=self.delivery_checks,milestone_checks=self.milestone_checks,objective_checks=self.objective_checks,objective_successors=self.objective_successors,objective_completed_quests=self.objective_completed_quests,artifact_checks=self.artifact_checks,region_checks=self.region_checks,research_checks=self.research_checks)
        return SavedState(state.world_id,state.constructs,checks)
