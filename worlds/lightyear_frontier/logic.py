"""Partial candidate access rules based on extracted machine and delivery data.

Natural sources, region/tool gates, most quest flags and vanilla unlock timing
are deliberately optimistic and still need full game validation.
"""
from functools import lru_cache

def research_delivery_reachable(candidate, row):
    """Require all possible rolled costs until reroll behavior is verified."""
    milestone=row['milestone']
    return (candidate.construct('DeliveryStation')
            and (milestone=='None' or candidate.milestone(milestone))
            and (row['count']<=0 or (len(row['items'])>=row['count'] and all(candidate.item(name) for name in row['items']))))

def module_reachable(candidate, name, module_costs, shuffled_modules, owns_item,
                     predecessors=None, milestones=None):
    """Require each preceding module, its unlock and its crafting inputs."""
    predecessors=predecessors or {};milestones=milestones or {}
    seen=set()
    while name:
        if name in seen or name not in module_costs:return False
        seen.add(name)
        item=shuffled_modules.get(name)
        if item:
            if not owns_item(item):return False
        elif milestones.get(name) and not any(candidate.milestone(m) for m in milestones[name]):return False
        if not all(candidate.item(cost) for cost in module_costs[name]):return False
        name=predecessors.get(name)
    return candidate.construct('MechDock') and candidate.construct('OilPresser')

def planet_groups_reached(candidate,groups):
    return all(any(candidate.planet_stage_reached(entry['planet'],entry['stage']) for entry in group) for group in groups)

class CandidateLogic:
    def __init__(self, data, shuffled_blueprints, owns_blueprint):
        self.data = data
        self.shuffled = {key.casefold(): (key, value) for key, value in shuffled_blueprints.items()}
        self.owns_blueprint = owns_blueprint
        self.constructs = {key.casefold(): value for key, value in data['constructs'].items()}
        self.construct_prerequisites = {key.casefold(): value for key, value in data.get('construct_prerequisites', {}).items()}
        self.recipes = {key.casefold(): value for key, value in data['recipes'].items()}
        self.natural = {key.casefold() for key in data['natural_items']}
        self.mutated_crops = {key.casefold(): value for key, value in data.get('mutated_crop_seeds', {}).items()}
        self.rotation = {key.casefold(): value for key,value in data.get('mutated_crop_rotation',{}).items()}
        self.ranch = {key.casefold(): value for key, value in data.get('ranch_sources', {}).items()}
        self.wild_feed = {key.casefold(): value for key,value in data.get('wild_feed_sources',{}).items()}
        # The same ingredients and stations are queried repeatedly as AP
        # explores locations. Include the recursion context in each cache key
        # so a cyclic path never poisons an independent alternative.
        self.item = lru_cache(maxsize=8192)(self.item)
        self.construct = lru_cache(maxsize=8192)(self.construct)
        self.delivery = lru_cache(maxsize=8192)(self.delivery)

    def item(self, item, visiting=frozenset()):
        key = item.casefold()
        if key in self.natural:
            return True
        node = ('item', key)
        if node in visiting:
            return False
        if key in self.mutated_crops:
            seen=visiting|{node};rotation=self.rotation.get(key)
            return (self.item(self.mutated_crops[key],seen)
                    or bool(rotation and self.item(rotation['seed'],seen)
                            and any(self.item(seed,seen) for seed in rotation['soil_seeds'])))
        alternatives = self.recipes.get(key)
        ranch_eggs = self.ranch.get(key, [])
        wild_foods = self.wild_feed.get(key, [])
        def ranch_available():
            seen=visiting|{node}
            return ((bool(ranch_eggs) and self.construct('EggIncubator',seen) and any(self.item(egg,seen) for egg in ranch_eggs))
                    or any(self.item(food,seen) for food in wild_foods))
        # No extracted recipe: treat as an unknown source rather than locking
        # a location forever. This is an explicit optimistic assumption.
        if not alternatives:
            return ranch_available() if ranch_eggs or wild_foods else True
        seen = visiting | {node}
        for row in alternatives:
            requirements = row.get('unlock_requirements') or {}
            ingredients = [x['item'] for x in row.get('ingredients', [])]
            ingredients += requirements.get('discoveries') or []
            if not all(self.item(name, seen) for name in ingredients):
                continue
            stations = row.get('station_candidates') or ([row['station_candidate']] if row.get('station_candidate') else [])
            unlock_station = requirements.get('construct')
            if unlock_station and unlock_station != 'None' and not self.construct(unlock_station, seen):
                continue
            if not stations or any(self.construct(station, seen) for station in stations):
                return True
        return ranch_available()

    def construct(self, name, visiting=frozenset()):
        key = name.casefold()
        node = ('construct', key)
        if node in visiting:
            return False
        shuffled = self.shuffled.get(key)
        if shuffled and not self.owns_blueprint(shuffled[1]):
            return False
        ingredients = self.constructs.get(key)
        # NPC stations and unindexed construct data remain optimistic.
        if ingredients is None:
            return True
        seen = visiting | {node}
        return (all(self.item(item, seen) for item in ingredients)
                and all(self.construct(item, seen) for item in self.construct_prerequisites.get(key, [])))

    def delivery(self, name, visiting=frozenset()):
        node = ('delivery', name)
        if node in visiting:
            return False
        row = self.data['deliveries'].get(name)
        if row is None:
            return True
        previous = row.get('previous')
        return (self.construct('DeliveryStation')
                and all(self.item(item) for item in row['ingredients'])
                and (not previous or self.delivery(previous, visiting | {node})))

class ProgressionLogic:
    """Least-fixed-point candidate logic including vanilla milestone rewards.

    This prevents vanilla milestone rewards from being assumed available from
    the start, and prevents circular recipes or deliveries from proving their
    own prerequisites. Natural/unknown resource and region assumptions remain
    optimistic and are not proof that a seed is playable.
    """
    def __init__(self, data, shuffled_blueprints, owned_items, shuffled_recipes=None, shuffled_modules=None):
        fold = str.casefold
        restoration_crops={fold(name) for name in data.get('restoration_crop_candidates',[])} | {fold(name) for name in data.get('restoration_resource_candidates',[])}
        restoration_drops={fold(name) for name in data.get('restoration_drops',[])}
        ancient_scrap=fold(data.get('ancient_scrap_item',''))
        natural = {fold(name) for name in data['natural_items']} - restoration_crops
        constructs = {fold(name): [fold(item) for item in inputs] for name,inputs in data['constructs'].items()}
        construct_prerequisites = {fold(name):[fold(item) for item in values] for name,values in data.get('construct_prerequisites',{}).items()}
        recipes = {fold(name): rows for name,rows in data['recipes'].items()}
        mutated = {fold(name):fold(seed) for name,seed in data.get('mutated_crop_seeds',{}).items()}
        rotation = {fold(name):(fold(row['seed']),[fold(seed) for seed in row['soil_seeds']])
                    for name,row in data.get('mutated_crop_rotation',{}).items()}
        ranch = {fold(name):[fold(egg) for egg in eggs] for name,eggs in data.get('ranch_sources',{}).items()}
        wild_feed = {fold(name):[fold(food) for food in foods] for name,foods in data.get('wild_feed_sources',{}).items()}
        deliveries = {fold(name): row for name,row in data['deliveries'].items()}
        milestone_rows = {fold(name): row for name,row in data.get('milestones',{}).items()}
        story=data.get('story') or {}
        story_milestone=fold(story.get('milestone',''))
        story_construct=fold(story.get('construct',''))
        story_module=fold(story.get('module',''))
        story_recipe=fold(story.get('recipe',''))
        thriving_targets={fold(name):count for name,count in data.get('planet_thriving_counts',{}).items()}
        shuffled = {fold(name):item for name,item in shuffled_blueprints.items()}
        shuffled_recipes = {fold(name):item for name,item in (shuffled_recipes or {}).items()}
        shuffled_modules = {fold(name):item for name,item in (shuffled_modules or {}).items()}
        module_costs = {fold(name):[fold(item) for item in costs] for name,costs in data.get('module_costs',{}).items()}
        construct_sources = {}
        recipe_sources = {}
        module_sources = {}
        for milestone,row in milestone_rows.items():
            for name in row['constructs']:
                construct_sources.setdefault(fold(name),set()).add(milestone)
            for name in row['recipes']:
                recipe_sources.setdefault(fold(name),set()).add(milestone)
            for name in row.get('modules',[]):
                module_sources.setdefault(fold(name),set()).add(milestone)
        referenced = set()
        for ingredients in constructs.values():referenced.update(ingredients)
        for row in deliveries.values():referenced.update(fold(name) for name in row['ingredients'])
        for row in data.get('research_pools',{}).values():referenced.update(fold(name) for name in row['items'])
        for costs in data.get('module_costs',{}).values():referenced.update(fold(name) for name in costs)
        referenced.update(fold(name) for name in data.get('quest_items',[]))
        for eggs in ranch.values():referenced.update(eggs)
        for foods in wild_feed.values():referenced.update(foods)
        for seed,soil_seeds in rotation.values():referenced.add(seed);referenced.update(soil_seeds)
        for rows in recipes.values():
            for row in rows:
                referenced.update(fold(item['item']) for item in row.get('ingredients',[]))
                referenced.update(fold(name) for name in (row.get('unlock_requirements') or {}).get('discoveries',[]) if name and name!='None')
        # Unknown item sources are an explicit optimistic assumption.
        items = (natural | (referenced - set(recipes) - set(mutated) - set(ranch) - set(wild_feed) - restoration_crops)) - restoration_drops
        items.discard(ancient_scrap)
        blueprints = {name for name in constructs if name not in shuffled and name not in construct_sources}
        blueprints.update(name for name,item in shuffled.items() if item in owned_items)
        built=set();completed=set();milestones=set()
        countable={name for name in deliveries if not name.startswith(('earth_','endgame_'))}
        while True:
            changed=False
            planet_counts={planet:sum(name in completed and fold(row.get('planet') or '')==planet
                                      for name,row in deliveries.items() if name in countable)
                           for planet in thriving_targets}
            # Main flow triggers the story after every colony is thriving. The
            # destination/hologram and call interactions are assumed reachable.
            story_ready=bool(story and thriving_targets and 'deliverystation' in built
                             and all(planet_counts[p]>=count for p,count in thriving_targets.items()))
            for name,sources in construct_sources.items():
                if name not in shuffled and name not in blueprints and sources & milestones:
                    blueprints.add(name);changed=True
            for name,ingredients in constructs.items():
                if name not in built and name in blueprints and (name!=story_construct or story_ready) and all(item in items for item in ingredients) and all(prerequisite in built for prerequisite in construct_prerequisites.get(name,[])):
                    built.add(name);changed=True
            # A conservative route to wild crops: craft both base restoration
            # tools in the Mech Depot. This avoids assuming a polluted region
            # has spawned its crops before the first delivery. Exact per-region
            # hazards and alternate sources remain unmodeled.
            def restoration_tool(name):
                if name not in module_costs:return False
                if name==story_module and not story_ready:return False
                if name in shuffled_modules:
                    if shuffled_modules[name] not in owned_items:return False
                elif name in module_sources and not (module_sources[name] & milestones):return False
                return all(item in items for item in module_costs[name])
            mech_fueled='oilpresser' not in constructs or 'oilpresser' in built
            if mech_fueled and 'mechdock' in built and all(restoration_tool(name) for name in ('vacuum0','hose0')):
                for crop in (restoration_crops|restoration_drops)-items:
                    items.add(crop);changed=True
            # Candidate route: the final Spike Saw breaks Ancient Scraps,
            # which the Mineral Crusher processes into corrupted Tall Tech.
            # The late quest that grants the Saw is not yet modeled.
            if ancient_scrap and ancient_scrap not in items and mech_fueled and 'mechdock' in built and 'largerockcutter' in built and all(restoration_tool('jackhammer'+str(tier)) for tier in range(8)):
                items.add(ancient_scrap);changed=True
            for output,rows in recipes.items():
                if output in items:continue
                for row in rows:
                    unlock = row.get('unlock_requirements') or {}
                    needed = [fold(item['item']) for item in row.get('ingredients',[])]
                    needed += [fold(name) for name in unlock.get('discoveries',[]) if name and name!='None']
                    if not all(item in items for item in needed):continue
                    recipe=fold(row['recipe_id'])
                    if recipe==story_recipe and not story_ready:continue
                    if recipe in shuffled_recipes:
                        if shuffled_recipes[recipe] not in owned_items:continue
                    elif recipe in recipe_sources and not (recipe_sources[recipe] & milestones):continue
                    flag=(unlock.get('flag') or {}).get('TagName') or ''
                    prefix='flag.world.milestones.complete'
                    if flag.casefold().startswith(prefix):
                        target='milestone'+flag[len(prefix):].casefold()
                        # A flag can refer to a milestone that is not earned
                        # through deliveries (notably Contact Earth's 14).
                        # Missing from this model does not mean already met.
                        if target not in milestones:continue
                    requirement=unlock.get('construct')
                    if requirement and requirement!='None' and fold(requirement) in constructs and fold(requirement) not in built:continue
                    stations=row.get('station_candidates') or ([row['station_candidate']] if row.get('station_candidate') else [])
                    # Unknown station definitions are optimistic, matching the
                    # previous candidate model; known stations must be built.
                    if stations and not any(fold(station) not in constructs or fold(station) in built for station in stations):continue
                    items.add(output);changed=True;break
            for output,seed in mutated.items():
                alternate=rotation.get(output)
                if output not in items and (seed in items or (alternate and alternate[0] in items and any(s in items for s in alternate[1]))):
                    items.add(output);changed=True
            # Candidate ranch path. Egg accessibility and alternative sources
            # are not established by the animal table and remain assumptions.
            if 'eggincubator' in built:
                for output,eggs in ranch.items():
                    if output not in items and any(egg in items for egg in eggs):
                        items.add(output);changed=True
            for output,foods in wild_feed.items():
                if output not in items and any(food in items for food in foods):
                    items.add(output);changed=True
            # A working Oil Presser supplies mech fuel. Treat deliveries as
            # requiring it so progression cannot depend on fuel running out.
            if 'deliverystation' in built and ('oilpresser' not in constructs or 'oilpresser' in built):
                for name,row in deliveries.items():
                    if name in completed:continue
                    if story_milestone and name.startswith(('earth_','endgame_')) and story_milestone not in milestones:continue
                    previous=row.get('previous')
                    if previous and fold(previous) not in completed:continue
                    if all(fold(item) in items for item in row['ingredients']):
                        completed.add(name);changed=True
            for name,row in milestone_rows.items():
                if name in milestones:continue
                # The milestone table specifies a total delivery count, not
                # a particular crop. Group availability is still optimistic.
                reached=(story_ready and story_construct in built) if name==story_milestone else (row['count'] is not None and len(countable & completed)>=row['count'])
                if reached:milestones.add(name);changed=True
            if not changed:break
        self.items=items;self.built=built;self.deliveries=completed;self.milestones=milestones
        self._story_milestone=story_milestone
        self._story_delivery_groups=[[fold(name) for name in group] for group in story.get('delivery_groups',[])]
        self._known_constructs=frozenset(constructs)
        self._planet_counts={}
        for name,row in deliveries.items():
            planet=row.get('planet')
            if name in completed and isinstance(planet,str):
                key=planet.casefold();self._planet_counts[key]=self._planet_counts.get(key,0)+1
        self._thriving_targets={name.casefold():count for name,count in data.get('planet_thriving_counts',{}).items()}
        self._planet_stage_targets={name.casefold():{stage.casefold():count for stage,count in stages.items()} for name,stages in data.get('planet_stage_counts',{}).items()}

    def item(self,name):return name.casefold() in self.items
    def construct(self,name):
        key=name.casefold()
        # Preserve the existing optimistic handling of unindexed NPC stations.
        return key in self.built or key not in self._known_constructs
    def delivery(self,name):return name.casefold() in self.deliveries
    def milestone(self,name):return name.casefold() in self.milestones
    def save_earth(self):
        return bool(self._story_milestone and self._story_milestone in self.milestones and self._story_delivery_groups
                    and all(any(name in self.deliveries for name in group) for group in self._story_delivery_groups))
    def all_planets_thriving(self):
        return bool(self._thriving_targets) and all(self._planet_counts.get(name,0)>=count for name,count in self._thriving_targets.items())
    def planet_stage_reached(self,planet,stage):
        threshold=self._planet_stage_targets.get(planet.casefold(),{}).get(stage.casefold())
        return threshold is not None and self._planet_counts.get(planet.casefold(),0)>=threshold
