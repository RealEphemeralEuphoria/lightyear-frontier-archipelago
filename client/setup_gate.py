#!/usr/bin/env python3
"""Prepare an experimental gate from an AP prototype slot before game launch.

Reads but does not modify the chosen save. Does not install or enable mods.
Requires a disposable prototype seed; real multiworld logic is incomplete.
"""
import argparse,asyncio,json,os,pathlib,sys,uuid
import websockets

ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from prepare_construct_gate import make_config, scope_config
from prepare_upgrade_gate import make_upgrade_config
from prepare_recipe_gate import make_recipe_config
from saved_state import read_state
from prototype_bridge import GAME

async def fetch_slot_data(server,slot,*,include_locations=False):
    async with websockets.connect(server,open_timeout=10) as ws:
        async for raw in ws:
            for packet in json.loads(raw):
                command=packet.get('cmd')
                if command=='RoomInfo':
                    await ws.send(json.dumps([{'cmd':'Connect','game':GAME,'name':slot,
                        'password':os.environ.get('AP_PASSWORD'), 'uuid':str(uuid.uuid5(uuid.NAMESPACE_URL,GAME+':setup:'+slot)),
                        'version':{'major':0,'minor':6,'build':8,'class':'Version'},'items_handling':0,'tags':[],'slot_data':True}]))
                elif command=='ConnectionRefused':raise RuntimeError('Connection refused: '+str(packet.get('errors')))
                elif command=='Connected':
                    data=packet.get('slot_data') or {}
                    ids=data.get('construct_ids')
                    if not isinstance(ids,list) or not ids or not all(isinstance(x,str) for x in ids):raise ValueError('Missing construct IDs from slot')
                    if include_locations:
                        return data,set(packet.get('missing_locations',[]))|set(packet.get('checked_locations',[]))
                    return data
    raise RuntimeError('Server disconnected before providing slot data')

async def fetch_slot(server,slot):
    return (await fetch_slot_data(server,slot))['construct_ids']

def write_optional_config(path, config):
    """Keep the next launch from loading an old gate for a disabled option."""
    if config is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_name(path.name+'.new')
    temp.write_text(config,encoding='utf8')
    os.replace(temp,path)

def validate_bootstrap_chip(name, research_rows):
    if any(row['game_id'].casefold()==name.casefold() for row in research_rows):
        raise ValueError('A research reward cannot be used as the experimental chip replacement')

def fresh_world_construct_sink(saved, selected):
    saved={name.casefold() for name in saved}
    selected={name.casefold() for name in selected}
    return next((name for name in ('StorageBox','HomeBase')
                 if name.casefold() in saved and name.casefold() not in selected),None)

def fresh_world_chip_sink(upgrades, known_chips, saved_chips, research_rows):
    """Select the tested replacement only when no saved chip can be reused."""
    selected={row['game_id'].casefold() for row in upgrades if row.get('kind')=='chip'}
    if not selected:return None
    known={name.casefold():name for name in known_chips}
    if any(name.casefold() in known and name.casefold() not in selected for name in saved_chips):return None
    candidate=known.get('sproutvolley0')
    if candidate is None or candidate.casefold() in selected:
        raise ValueError('The tested fresh-world chip replacement is unavailable')
    validate_bootstrap_chip(candidate,research_rows)
    return candidate

async def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--server',required=True);parser.add_argument('--slot',required=True)
    parser.add_argument('--save',required=True,type=pathlib.Path);parser.add_argument('--sink',help='Already unlocked, unshuffled replacement blueprint (selected automatically by default)')
    parser.add_argument('--output',type=pathlib.Path,default=ROOT/'data/runtime/construct-bridge/gate.tsv')
    parser.add_argument('--upgrade-output',type=pathlib.Path,default=ROOT/'data/runtime/upgrade-bridge/gate.tsv')
    parser.add_argument('--recipe-output',type=pathlib.Path,default=ROOT/'data/runtime/recipe-bridge/gate.tsv')
    parser.add_argument('--resource-output',type=pathlib.Path,default=ROOT/'data/runtime/resource-bridge/gate.tsv')
    parser.add_argument('--recipe-sink',default='CopperWire')
    parser.add_argument('--chip-sink');parser.add_argument('--module-sink')
    parser.add_argument('--experimental-locked-chip-sink',action='store_true',
                        help='Allow the explicitly selected unshuffled chip as a new gate replacement; untested in game and grants it on the first redirected unlock')
    args=parser.parse_args();output=args.output.resolve()
    if not output.is_relative_to(ROOT):parser.error('Output must be inside the project')
    upgrade_output=args.upgrade_output.resolve()
    if not upgrade_output.is_relative_to(ROOT):parser.error('Upgrade output must be inside the project')
    recipe_output=args.recipe_output.resolve()
    if not recipe_output.is_relative_to(ROOT):parser.error('Recipe output must be inside the project')
    resource_output=args.resource_output.resolve()
    if not resource_output.is_relative_to(ROOT):parser.error('Resource output must be inside the project')
    if len({output,upgrade_output,recipe_output,resource_output})!=4:parser.error('Gate output paths must be distinct')
    if args.experimental_locked_chip_sink and not args.chip_sink:parser.error('The experimental locked chip replacement needs --chip-sink')
    if args.experimental_locked_chip_sink:
        validate_bootstrap_chip(args.chip_sink,json.loads((ROOT/'worlds/lightyear_frontier/research.json').read_text()))
    data=await fetch_slot_data(args.server,args.slot);ids=data['construct_ids']
    known=json.loads((ROOT/'data/ap-candidates/DT_Constructs.json').read_text())
    saved=read_state(args.save)
    resource_ids=data.get('resource_ids',[])
    catalog=json.loads((ROOT/'worlds/lightyear_frontier/resources.json').read_text())
    if not isinstance(resource_ids,list) or any(type(value) is not int for value in resource_ids) or len(resource_ids)!=len(set(resource_ids)) or not set(resource_ids)<={row['item_id'] for row in catalog}:
        raise ValueError('Unknown or invalid resource item IDs from the server')
    sink=args.sink or fresh_world_construct_sink(saved.constructs,ids)
    if not sink:raise ValueError('No suitable starting blueprint found; use --sink with an unlocked, unshuffled blueprint')
    config=scope_config(saved.world_id,make_config(sink=sink,unlocks=ids,known=known,saved_unlocks=saved.constructs))
    recipe_ids=data.get('recipe_ids',[])
    recipe_config=None
    if recipe_ids:
        catalog=json.loads((ROOT/'worlds/lightyear_frontier/recipes.json').read_text())
        recipe_known={row['game_id'] for row in catalog}|{args.recipe_sink}
        recipe_config=make_recipe_config(world=saved.world_id,recipes=recipe_ids,known=recipe_known,saved=saved.recipes,sink=args.recipe_sink,existing_markers=recipe_output.parent.glob('allow-*.txt'))
    upgrades=data.get('upgrade_ids',[])
    upgrade_config=None
    bootstrap_chip=None
    if upgrades:
        known_chips=set(json.loads((ROOT/'data/ap-candidates/DT_CoreUpgrades.json').read_text()))
        research_rows=json.loads((ROOT/'worlds/lightyear_frontier/research.json').read_text())
        if not args.chip_sink:
            bootstrap_chip=fresh_world_chip_sink(upgrades,known_chips,saved.chips,research_rows)
        upgrade_config=make_upgrade_config(upgrades=upgrades,
            known={'chip':known_chips,
                   'module':set(json.loads((ROOT/'data/ap-candidates/DT_Modules.json').read_text()))},
            saved={'chip':saved.chips,'module':saved.modules},sinks={'chip':args.chip_sink or bootstrap_chip,'module':args.module_sink},
            experimental_locked_chip_sink=args.experimental_locked_chip_sink or bootstrap_chip is not None)
    write_optional_config(output,config)
    write_optional_config(upgrade_output,scope_config(saved.world_id,upgrade_config) if upgrade_config else None)
    write_optional_config(recipe_output,recipe_config)
    write_optional_config(resource_output,scope_config(saved.world_id,'') if resource_ids else None)
    if bootstrap_chip:
        print('Fresh-world upgrade gate will use',bootstrap_chip,'as an unshuffled replacement chip; its blueprint unlocks on the first intercepted vanilla chip unlock.')
    print('Prepared',len(ids),'building gates:',output)

if __name__=='__main__':asyncio.run(main())
