"""Delivery/discovery transport test world; not suitable for a real multiworld."""
from dataclasses import dataclass
from functools import lru_cache
import json
import pkgutil
from BaseClasses import Item, ItemClassification, Location, Region, LocationProgressType
from Options import Choice, DefaultOnToggle, PerGameCommonOptions, Range, Toggle
from worlds.AutoWorld import World
from worlds.generic.Rules import forbid_items_for_player
from .logic import ProgressionLogic, module_reachable, planet_groups_reached, research_delivery_reachable

GAME = "Lightyear Frontier Prototype"
CHECK_ID = 1078900000
ITEM_ID = 1078900000
SAWMILL_ID = 1078900001
CRUSHER_ID = 1078900002
DISCOVERIES = json.loads(pkgutil.get_data(__name__, 'discoveries.json').decode('utf8'))
CONSTRUCTS = json.loads(pkgutil.get_data(__name__, 'constructs.json').decode('utf8'))
DELIVERIES = json.loads(pkgutil.get_data(__name__, 'deliveries.json').decode('utf8'))
UPGRADES = json.loads(pkgutil.get_data(__name__, 'upgrades.json').decode('utf8'))
RECIPES = json.loads(pkgutil.get_data(__name__, 'recipes.json').decode('utf8'))
RESOURCES = json.loads(pkgutil.get_data(__name__, 'resources.json').decode('utf8'))
REGIONS = json.loads(pkgutil.get_data(__name__, 'regions.json').decode('utf8'))
COMPLETED_QUESTS = json.loads(pkgutil.get_data(__name__, 'completed_quest_checks.json').decode('utf8'))
RESEARCH = json.loads(pkgutil.get_data(__name__, 'research.json').decode('utf8'))
ARTIFACTS = json.loads(pkgutil.get_data(__name__, 'artifacts.json').decode('utf8'))
QUEST_EVENTS = json.loads(pkgutil.get_data(__name__, 'quest_events.json').decode('utf8'))
LOGIC = json.loads(pkgutil.get_data(__name__, 'logic.json').decode('utf8'))
TESTED_CONSTRUCTS = {'LargeResourceShredder', 'LargeRockCutter'}
OBSERVED_DELIVERIES = {'Wheat_1', 'Wheat_2', 'Wheat_3'}
# IDs found in a pre-delivery, pre-milestone save. This is evidence for an
# opening route, not evidence that every resource is initially in inventory.
EARLY_DISCOVERIES = {'BasicRepairKit','CopperOre','FuelRock','GeodeShards','HardWood',
                     'MeadowTreeLarge_GreenSeed','PlantFiber','Stone','Wheat','WheatSeeds','Wood'}
MILESTONE_COUNTS = {1:1, 2:3, 3:6, 4:10, 5:16, 6:23, 7:31, 8:40, 9:50, 10:61, 11:73, 12:86, 13:100}
MILESTONE_LOCATIONS = {n: (CHECK_ID + 3 + n if n <= 2 else 1078960000 + n) for n in MILESTONE_COUNTS}
OIL_PRESSER_ITEM = next(row['item_name'] for row in CONSTRUCTS if row['game_id']=='OilPresser')

class ItemDiscoveryChecks(Choice):
    """Non-crop discoveries: none, curated progression, all save-observed, or all item-table candidates. Candidate discovery behavior is unverified."""
    display_name = "Item Discovery Checks"
    option_off = 0
    option_progression = 1
    option_all = 2
    option_all_candidates = 3
    default = 0

class ItemDiscoveryCount(Range):
    """Maximum non-crop discovery checks to include from the chosen pool. A seed selects the checks once; 260 includes the entire available pool."""
    display_name = "Item Discovery Count"
    range_start = 0
    range_end = 260
    default = 260

class ArtifactChecks(Choice):
    """Artifact locations: off, 40 IDs checked against a save, or 112 position-based candidates."""
    display_name = "Artifact Checks"
    option_off = 0
    option_observed = 1
    option_all_candidates = 2
    default = 1

class ArtifactCheckCount(Range):
    """Maximum artifacts to include from the chosen pool. Smaller values select a random subset for the seed."""
    display_name = "Artifact Check Count"
    range_start = 0
    range_end = 112
    default = 20

class RegionRestoreChecks(Toggle):
    """Experimental saved region-health checks; exact restoration logic is incomplete."""
    display_name = "Region Restoration Checks (Experimental)"

class ResearchDeliveryChecks(Toggle):
    """Candidate research checks inferred from saved chip unlocks; reward provenance is unverified."""
    display_name = "Research Delivery Checks (Experimental)"

class CropDiscoveryChecks(Toggle):
    """Add first discoveries of 12 crop item types; acquisition source is not distinguished."""
    display_name = "Crop Discovery Checks"

class MutatedCropDiscoveryChecks(Toggle):
    """Add first discoveries of 12 mutated crops. Five IDs have not been observed in saves."""
    display_name = "Mutated Crop Discovery Checks (Experimental)"

class DeliveryChecks(DefaultOnToggle):
    """Add checks for deliveries in the selected pool."""
    display_name = "Delivery Checks"

class DeliveryPool(Choice):
    """Choose observed Wheat deliveries, the first delivery per colony group, all colony deliveries, or all candidates."""
    display_name = "Delivery Pool"
    option_observed = 0
    option_candidates = 1
    option_standard = 2
    option_first_per_group = 3
    default = 3

class MilestoneChecks(DefaultOnToggle):
    """Include the selected delivery milestone checks."""
    display_name = "Delivery Milestone Checks"

class MilestonePool(Choice):
    """Two observed milestones or all 13 delivery-based table candidates."""
    display_name = "Milestone Pool"
    option_observed = 0
    option_candidates = 1
    default = 1

class ConstructRewardScope(Choice):
    """Experimental only: two tested blueprints, or all milestone construct candidates."""
    display_name = "Building Blueprint Pool"
    option_tested = 0
    option_milestone_candidates = 1
    default = 1

class MechUpgradeShuffle(Toggle):
    """Experimental: include milestone chip and mech-module candidates; unverified in game."""
    display_name = "Mech Upgrade Shuffle"

class RecipeShuffle(Toggle):
    """Experimental milestone recipes; polling gate has an initial unlock window."""
    display_name = "Recipe Shuffle (Experimental)"

class QuestObjectiveChecks(DefaultOnToggle):
    """Experimental sample objectives; full quest recovery remains unverified."""
    display_name = "Quest Objective Checks"

class ObservedQuestEvents(DefaultOnToggle):
    """Add twelve opening/tutorial objectives, including inferred callback IDs."""
    display_name = "Tutorial Quest Checks"

class CompletedQuestChecks(DefaultOnToggle):
    """Candidate mandatory objectives, mostly checked when quests are saved complete; logic unverified."""
    display_name = "Completed Quest Objective Candidates (Experimental)"

class QuestCheckGranularity(Choice):
    """Use one objective per quest, or include every supported objective."""
    display_name = "Quest Check Granularity"
    option_all_objectives = 0
    option_one_per_quest = 1
    default = 1

class EndgameQuestChecks(DefaultOnToggle):
    """Include late story quests, including Save Earth's very large deliveries."""
    display_name = "Include Endgame Quest Checks (Experimental)"

class UnverifiedCheckProgression(Toggle):
    """Allow progression on artifacts, later discoveries, NPC and endgame quests, and checks with incomplete rules; off keeps them filler-only."""
    display_name = "Progression on Unverified Checks (Experimental)"

class ProgressionPacing(Choice):
    """Experimental: guided keeps early tools local; balanced requests one early; chaos adds no early preference."""
    display_name = "Progression Pacing"
    option_guided = 0
    option_balanced = 1
    option_chaos = 2
    default = 0

class DeliveryGoal(Choice):
    """Complete a delivery milestone or the experimental full Save Earth story goal."""
    display_name = "Delivery Goal"
    option_milestone_2 = 2
    option_milestone_4 = 4
    option_milestone_8 = 8
    option_milestone_13 = 13
    option_save_earth = 14
    default = 14

@dataclass
class LightyearOptions(PerGameCommonOptions):
    item_discovery_checks: ItemDiscoveryChecks
    item_discovery_count: ItemDiscoveryCount
    artifact_checks: ArtifactChecks
    artifact_check_count: ArtifactCheckCount
    region_restore_checks: RegionRestoreChecks
    research_delivery_checks: ResearchDeliveryChecks
    crop_discovery_checks: CropDiscoveryChecks
    mutated_crop_discovery_checks: MutatedCropDiscoveryChecks
    delivery_checks: DeliveryChecks
    delivery_pool: DeliveryPool
    milestone_checks: MilestoneChecks
    milestone_pool: MilestonePool
    construct_reward_scope: ConstructRewardScope
    mech_upgrade_shuffle: MechUpgradeShuffle
    recipe_shuffle: RecipeShuffle
    quest_objective_checks: QuestObjectiveChecks
    observed_quest_events: ObservedQuestEvents
    completed_quest_checks: CompletedQuestChecks
    quest_check_granularity: QuestCheckGranularity
    endgame_quest_checks: EndgameQuestChecks
    unverified_check_progression: UnverifiedCheckProgression
    progression_pacing: ProgressionPacing
    delivery_goal: DeliveryGoal

class LightyearItem(Item):
    game = GAME

class LightyearLocation(Location):
    game = GAME

class LightyearPrototypeWorld(World):
    """Experimental transport test; not a playable randomizer."""
    game = GAME
    options_dataclass = LightyearOptions
    options: LightyearOptions
    item_name_to_id = {row['item_name']: row['item_id'] for row in CONSTRUCTS + UPGRADES + RECIPES + RESOURCES}
    location_name_to_id = {"Wheat_1": CHECK_ID, "Discover Green Tree Sprout": CHECK_ID + 1,
                           "Wheat_2": CHECK_ID + 2, "Wheat_3": CHECK_ID + 3,
                           "Delivery Milestone 1": CHECK_ID + 4, "Delivery Milestone 2": CHECK_ID + 5,
                           "Quest: First Delivery": CHECK_ID + 6, "Quest: Build Oil Presser": CHECK_ID + 7,
                           "Quest: Build Assembler": CHECK_ID + 8, "Quest: Build Seed Extractor": CHECK_ID + 9}
    location_name_to_id.update({row['location_name']: row['location_id'] for row in DISCOVERIES})
    location_name_to_id.update({row['location_name']: row['location_id'] for row in DELIVERIES})
    location_name_to_id.update({row['location_name']: row['location_id'] for row in ARTIFACTS})
    location_name_to_id.update({row['location_name']: row['location_id'] for row in QUEST_EVENTS})
    location_name_to_id.update({row['location_name']: row['location_id'] for row in REGIONS})
    location_name_to_id.update({row['location_name']: row['location_id'] for row in COMPLETED_QUESTS})
    location_name_to_id.update({row['location_name']: row['location_id'] for row in RESEARCH})
    location_name_to_id.update({f'Delivery Milestone {n}': location for n,location in MILESTONE_LOCATIONS.items()})

    def generate_early(self):
        count = (len(self.selected_deliveries()) if self.options.delivery_checks else 0) + len(self.selected_milestones())
        count += len(self.selected_discoveries())
        count += len(self.selected_artifacts())
        count += len(REGIONS) if self.options.region_restore_checks else 0
        count += len(RESEARCH) if self.options.research_delivery_checks else 0
        count += 4 if self.options.quest_objective_checks else 0
        count += len(QUEST_EVENTS) if self.options.observed_quest_events else 0
        count += len(self.selected_completed_quests())
        item_count = len(self.selected_constructs()) + len(self.selected_upgrades()) + len(self.selected_recipes())
        if count < item_count:
            raise ValueError(f"Prototype has {count} checks but needs {item_count} for its blueprint items; enable more check categories.")
        early=self.early_items_for_pacing()
        if self.options.progression_pacing == ProgressionPacing.option_guided:
            if len(self.early_location_names())<len(early):raise ValueError('Guided pacing needs more early check locations')
            if set(early)&self.options.non_local_items.value:raise ValueError('Guided early items cannot also be marked non-local')
            self.options.local_items.value.update(early)
            for name in early:self.multiworld.local_early_items[self.player][name]=1
        elif self.options.progression_pacing == ProgressionPacing.option_balanced:
            for name in early:self.multiworld.early_items[self.player][name]=1

    def selected_constructs(self):
        return CONSTRUCTS if self.options.construct_reward_scope == ConstructRewardScope.option_milestone_candidates else [row for row in CONSTRUCTS if row['game_id'] in TESTED_CONSTRUCTS]

    def selected_upgrades(self):
        return UPGRADES if self.options.mech_upgrade_shuffle else []

    def selected_recipes(self):
        return RECIPES if self.options.recipe_shuffle else []

    def selected_deliveries(self):
        if self.options.delivery_pool == DeliveryPool.option_candidates:return DELIVERIES
        if self.options.delivery_pool == DeliveryPool.option_standard:
            return [row for row in DELIVERIES if not row['game_id'].startswith(('Earth_','Endgame_'))]
        if self.options.delivery_pool == DeliveryPool.option_first_per_group:
            return [row for row in DELIVERIES if row['tier_candidate']==0 and not row['game_id'].startswith(('Earth_','Endgame_'))]
        return [row for row in DELIVERIES if row['game_id'] in OBSERVED_DELIVERIES]

    def selected_milestones(self):
        if not self.options.milestone_checks:return []
        return list(MILESTONE_COUNTS) if self.options.milestone_pool == MilestonePool.option_candidates else [1,2]

    def selected_discoveries(self):
        selected={}
        if self.options.item_discovery_checks == ItemDiscoveryChecks.option_all_candidates:
            selected.update((row['game_id'],row) for row in DISCOVERIES if not row.get('crop_candidate') and not row.get('mutated_crop_candidate'))
        elif self.options.item_discovery_checks == ItemDiscoveryChecks.option_all:
            selected.update((row['game_id'],row) for row in DISCOVERIES if row.get('observed_saved') and not row.get('crop_candidate') and not row.get('mutated_crop_candidate'))
        elif self.options.item_discovery_checks == ItemDiscoveryChecks.option_progression:
            selected.update((row['game_id'],row) for row in DISCOVERIES if row.get('progression_candidate') and not row.get('crop_candidate') and not row.get('mutated_crop_candidate'))
        count = min(int(self.options.item_discovery_count), len(selected))
        if count < len(selected):
            if not hasattr(self, '_sampled_discovery_ids'):
                self._sampled_discovery_ids = frozenset(self.random.sample(sorted(selected), count))
            selected = {key: row for key, row in selected.items() if key in self._sampled_discovery_ids}
        if self.options.crop_discovery_checks:
            selected.update((row['game_id'],row) for row in DISCOVERIES if row.get('crop_candidate'))
        if self.options.mutated_crop_discovery_checks:
            selected.update((row['game_id'],row) for row in DISCOVERIES if row.get('mutated_crop_candidate'))
        return list(selected.values())

    def selected_artifacts(self):
        if self.options.artifact_checks == ArtifactChecks.option_all_candidates:rows=ARTIFACTS
        elif self.options.artifact_checks == ArtifactChecks.option_observed:rows=[row for row in ARTIFACTS if row['status']=='observed_in_save']
        else:rows=[]
        count=min(int(self.options.artifact_check_count),len(rows))
        if count < len(rows):
            if not hasattr(self,'_sampled_artifact_ids'):
                self._sampled_artifact_ids=frozenset(self.random.sample(sorted(row['location_id'] for row in rows),count))
            rows=[row for row in rows if row['location_id'] in self._sampled_artifact_ids]
        return rows

    def selected_completed_quests(self):
        if not self.options.completed_quest_checks:return []
        late={'SavingEarth','CallEarth','AllThrivingCall','SignalEnhancer','TheSignal'}
        rows=[row for row in COMPLETED_QUESTS
                if 'PLACEHOLDER' not in row['location_name'].upper()
                and (self.options.endgame_quest_checks or row['quest'] not in late)]
        if self.options.quest_check_granularity == QuestCheckGranularity.option_one_per_quest:
            selected={}
            for row in rows:selected.setdefault((row['scope'],row['quest']),row)
            return list(selected.values())
        return rows

    def early_items_for_pacing(self):
        if self.options.progression_pacing == ProgressionPacing.option_chaos:return []
        primary=OIL_PRESSER_ITEM if self.options.construct_reward_scope == ConstructRewardScope.option_milestone_candidates else 'Sawmill Blueprint (Test)'
        if self.options.progression_pacing == ProgressionPacing.option_balanced:return [primary]
        return list(dict.fromkeys([primary,'Sawmill Blueprint (Test)','Mineral Crusher Blueprint (Test)']))

    def early_location_names(self):
        result=set()
        if self.options.quest_objective_checks:result.update({'Quest: Build Assembler','Quest: Build Seed Extractor'})
        if self.options.observed_quest_events:result.update({'Quest: Find Farmech Ship','Quest: Empty Farmech Ship','Quest: Recycle Farmech Ship','Quest: Build Farm Center','Quest: Interact with Farm Center','Quest: Create a Mound','Quest: Plant a Seed','Quest: Water a Mound'})
        result.update(row['location_name'] for row in self.selected_discoveries() if row['game_id'] in EARLY_DISCOVERIES)
        return result

    def create_regions(self):
        menu = Region("Menu", self.player, self.multiworld)
        if self.options.delivery_checks:
            menu.locations.extend(LightyearLocation(self.player, row['location_name'], row['location_id'], menu) for row in self.selected_deliveries())
        for n in self.selected_milestones():
            menu.locations.append(LightyearLocation(self.player, f'Delivery Milestone {n}', MILESTONE_LOCATIONS[n], menu))
        if self.options.quest_objective_checks:
            for name in ("Quest: First Delivery", "Quest: Build Oil Presser", "Quest: Build Assembler", "Quest: Build Seed Extractor"):
                menu.locations.append(LightyearLocation(self.player, name, self.location_name_to_id[name], menu))
        if self.options.observed_quest_events:
            menu.locations.extend(LightyearLocation(self.player,row['location_name'],row['location_id'],menu) for row in QUEST_EVENTS)
        menu.locations.extend(LightyearLocation(self.player,row['location_name'],row['location_id'],menu) for row in self.selected_completed_quests())
        menu.locations.extend(LightyearLocation(self.player, row['location_name'], row['location_id'], menu) for row in self.selected_discoveries())
        menu.locations.extend(LightyearLocation(self.player, row['location_name'], row['location_id'], menu) for row in self.selected_artifacts())
        if self.options.region_restore_checks:menu.locations.extend(LightyearLocation(self.player,row['location_name'],row['location_id'],menu) for row in REGIONS)
        if self.options.research_delivery_checks:menu.locations.extend(LightyearLocation(self.player,row['location_name'],row['location_id'],menu) for row in RESEARCH)
        goal = LightyearLocation(self.player, 'Complete Delivery Goal', None, menu)
        goal.place_locked_item(LightyearItem('Delivery Goal Completed', ItemClassification.progression, None, self.player))
        menu.locations.append(goal)
        self.multiworld.regions.append(menu)

    def create_items(self):
        selected = self.selected_constructs() + self.selected_upgrades() + self.selected_recipes()
        self.multiworld.itempool.extend(self.create_item(row['item_name']) for row in selected)
        count = (len(self.selected_deliveries()) if self.options.delivery_checks else 0) + len(self.selected_milestones())
        count += len(self.selected_discoveries())
        count += len(self.selected_artifacts())
        count += len(REGIONS) if self.options.region_restore_checks else 0
        count += len(RESEARCH) if self.options.research_delivery_checks else 0
        count += 4 if self.options.quest_objective_checks else 0
        count += len(QUEST_EVENTS) if self.options.observed_quest_events else 0
        count += len(self.selected_completed_quests())
        self.multiworld.itempool.extend(self.create_filler() for _ in range(count-len(selected)))

    def get_filler_item_name(self):
        return self.random.choice(RESOURCES)['item_name']

    def create_item(self, name):
        # Until each candidate has a verified role, conservatively let AP
        # treat every shuffled unlock as progression rather than placing a
        # potentially necessary item as ordinary filler.
        classification = ItemClassification.filler if name in {row['item_name'] for row in RESOURCES} else ItemClassification.progression
        return LightyearItem(name, classification, self.item_name_to_id[name], self.player)

    def set_rules(self):
        if not self.options.unverified_check_progression:
            uncertain={row['location_name'] for row in self.selected_artifacts()}
            uncertain.update(row['location_name'] for row in self.selected_discoveries() if row['game_id'] not in EARLY_DISCOVERIES)
            uncertain.update(row['location_name'] for row in self.selected_completed_quests()
                if row['quest'].startswith(('Diane','Ulf')) or row['quest'] in ('AllThrivingCall','TheSignal','SignalEnhancer','CallEarth','SavingEarth') or not any(row.get(key) for key in ('construct_groups','item_groups','module_requirements',
                    'planet_stage_groups','delivery_groups','requires_all_thriving','requires_first_delivery')))
            if self.options.observed_quest_events:
                opening={'Quest: Find Farmech Ship','Quest: Empty Farmech Ship','Quest: Recycle Farmech Ship',
                         'Quest: Create a Mound','Quest: Plant a Seed','Quest: Water a Mound'}
                uncertain.update(row['location_name'] for row in QUEST_EVENTS
                    if not row.get('construct') and row['location_name'] not in opening
                    and row['location_name']!='Quest: Craft Fertilizer Spreader')
            if self.options.region_restore_checks:uncertain.update(row['location_name'] for row in REGIONS)
            if self.options.research_delivery_checks:uncertain.update(row['location_name'] for row in RESEARCH)
            for name in uncertain:self.multiworld.get_location(name,self.player).progress_type=LocationProgressType.EXCLUDED
        early=set(self.early_items_for_pacing());safe=self.early_location_names()
        if early:
            for location in self.multiworld.get_locations(self.player):
                if location.name not in safe:forbid_items_for_player(location,early,self.player)
        shuffled={row['game_id']:row['item_name'] for row in self.selected_constructs()}
        recipes={row['game_id']:row['item_name'] for row in self.selected_recipes()}
        shuffled_modules={row['game_id']:row['item_name'] for row in self.selected_upgrades() if row['kind']=='module'}
        @lru_cache(maxsize=32)
        def logic_for_inventory(owned):
            return ProgressionLogic(LOGIC, shuffled, owned, recipes, shuffled_modules)
        def logic(state):
            return logic_for_inventory(frozenset(name for name in (*shuffled.values(),*recipes.values(),*shuffled_modules.values()) if state.has(name,self.player)))
        if self.options.quest_objective_checks:
            self.multiworld.get_location('Quest: First Delivery',self.player).access_rule = lambda state: logic(state).milestone('Milestone1')
            for location,construct in (('Quest: Build Oil Presser','OilPresser'),
                                       ('Quest: Build Assembler','Assembler'),
                                       ('Quest: Build Seed Extractor','SeedMaker')):
                self.multiworld.get_location(location,self.player).access_rule = lambda state, name=construct: logic(state).construct(name)
        if self.options.delivery_checks:
            for row in self.selected_deliveries():
                self.multiworld.get_location(row['location_name'],self.player).access_rule = lambda state, name=row['game_id']: logic(state).delivery(name)
        for row in self.selected_discoveries():
            self.multiworld.get_location(row['location_name'],self.player).access_rule = lambda state, name=row['game_id']: logic(state).item(name)
        if self.options.completed_quest_checks:
            def quest_reachable(state,groups,modules,items,all_thriving,planet_groups,delivery_groups,first_delivery):
                candidate=logic(state)
                return (all(any(candidate.construct(name) for name in group) for group in groups)
                        and all(module_reachable(candidate,name,LOGIC.get('module_costs',{}),shuffled_modules,lambda item:state.has(item,self.player),LOGIC.get('module_predecessors',{}),LOGIC.get('module_milestones',{})) for name in modules)
                        and all(any(candidate.item(name) for name in group) for group in items)
                        and (not all_thriving or candidate.all_planets_thriving())
                        and (not first_delivery or candidate.milestone('Milestone1'))
                        and planet_groups_reached(candidate,planet_groups)
                        and all(any(candidate.delivery(name) for name in group) for group in delivery_groups))
            for row in self.selected_completed_quests():
                groups=row.get('construct_groups') or []
                modules=row.get('module_requirements') or []
                items=row.get('item_groups') or []
                all_thriving=row.get('requires_all_thriving',False)
                planet_groups=row.get('planet_stage_groups') or []
                delivery_groups=row.get('delivery_groups') or []
                first_delivery=row.get('requires_first_delivery',False)
                if groups or modules or items or all_thriving or planet_groups or delivery_groups or first_delivery:
                    self.multiworld.get_location(row['location_name'],self.player).access_rule = lambda state, groups=groups, modules=modules, items=items, all_thriving=all_thriving, planet_groups=planet_groups, delivery_groups=delivery_groups, first_delivery=first_delivery: quest_reachable(state,groups,modules,items,all_thriving,planet_groups,delivery_groups,first_delivery)
        if self.options.research_delivery_checks:
            def research_reachable(state,pool):
                candidate=logic(state);row=LOGIC['research_pools'][pool]
                return research_delivery_reachable(candidate,row)
            for row in RESEARCH:
                self.multiworld.get_location(row['location_name'],self.player).access_rule=lambda state,pool=row['pool']:research_reachable(state,pool)
        if self.options.observed_quest_events:
            for row in QUEST_EVENTS:
                if row.get('construct'):
                    self.multiworld.get_location(row['location_name'],self.player).access_rule = lambda state, name=row['construct']: logic(state).construct(name)
            self.multiworld.get_location('Quest: Craft Fertilizer Spreader',self.player).access_rule = lambda state: module_reachable(logic(state),'FertilizerSpreader0',LOGIC.get('module_costs',{}),shuffled_modules,lambda item:state.has(item,self.player),LOGIC.get('module_predecessors',{}),LOGIC.get('module_milestones',{}))
        goal=int(self.options.delivery_goal.value)
        def milestone_reachable(state, milestone):
            return logic(state).milestone('Milestone'+str(milestone))
        self.multiworld.get_location('Complete Delivery Goal',self.player).access_rule = (
            (lambda state: logic(state).save_earth()) if goal==DeliveryGoal.option_save_earth
            else (lambda state: milestone_reachable(state,goal)))
        for n in self.selected_milestones():
            self.multiworld.get_location(f'Delivery Milestone {n}',self.player).access_rule = lambda state, milestone=n: milestone_reachable(state,milestone)
        self.multiworld.completion_condition[self.player] = lambda state: state.has('Delivery Goal Completed',self.player)

    def fill_slot_data(self):
        return {'goal': 'save_earth' if self.options.delivery_goal.value==DeliveryGoal.option_save_earth else 'milestone_'+str(self.options.delivery_goal.value), 'construct_ids': [row['game_id'] for row in self.selected_constructs()], 'recipe_ids':[row['game_id'] for row in self.selected_recipes()],
                'upgrade_ids': [{'kind':row['kind'],'game_id':row['game_id']} for row in self.selected_upgrades()],
                'resource_ids': [row['item_id'] for row in RESOURCES]}
