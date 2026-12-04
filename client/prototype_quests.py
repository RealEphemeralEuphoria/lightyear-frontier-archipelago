"""Four observed/inferred quest checks for the experimental transport world."""
from observation_events import quest_completion_candidates
import json,pathlib

BASE=1078900000
FIRST_DELIVERY='Flag.(GameplayTags=((TagName="Flag.World.Deliveries.FirstDelivery")))'
QUESTS={('shared','Delivery',FIRST_DELIVERY):(1,BASE+6),
        ('personal','MechParts','Construct.OilPresser1'):(1,BASE+7),
        ('personal','MechParts','Construct.Assembler1'):(1,BASE+8),
        ('shared','Craft','Construct.SeedMaker1'):(1,BASE+9)}
SUCCESSORS={('shared','Craft','Construct.SeedMaker1'):('ItemTag.Craft.SmallSeed1',)}
COMPLETED_QUEST_RULES={('shared','Craft','Construct.SeedMaker1')}
EVENT_ROWS=json.loads((pathlib.Path(__file__).resolve().parents[1]/'worlds/lightyear_frontier/quest_events.json').read_text(encoding='utf8'))
COMPLETION_ROWS=json.loads((pathlib.Path(__file__).resolve().parents[1]/'worlds/lightyear_frontier/completed_quest_checks.json').read_text(encoding='utf8'))
# The four objectives below lie on the main QFlow_BasicBase route. The
# Recycle objective is on a separate optional branch. Farm Center callback IDs
# are inferred from the observed formats; completed-quest recovery does not
# depend on those inferred runtime strings.
EVENT_COMPLETED_QUEST_RULES={(row['scope'],row['quest'],row['objective']) for row in EVENT_ROWS if row['location_id'] in (1078970000,1078970001,1078970007,1078970008,1078970009,1078970010,1078970011)}

def observed_event_maps(valid):
    # Callback records prove completion but do not identify the co-op player.
    return {(row['scope'],row['quest'],row['objective']):(1,row['location_id'])
            for row in EVENT_ROWS if row['location_id'] in valid}

def completion_maps(valid):
    return {(row['scope'],row['quest'],row['objective']):(1,row['location_id'])
            for row in COMPLETION_ROWS if row['location_id'] in valid}

def completion_event_maps(valid,scope='shared'):
    """Only explicit, observed objective IDs; completion remains a fallback."""
    return {(row['scope'],row['quest'],row['event_objective']):(1,row['location_id'])
            for row in COMPLETION_ROWS if row['location_id'] in valid
            and row['scope']==scope and row.get('event_objective')}

def quest_maps(valid):
    checks={key:value for key,value in QUESTS.items() if value[1] in valid}
    return checks,{key:value for key,value in SUCCESSORS.items() if key in checks}

def completed_quest_rules(checks):return COMPLETED_QUEST_RULES.intersection(checks)

def event_checks(path,world_id,checks):
    # Event IDs do not encode player ownership. This prototype only has
    # single-player evidence, so co-op behavior is not established.
    by_event={(quest,objective):location for (_,quest,objective),(_,location) in checks.items() if not objective.startswith('__completed_quest_only__:')}
    return {by_event[(event.quest,event.objective_id)] for event in quest_completion_candidates(path,world_id=world_id)
            if (event.quest,event.objective_id) in by_event}
