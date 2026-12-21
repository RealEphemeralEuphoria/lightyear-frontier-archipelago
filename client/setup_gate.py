#!/usr/bin/env python3
"""Prepare an experimental gate from an AP prototype slot before game launch.

Reads but does not modify the chosen save. Does not install or enable mods.
Requires a disposable prototype seed; real multiworld logic is incomplete.
"""
import argparse,asyncio,hashlib,json,os,pathlib,sys,uuid
import websockets

ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'client'))
sys.path.insert(0,str(ROOT/'scripts'))
from prepare_construct_gate import make_config, scope_config
from prepare_upgrade_gate import make_upgrade_config
from prepare_recipe_gate import make_recipe_config
from archipelago_chat import normalize_server_address, redact_server_address
from saved_state import read_state
from prototype_bridge import GAME
from upgrade_rules import BOOTSTRAP_CHIP_CASEFOLD, is_bootstrap_chip_sink

def _connected_slot_name(packet,fallback):
    own=packet.get('slot')
    for player in packet.get('players') or []:
        if isinstance(player,dict) and player.get('slot')==own:
            name=player.get('alias') or player.get('name')
            if isinstance(name,str) and name.strip():return name.strip()
        elif isinstance(player,(list,tuple)) and len(player)>2 and player[1]==own:
            if isinstance(player[2],str) and player[2].strip():return player[2].strip()
    info=(packet.get('slot_info') or {}).get(str(own))
    if isinstance(info,dict) and isinstance(info.get('name'),str) and info['name'].strip():return info['name'].strip()
    return fallback

async def _fetch_slot_session(server,slot,*,include_locations=False,password=None):
    async with websockets.connect(server,open_timeout=10) as ws:
        async for raw in ws:
            for packet in json.loads(raw):
                command=packet.get('cmd')
                if command=='RoomInfo':
                    await ws.send(json.dumps([{'cmd':'Connect','game':GAME,'name':slot,
                        'password':password if password is not None else os.environ.get('AP_PASSWORD'), 'uuid':str(uuid.uuid5(uuid.NAMESPACE_URL,GAME+':setup:'+slot)),
                        'version':{'major':0,'minor':6,'build':8,'class':'Version'},'items_handling':0,'tags':[],'slot_data':True}]))
                elif command=='ConnectionRefused':raise RuntimeError('Connection refused: '+str(packet.get('errors')))
                elif command=='Connected':
                    data=packet.get('slot_data') or {}
                    ids=data.get('construct_ids')
                    if not isinstance(ids,list) or not ids or not all(isinstance(x,str) for x in ids):raise ValueError('Missing construct IDs from slot')
                    locations=set(packet.get('missing_locations',[]))|set(packet.get('checked_locations',[])) if include_locations else None
                    return data,locations,_connected_slot_name(packet,slot)
    raise RuntimeError('Server disconnected before providing slot data')

async def fetch_slot_data(server,slot,*,include_locations=False,password=None):
    data,locations,_=await _fetch_slot_session(server,slot,include_locations=include_locations,password=password)
    return (data,locations) if include_locations else data

async def fetch_slot(server,slot):
    return (await fetch_slot_data(server,slot))['construct_ids']

def gate_meta_path(path):
    return pathlib.Path(path).with_name(pathlib.Path(path).name+'.meta.json')

def write_optional_config(path, config):
    """Keep the next launch from loading an old gate for a disabled option."""
    meta=gate_meta_path(path)
    if config is None:
        path.unlink(missing_ok=True)
        meta.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_name(path.name+'.new')
    temp.write_text(config,encoding='utf8')
    os.replace(temp,path)

def write_gate_meta(path, *, world, slot, server, slot_data):
    meta={
        'version':1,'world':world,'slot':slot,'server':redact_server_address(normalize_server_address(server)),
        'file_sha256':hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest(),
        'construct_ids':slot_data.get('construct_ids',[]),
        'recipe_ids':slot_data.get('recipe_ids',[]),
        'upgrade_ids':slot_data.get('upgrade_ids',[]),
        'resource_ids':slot_data.get('resource_ids',[]),
    }
    meta_path=gate_meta_path(path)
    temp=meta_path.with_name(meta_path.name+'.new')
    temp.write_text(json.dumps(meta,indent=2,sort_keys=True)+'\n',encoding='utf8')
    os.replace(temp,meta_path)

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
    candidate=known.get(BOOTSTRAP_CHIP_CASEFOLD)
    if candidate is None or candidate.casefold() in selected:
        raise ValueError('The tested fresh-world chip replacement is unavailable')
    validate_bootstrap_chip(candidate,research_rows)
    return candidate

def _legacy_unlock_gate_matches(path, world, ids, saved_unlocks):
    path=pathlib.Path(path)
    if not path.is_file():return False
    try:lines=path.read_text(encoding='utf8').splitlines()
    except (OSError,UnicodeDecodeError):return False
    gate_world=None;sink=None;gated=set();valid=True
    for line in lines:
        kind,name=line.split('\t',1) if '\t' in line else ('', '')
        if kind=='world' and gate_world is None and name:gate_world=name
        elif kind=='sink' and sink is None and name: sink=name
        elif kind=='unlock' and name: gated.add(name.casefold())
        else: valid=False;break
    if not valid or gate_world!=world or not sink or sink.casefold() in gated:return False
    if gated!={name.casefold() for name in ids}:return False
    return sink.casefold() in {name.casefold() for name in saved_unlocks}

def _legacy_upgrade_gate_matches(path, world, upgrades, saved_chips, saved_modules):
    path=pathlib.Path(path)
    if not path.is_file():return False
    try:lines=path.read_text(encoding='utf8').splitlines()
    except (OSError,UnicodeDecodeError):return False
    gate_world=None;sinks={};gated={'chip':set(),'module':set()};valid=True
    for line in lines:
        kind,name=line.split('\t',1) if '\t' in line else ('', '')
        if kind=='world' and gate_world is None and name:gate_world=name
        elif kind in ('chip_sink','module_sink') and name:
            key=kind.split('_',1)[0]
            if key in sinks:valid=False;break
            sinks[key]=name
        elif kind in ('chip','module') and name:gated[kind].add(name.casefold())
        else:valid=False;break
    if not valid or gate_world!=world:return False
    expected={'chip':{row['game_id'].casefold() for row in upgrades if row.get('kind')=='chip'},
              'module':{row['game_id'].casefold() for row in upgrades if row.get('kind')=='module'}}
    saved_sets={'chip':{name.casefold() for name in saved_chips},'module':{name.casefold() for name in saved_modules}}
    for kind in ('chip','module'):
        if gated[kind]!=expected[kind]:return False
        if expected[kind]:
            sink=sinks.get(kind)
            if not sink or sink.casefold() in gated[kind]:return False
            if sink.casefold() not in saved_sets[kind] and not is_bootstrap_chip_sink(kind,sink):return False
        elif kind in sinks:return False
    return True

def _resource_gate_matches(path, world):
    path=pathlib.Path(path)
    if not path.is_file():return False
    try:lines=[line for line in path.read_text(encoding='utf8').splitlines() if line]
    except (OSError,UnicodeDecodeError):return False
    return lines==['world\t'+world]

async def prepare_gates(server,slot,save,*,sink=None,output=None,upgrade_output=None,recipe_output=None,resource_output=None,recipe_sink='CopperWire',chip_sink=None,module_sink=None,experimental_locked_chip_sink=False,password=None):
    """Fetch slot data and write the configured gate files for one save."""
    output=(output or ROOT/'data/runtime/construct-bridge/gate.tsv').resolve()
    upgrade_output=(upgrade_output or ROOT/'data/runtime/upgrade-bridge/gate.tsv').resolve()
    recipe_output=(recipe_output or ROOT/'data/runtime/recipe-bridge/gate.tsv').resolve()
    resource_output=(resource_output or ROOT/'data/runtime/resource-bridge/gate.tsv').resolve()
    for path in (output,upgrade_output,recipe_output,resource_output):
        if not path.is_relative_to(ROOT):raise ValueError('Gate output must be inside the project')
    if len({output,upgrade_output,recipe_output,resource_output})!=4:raise ValueError('Gate output paths must be distinct')
    if experimental_locked_chip_sink and not chip_sink:raise ValueError('The experimental locked chip replacement needs --chip-sink')
    if experimental_locked_chip_sink:
        validate_bootstrap_chip(chip_sink,json.loads((ROOT/'worlds/lightyear_frontier/research.json').read_text()))
    save=pathlib.Path(save)
    data,_,authenticated_slot=await _fetch_slot_session(server,slot,password=password);ids=data['construct_ids']
    known=json.loads((ROOT/'data/ap-candidates/DT_Constructs.json').read_text())
    saved=read_state(save)
    resource_ids=data.get('resource_ids',[])
    catalog=json.loads((ROOT/'worlds/lightyear_frontier/resources.json').read_text())
    if not isinstance(resource_ids,list) or any(type(value) is not int for value in resource_ids) or len(resource_ids)!=len(set(resource_ids)) or not set(resource_ids)<={row['item_id'] for row in catalog}:
        raise ValueError('Unknown or invalid resource item IDs from the server')
    saved_constructs={name.casefold() for name in saved.constructs}
    if _legacy_unlock_gate_matches(output,saved.world_id,ids,saved.constructs):
        config=output.read_text(encoding='utf8')
    else:
        locked_ids=[name for name in ids if name.casefold() not in saved_constructs]
        if locked_ids:
            sink=sink or fresh_world_construct_sink(saved.constructs,locked_ids)
            if not sink:raise ValueError('No suitable starting blueprint found; use --sink with an unlocked, unshuffled blueprint')
            config=scope_config(saved.world_id,make_config(sink=sink,unlocks=locked_ids,known=known,saved_unlocks=saved.constructs))
        else:
            config=scope_config(saved.world_id,'')
    recipe_ids=data.get('recipe_ids',[])
    recipe_config=None
    if recipe_ids:
        if _legacy_unlock_gate_matches(recipe_output,saved.world_id,recipe_ids,saved.recipes):
            recipe_config=recipe_output.read_text(encoding='utf8')
        else:
            catalog=json.loads((ROOT/'worlds/lightyear_frontier/recipes.json').read_text())
            recipe_known={row['game_id'] for row in catalog}|{recipe_sink}
            saved_recipes={name.casefold() for name in saved.recipes}
            locked_recipes=[name for name in recipe_ids if name.casefold() not in saved_recipes]
            if locked_recipes:
                recipe_config=make_recipe_config(world=saved.world_id,recipes=locked_recipes,known=recipe_known,saved=saved.recipes,sink=recipe_sink,existing_markers=recipe_output.parent.glob('allow-*.txt'))
            else:
                recipe_config=scope_config(saved.world_id,'')
    upgrades=data.get('upgrade_ids',[])
    upgrade_config=None
    bootstrap_chip=None
    if upgrades:
        if _legacy_upgrade_gate_matches(upgrade_output,saved.world_id,upgrades,saved.chips,saved.modules):
            upgrade_config=upgrade_output.read_text(encoding='utf8')
        else:
            saved_upgrades={'chip':{name.casefold() for name in saved.chips},
                            'module':{name.casefold() for name in saved.modules}}
            remaining=[row for row in upgrades if row.get('game_id','').casefold() not in saved_upgrades.get(row.get('kind'),set())]
            if remaining:
                known_chips=set(json.loads((ROOT/'data/ap-candidates/DT_CoreUpgrades.json').read_text()))
                research_rows=json.loads((ROOT/'worlds/lightyear_frontier/research.json').read_text())
                if not chip_sink:
                    bootstrap_chip=fresh_world_chip_sink(remaining,known_chips,saved.chips,research_rows)
                upgrade_config=scope_config(saved.world_id,make_upgrade_config(upgrades=remaining,
                    known={'chip':known_chips,
                           'module':set(json.loads((ROOT/'data/ap-candidates/DT_Modules.json').read_text()))},
                    saved={'chip':saved.chips,'module':saved.modules},sinks={'chip':chip_sink or bootstrap_chip,'module':module_sink},
                    experimental_locked_chip_sink=experimental_locked_chip_sink or bootstrap_chip is not None))
            else:
                upgrade_config=scope_config(saved.world_id,'')
    resource_config=None
    if resource_ids:
        resource_config=resource_output.read_text(encoding='utf8') if _resource_gate_matches(resource_output,saved.world_id) else scope_config(saved.world_id,'')
    write_optional_config(output,config)
    write_optional_config(upgrade_output,upgrade_config)
    write_optional_config(recipe_output,recipe_config)
    write_optional_config(resource_output,resource_config)
    for path,enabled in ((output,True),(upgrade_output,bool(upgrades)),(recipe_output,bool(recipe_ids)),(resource_output,bool(resource_ids))):
        if enabled:write_gate_meta(path,world=saved.world_id,slot=authenticated_slot,server=server,slot_data=data)
    return {'construct_count':len(ids),'bootstrap_chip':bootstrap_chip,'gate':output}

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
    args=parser.parse_args()
    result=await prepare_gates(args.server,args.slot,args.save,sink=args.sink,output=args.output,upgrade_output=args.upgrade_output,
        recipe_output=args.recipe_output,resource_output=args.resource_output,recipe_sink=args.recipe_sink,
        chip_sink=args.chip_sink,module_sink=args.module_sink,experimental_locked_chip_sink=args.experimental_locked_chip_sink)
    if result['bootstrap_chip']:
        print('Fresh-world upgrade gate will use',result['bootstrap_chip'],'as an unshuffled replacement chip; its blueprint unlocks on the first intercepted vanilla chip unlock.')
    print('Prepared',result['construct_count'],'building gates:',result['gate'])

if __name__=='__main__':asyncio.run(main())
