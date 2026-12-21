"""Translate verified saved progress into configured experimental AP checks."""

def saved_checks(state, *, discovery_checks=None, delivery_checks=None, milestone_checks=None, objective_checks=None, objective_successors=None, objective_completed_quests=None, artifact_checks=None, region_checks=None, research_checks=None):
    """Return checks supported by the supplied slot-specific maps.

    Delivery mappings are group -> {zero-based completed tier: location ID}.
    Only wheat tiers from 0 to 2 have been compared to live events so far; other
    groups and tiers must not be mapped without verification.
    """
    result=set()
    discoveries={item.casefold() for item in state.discoveries}
    milestones={name.casefold() for name in state.milestones}
    for item,location in (discovery_checks or {}).items():
        if item.casefold() in discoveries:result.add(location)
    for milestone,location in (milestone_checks or {}).items():
        if milestone.casefold() in milestones:result.add(location)
    healthy={name.casefold() for name in state.healthy_regions}
    for region,location in (region_checks or {}).items():
        if region.casefold() in healthy:result.add(location)
    unlocked_chips={name.casefold() for name in state.chips}
    for chip,location in (research_checks or {}).items():
        if chip.casefold() in unlocked_chips:result.add(location)
    delivery_tiers={key.casefold():value for key,value in state.delivery_tiers.items()}
    if len(delivery_tiers)!=len(state.delivery_tiers):raise ValueError('ambiguous delivery group names')
    for group,mapping in (delivery_checks or {}).items():
        tier=delivery_tiers.get(group.casefold())
        if tier is None:continue
        for completed,location in mapping.items():
            if completed<tier:result.add(location)
    # Artifact values appear to be derived from coordinates. Only 40 values
    # were directly checked; remaining position-derived values are candidates.
    # Allow one integer of rounding drift, but never choose among overlaps.
    for _,value in state.artifacts:
        matches=[location for predicted,location in (artifact_checks or {}).items() if abs(predicted-value)<=1]
        if len(matches)>1:raise ValueError('ambiguous artifact value')
        if matches:result.add(matches[0])
    # A quest's objectives can disappear when it advances. This only observes
    # current records; it cannot recover objectives completed while offline.
    for (scope,quest,objective),(threshold,location) in (objective_checks or {}).items():
        groups=state.active_quests.get(scope,[])
        if len(groups)>1:
            raise ValueError('ambiguous quest owner; select a player before enabling objective checks')
        completed=state.completed_quests.get(scope,[])
        if (scope,quest,objective) in (objective_completed_quests or set()) and len(completed)>1:
            raise ValueError('ambiguous completed quest owner')
        if (scope,quest,objective) in (objective_completed_quests or set()) and completed and quest in completed[0]:
            result.add(location)
        if groups:
            active=groups[0].get(quest,{})
            if active.get(objective,-1)>=threshold or any(successor in active for successor in (objective_successors or {}).get((scope,quest,objective),())):
                result.add(location)
    return frozenset(result)
