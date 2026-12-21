#!/usr/bin/env python3
"""Multi-check transport experiment. Do not use for a real multiworld.

Requires the staged construct bridge and identity probe, configured on an
approved disposable world. It reports the selected saved milestone goal.
"""
import argparse
import asyncio
import concurrent.futures
import functools
import json
import os
import pathlib
import uuid
import websockets
from websockets.exceptions import ConnectionClosed
from bridge_engine import BridgeEngine
from correlated_adapter import CorrelatedAdapter,SavedState
from correlated_bridge import request_grant,BridgeTimeout
from discovery_snapshot import DiscoverySnapshot
from multi_unlock_adapter import MultiUnlockAdapter
from saved_state import read_state,SaveSnapshotError
from save_checks import saved_checks
from session import Session
from upgrade_transport import request_upgrade
from save_transport import SaveAfterGrants, PeriodicSave, request_save
from prototype_quests import quest_maps,event_checks,completed_quest_rules,observed_event_maps,completion_maps,completion_event_maps,EVENT_COMPLETED_QUEST_RULES
from world_handshake import query_world,query_world_async,IdentityError
from grant_dispatch import WorldMismatch
from sidecar import GateConfigurationError
from research_events import event_checks as research_event_checks
from resource_receipts import ResourceRecoveryError,session_tag
from resource_transport import request_resource
from upgrade_rules import is_allowed_upgrade_sink
from archipelago_chat import ChatSession, redact_server_address

GAME='Lightyear Frontier Prototype'
BASE=1078900000
WORLD_DATA=pathlib.Path(__file__).resolve().parents[1]/'worlds/lightyear_frontier'
DISCOVERY={row['game_id']:row['location_id'] for row in json.loads((WORLD_DATA/'discoveries.json').read_text(encoding='utf8'))}
DELIVERIES={}
for row in json.loads((WORLD_DATA/'deliveries.json').read_text(encoding='utf8')):
    DELIVERIES.setdefault(row['group_candidate'],{})[row['tier_candidate']]=row['location_id']
MILESTONES={f'Milestone{n}':(BASE+3+n if n<=2 else 1078960000+n) for n in range(1,14)}
BLUEPRINTS={row['item_id']:row['game_id'] for row in json.loads((WORLD_DATA/'constructs.json').read_text(encoding='utf8'))}
UPGRADES={row['item_id']:(row['kind'],row['game_id']) for row in json.loads((WORLD_DATA/'upgrades.json').read_text(encoding='utf8'))}
RECIPES={row['item_id']:row['game_id'] for row in json.loads((WORLD_DATA/'recipes.json').read_text(encoding='utf8'))}
RESOURCES={row['item_id']:(row['game_id'],row['amount']) for row in json.loads((WORLD_DATA/'resources.json').read_text(encoding='utf8'))}
ARTIFACTS={row['value']:row['location_id'] for row in json.loads((WORLD_DATA/'artifacts.json').read_text(encoding='utf8'))}
REGIONS={row['game_id']:row['location_id'] for row in json.loads((WORLD_DATA/'regions.json').read_text(encoding='utf8'))}
RESEARCH_ROWS=json.loads((WORLD_DATA/'research.json').read_text(encoding='utf8'))
RESEARCH={row['game_id']:row['location_id'] for row in RESEARCH_ROWS}
TEST_TOKEN=BASE
POLL_INTERVAL=1

def notify(chat, text):
    if chat is not None:
        chat.print(text)
    else:
        print(text, flush=True)

def validate_gate_metadata(args, slot_data):
    checks=(
        (getattr(args,'correlated_dir',None),'construct_ids'),
        (getattr(args,'recipe_dir',None),'recipe_ids'),
        (getattr(args,'upgrade_dir',None),'upgrade_ids'),
        (getattr(args,'resource_dir',None),'resource_ids'),
    )
    for directory,key in checks:
        if not directory:continue
        gate=pathlib.Path(directory)/'gate.tsv'
        meta_path=gate.with_name(gate.name+'.meta.json')
        expected=slot_data.get(key) or []
        if meta_path.is_file():
            try:meta=json.loads(meta_path.read_text(encoding='utf8'))
            except (OSError,json.JSONDecodeError,UnicodeDecodeError) as exc:
                raise GateConfigurationError('Gate metadata is unreadable; reconnect to prepare gates') from exc
            if not isinstance(meta,dict) or meta.get(key)!=expected:
                raise GateConfigurationError('Gate configuration does not match the connected slot')
        elif expected:
            raise GateConfigurationError('Gate configuration metadata is missing; reconnect to prepare gates')

def goal_packet(slot_data, saved, expected_world):
    """Report a supported goal only from the bound world's persisted save."""
    goal=slot_data.get('goal')
    if goal is None:return None  # older test seeds had no client goal
    milestones={'milestone_2':'milestone2','milestone_4':'milestone4',
                'milestone_8':'milestone8','milestone_13':'milestone13'}
    if saved.world_id!=expected_world:raise WorldMismatch('Saved world does not match goal session')
    if goal=='save_earth':
        shared=saved.completed_quests.get('shared',[])
        if any(any(name.casefold()=='savingearth' for name in group) for group in shared):
            return {'cmd':'StatusUpdate','status':30}
        return None
    if goal not in milestones:raise ValueError('Unsupported prototype goal')
    if milestones[goal] in {name.casefold() for name in saved.milestones}:
        return {'cmd':'StatusUpdate','status':30}
    return None

def configured_blueprints(slot_data,bridge_dir,world,saved_unlocks=()):
    ids=slot_data.get('construct_ids')
    if not isinstance(ids,list) or len(ids)!=len(set(ids)) or not ids or any(not isinstance(x,str) or x not in BLUEPRINTS.values() for x in ids):
        raise ValueError('Invalid or missing test construct registry in AP slot data')
    owned={name.casefold() for name in saved_unlocks}
    all_ids={name.casefold() for name in ids}
    expected={name.casefold() for name in ids if name.casefold() not in owned}
    lines=(pathlib.Path(bridge_dir)/'gate.tsv').read_text(encoding='utf8').splitlines()
    if not lines:raise ValueError('Invalid game gate config')
    sinks=[];gated=[];worlds=[]
    for line in lines:
        fields=line.split('\t')
        if len(fields)!=2 or fields[0] not in ('world','sink','unlock'):raise ValueError('Invalid game gate config')
        (worlds if fields[0]=='world' else sinks if fields[0]=='sink' else gated).append(fields[1])
    gated_set={name.casefold() for name in gated}
    if worlds!=[world] or len(gated)!=len(gated_set) or not expected<=gated_set<=all_ids:
        raise ValueError('Game gate config must match this AP test slot and world')
    if gated_set:
        if len(sinks)!=1 or sinks[0].casefold() in gated_set or sinks[0].casefold() not in owned:
            raise ValueError('Game gate config must match this AP test slot and world')
    elif sinks:
        raise ValueError('Game gate config must match this AP test slot and world')
    return {item:name for item,name in BLUEPRINTS.items() if name in ids}

def configured_upgrades(slot_data,upgrade_dir,world,saved_chips=(),saved_modules=()):
    rows=slot_data.get('upgrade_ids',[])
    if not isinstance(rows,list):raise ValueError('Invalid upgrade registry in AP slot data')
    pairs=[]
    for row in rows:
        if not isinstance(row,dict) or row.get('kind') not in ('chip','module') or not isinstance(row.get('game_id'),str):raise ValueError('Invalid upgrade entry')
        pairs.append((row['kind'],row['game_id']))
    if len(pairs)!=len(set(pairs)) or not set(pairs)<=set(UPGRADES.values()):raise ValueError('Unknown or duplicate upgrade entry')
    if not pairs:return {}
    owned={'chip':{name.casefold() for name in saved_chips},'module':{name.casefold() for name in saved_modules}}
    lines=(pathlib.Path(upgrade_dir)/'gate.tsv').read_text(encoding='utf8').splitlines()
    config={'chip':set(),'module':set()};sinks={};worlds=[]
    for line in lines:
        fields=line.split('\t')
        if len(fields)!=2:raise ValueError('Invalid upgrade gate config')
        key,name=fields
        if key=='world':worlds.append(name)
        elif key in config:
            if name in config[key]:raise ValueError('Duplicate upgrade gate ID')
            config[key].add(name)
        elif key in ('chip_sink','module_sink') and key not in sinks:sinks[key]=name
        else:raise ValueError('Invalid upgrade gate field')
    if worlds!=[world]:raise ValueError('Upgrade gate config must match this world')
    for kind in config:
        all_ids={name.casefold() for pair_kind,name in pairs if pair_kind==kind}
        expected={name.casefold() for pair_kind,name in pairs if pair_kind==kind and name.casefold() not in owned[kind]}
        gated_set={name.casefold() for name in config[kind]}
        if len(config[kind])!=len(gated_set) or not expected<=gated_set<=all_ids:
            raise ValueError('Upgrade gate config must match this AP test slot')
        if gated_set:
            sink=sinks.get(kind+'_sink')
            if not sink or not is_allowed_upgrade_sink(kind,sink,gated_set,owned[kind]):
                raise ValueError('Upgrade gate config must match this AP test slot')
        elif kind+'_sink' in sinks:
            raise ValueError('Upgrade gate config must match this AP test slot')
    return {item:pair for item,pair in UPGRADES.items() if pair in pairs}

def configured_recipes(slot_data,recipe_dir,world,saved_recipes=()):
    ids=slot_data.get('recipe_ids',[])
    if not isinstance(ids,list) or any(not isinstance(x,str) for x in ids) or len(ids)!=len(set(ids)) or not set(ids)<=set(RECIPES.values()):raise ValueError('Invalid recipe registry')
    if not ids:return {}
    owned={name.casefold() for name in saved_recipes}
    all_ids={name.casefold() for name in ids}
    expected={name.casefold() for name in ids if name.casefold() not in owned}
    fields=[line.split('\t') for line in (pathlib.Path(recipe_dir)/'gate.tsv').read_text(encoding='utf8').splitlines()]
    if not fields or any(len(row)!=2 for row in fields):raise ValueError('Invalid recipe gate configuration')
    worlds=[v for k,v in fields if k=='world'];sinks=[v for k,v in fields if k=='sink'];gated=[v for k,v in fields if k=='unlock']
    gated_set={name.casefold() for name in gated}
    if len(fields)!=len(worlds)+len(sinks)+len(gated) or worlds!=[world] or len(gated)!=len(gated_set) or not expected<=gated_set<=all_ids:raise ValueError('Recipe gate config must match this AP slot and world')
    if gated_set:
        if len(sinks)!=1 or sinks[0].casefold() in gated_set or sinks[0].casefold() not in owned:raise ValueError('Recipe gate config must match this AP slot and world')
    elif sinks:
        raise ValueError('Recipe gate config must match this AP slot and world')
    return {item:name for item,name in RECIPES.items() if name in ids}

def configured_resources(slot_data,resource_dir,world):
    ids=slot_data.get('resource_ids',[])
    if not isinstance(ids,list) or any(type(x) is not int for x in ids) or len(ids)!=len(set(ids)) or not set(ids)<=set(RESOURCES):
        raise ValueError('Invalid resource registry')
    if not ids:return {}
    if (pathlib.Path(resource_dir)/'gate.tsv').read_text(encoding='utf8').splitlines()!=['world\t'+world]:
        raise ValueError('Resource gate must match the selected world')
    return {item:RESOURCES[item] for item in ids}


def slot_maps(valid):
    return ({k:v for k,v in DISCOVERY.items() if v in valid},
            {group:enabled for group,tiers in DELIVERIES.items()
             if (enabled:={tier:location for tier,location in tiers.items() if location in valid})},
            {k:v for k,v in MILESTONES.items() if v in valid})

def unambiguous_personal_state(saved):
    active=saved.active_quests.get('personal',[]);completed=saved.completed_quests.get('personal',[])
    return len(active)<=1 and len(completed)<=1 and bool(active or completed)

def unambiguous_personal_checks(saved, checks, extra_completed=frozenset()):
    """Recover personal progress only when exactly one player array exists."""
    if not checks or not unambiguous_personal_state(saved):return frozenset()
    completed=(EVENT_COMPLETED_QUEST_RULES|set(extra_completed)).intersection(checks)
    return saved_checks(saved,objective_checks=checks,objective_completed_quests=completed)

def unambiguous_personal_event_checks(saved,path,checks):
    return event_checks(path,saved.world_id,checks) if unambiguous_personal_state(saved) else set()


class _NonBlockingExecutor:
    def __init__(self):
        self.worker=concurrent.futures.ThreadPoolExecutor(max_workers=1)

    async def __aenter__(self):
        return self.worker

    async def __aexit__(self, exc_type, exc, _tb):
        loop=asyncio.get_running_loop()
        shutdown=functools.partial(self.worker.shutdown,wait=True,cancel_futures=True)
        cancelled=exc_type is not None and issubclass(exc_type,asyncio.CancelledError)
        if cancelled:
            # Do not hold up cancellation on a worker stuck in a blocking read.
            loop.run_in_executor(None,shutdown)
        else:
            await loop.run_in_executor(None,shutdown)
        return False


async def run_once(args, chat=None):
    loop=asyncio.get_running_loop()
    async with _NonBlockingExecutor() as worker:
        async def call(fn,*args):return await loop.run_in_executor(worker,fn,*args)
        initial=await call(DiscoverySnapshot(args.save,{}))
        live=await query_world_async(args.identity_dir)
        if live!=initial.world_id:raise WorldMismatch('Loaded world differs from selected save')
        state=Session(args.journal,args.slot,live)
        try:
            async with websockets.connect(args.server,open_timeout=10) as ws:
                send_lock=asyncio.Lock()
                async def send(packet):
                    async with send_lock:await ws.send(json.dumps([packet]))
                chat_task=None
                if chat is not None:
                    async def chat_send(packet):await send(packet)
                    async def chat_close():await ws.close()
                    async def pump_chat():
                        try:
                            await chat.send_loop(chat_send,chat_close)
                        except (ConnectionClosed,OSError):
                            pass
                    chat_task=asyncio.create_task(pump_chat())
                async def pump(engine,slot_data):
                    goal_sent=False
                    autosave=SaveAfterGrants()
                    periodic=PeriodicSave(getattr(args,'checkpoint_seconds',120),loop.time())
                    try:
                        while True:
                            packets,status=await call(engine.tick)
                            for packet in packets:await send(packet)
                            if packets:notify(chat,'Sent '+str(len(packets[-1]['locations']))+' checks to Archipelago.')
                            should_save=autosave.should_request(status)
                            if status=='requested':
                                if not getattr(args,'auto_save',False):notify(chat,'Unlock requested; save the game to confirm.')
                            elif getattr(args,'auto_save',False) and (should_save or (status!='requested' and periodic.due(loop.time()))):
                                # Drain currently queued grants first, then
                                # save once for the batch and still confirm
                                # every item from a subsequent disk snapshot.
                                try:
                                    await call(functools.partial(request_save,args.save_bridge_dir,world_id=live))
                                    periodic.reset(loop.time())
                                    notify(chat,'Game save requested for pending unlocks.' if should_save else 'Periodic game save requested for checks.')
                                except Exception as exc:
                                    periodic.reset(loop.time())
                                    notify(chat,'Automatic save failed; save the game manually: '+str(exc))
                            elif status=='confirmed':notify(chat,'Unlock confirmed in saved world.')
                            if not goal_sent and slot_data.get('goal'):
                                goal=goal_packet(slot_data,await call(read_state,args.save),live)
                                if goal:
                                    await send(goal);goal_sent=True
                                    notify(chat,'Goal reported to Archipelago.')
                            await asyncio.sleep(POLL_INTERVAL)
                    except Exception as exc:
                        notify(chat,'Bridge error: '+type(exc).__name__+' '+str(exc))
                        await ws.close(code=1011,reason='prototype bridge error')
                        raise
                task=None
                try:
                    async for raw in ws:
                        for packet in json.loads(raw):
                            command=packet.get('cmd')
                            if command=='RoomInfo':
                                await call(state.room_info,packet)
                                if chat is not None:
                                    games=packet.get('games') or [GAME]
                                    await send({'cmd':'GetDataPackage','games':list(games)})
                                await send({'cmd':'Connect','game':GAME,'name':args.slot,'password':getattr(args,'password',None) if getattr(args,'password',None) is not None else os.environ.get('AP_PASSWORD'),
                                            'uuid':str(uuid.uuid5(uuid.NAMESPACE_URL,GAME+':'+args.slot+':'+live)),
                                            'version':{'major':0,'minor':6,'build':8,'class':'Version'},'items_handling':7,'tags':[],'slot_data':True})
                            elif command=='ConnectionRefused':
                                if chat is not None:chat.handle_packet(packet)
                                raise RuntimeError('Connection refused: '+str(packet.get('errors')))
                            elif command=='Connected':
                                await send(await call(state.connected_packet,packet))
                                slot_data=packet.get('slot_data') or {}
                                validate_gate_metadata(args,slot_data)
                                owned_saved=await call(read_state,args.save)
                                if owned_saved.world_id!=live:
                                    raise WorldMismatch('Saved world does not match live session')
                                blueprints=configured_blueprints(slot_data,args.correlated_dir,live,owned_saved.constructs)
                                upgrades=configured_upgrades(slot_data,args.upgrade_dir,live,getattr(owned_saved,'chips',()),getattr(owned_saved,'modules',()))
                                recipes=configured_recipes(slot_data,getattr(args,'recipe_dir',WORLD_DATA.parent.parent/'data/runtime/recipe-bridge'),live,getattr(owned_saved,'recipes',()))
                                resource_dir=getattr(args,'resource_dir',WORLD_DATA.parent.parent/'data/runtime/resource-bridge')
                                resources=configured_resources(slot_data,resource_dir,live)
                                resource_tag=None
                                if resources:
                                    resource_tag=session_tag(*(await call(state.journal.binding)))
                                    saved=owned_saved
                                    applied=await call(state.journal.applied_items)
                                    missing=[index for index,item in applied
                                             if item in resources and f'resource:{resource_tag}:{index}:{resources[item][1]}' not in saved.resource_receipts]
                                    if missing:raise ResourceRecoveryError('Saved resource receipts are missing; the world may have been restored from an older backup. Inspect the save before continuing.')
                                discoveries,deliveries,milestones=slot_maps(state.valid_locations)
                                quest_checks,successors=quest_maps(state.valid_locations)
                                additional_quest_checks=observed_event_maps(state.valid_locations)
                                event_quest_checks={**quest_checks,**additional_quest_checks}
                                completion_checks=completion_maps(state.valid_locations)
                                live_quest_checks={**event_quest_checks,**completion_event_maps(state.valid_locations)}
                                personal_completion_events=completion_event_maps(state.valid_locations,'personal')
                                # A single personal array has no ownership
                                # ambiguity. If several players have arrays,
                                # use callbacks only until the current player
                                # can be identified in that save.
                                saved_quest_checks={key:value for key,value in {**event_quest_checks,**completion_checks}.items() if key[0]=='shared'}
                                optional_personal={key:value for key,value in {**event_quest_checks,**completion_checks}.items() if key[0]=='personal'}
                                def personal_progress(saved):
                                    return unambiguous_personal_checks(saved,optional_personal,set(completion_checks))
                                def personal_events(saved):
                                    return unambiguous_personal_event_checks(saved,args.quest_events,personal_completion_events)
                                artifact_checks={value:location for value,location in ARTIFACTS.items() if location in state.valid_locations}
                                region_checks={name:location for name,location in REGIONS.items() if location in state.valid_locations}
                                research_checks={name:location for name,location in RESEARCH.items() if location in state.valid_locations}
                                research_events={(row['pool'],row['game_id']):row['location_id'] for row in RESEARCH_ROWS if row['location_id'] in state.valid_locations}
                                research_event_path=getattr(args,'research_events',WORLD_DATA.parent.parent/'data/runtime/research-events.tsv')
                                completed_rules=completed_quest_rules(saved_quest_checks)|set(completion_checks).intersection(saved_quest_checks)
                                successors={key:value for key,value in successors.items() if key in saved_quest_checks}
                                source=DiscoverySnapshot(args.save,discoveries,delivery_checks=deliveries,milestone_checks=milestones,objective_checks=saved_quest_checks,objective_successors=successors,objective_completed_quests=completed_rules,artifact_checks=artifact_checks,region_checks=region_checks,research_checks=research_checks)
                                def snapshot_source():
                                    snap=source()
                                    extra=frozenset()
                                    if optional_personal:
                                        saved=read_state(args.save)
                                        if saved.world_id!=snap.world_id:raise SaveSnapshotError('Saved world changed while reading quest progress')
                                        extra=personal_progress(saved)
                                    personal_live=personal_events(saved) if optional_personal else set()
                                    return SavedState(snap.world_id,snap.unlocks,snap.observed_checks|extra|personal_live|event_checks(args.quest_events,snap.world_id,live_quest_checks)|research_event_checks(research_event_path,snap.world_id,research_events))
                                transport=functools.partial(request_grant,allowed_unlocks=set(blueprints.values()))
                                if upgrades or recipes or resources:
                                    allowed={kind:{name for entry_kind,name in upgrades.values() if entry_kind==kind} for kind in ('chip','module')}
                                    adapter=MultiUnlockAdapter(challenge=lambda:query_world(args.identity_dir),read_state=lambda:read_state(args.save),
                                        observed_checks=lambda saved:saved_checks(saved,discovery_checks=discoveries,delivery_checks=deliveries,milestone_checks=milestones,objective_checks=saved_quest_checks,objective_successors=successors,objective_completed_quests=completed_rules,artifact_checks=artifact_checks,region_checks=region_checks,research_checks=research_checks)|personal_progress(saved)|personal_events(saved)|event_checks(args.quest_events,saved.world_id,live_quest_checks)|research_event_checks(research_event_path,saved.world_id,research_events),
                                        request_construct=functools.partial(transport,args.correlated_dir),
                                        request_upgrade=functools.partial(request_upgrade,args.upgrade_dir,allowed=allowed),
                                        request_recipe=functools.partial(request_grant,getattr(args,'recipe_dir',WORLD_DATA.parent.parent/'data/runtime/recipe-bridge'),allowed_unlocks=set(recipes.values())),
                                        request_resource=functools.partial(request_resource,resource_dir,allowed={name:amount for name,amount in resources.values()}),
                                        resource_tag=resource_tag)
                                    registry={item:'construct:'+name for item,name in blueprints.items()}
                                    registry.update({item:kind+':'+name for item,(kind,name) in upgrades.items()})
                                    registry.update({item:'recipe:'+name for item,name in recipes.items()})
                                    registry.update({item:f'resource:{name}:{amount}' for item,(name,amount) in resources.items()})
                                else:
                                    adapter=CorrelatedAdapter(challenge=lambda:query_world(args.identity_dir),read_saved_state=snapshot_source,transport_dir=args.correlated_dir,request=transport)
                                    registry=blueprints
                                owned_unlocks={
                                    f'construct:{name}'.casefold() for name in getattr(owned_saved,'constructs',())} | {
                                    f'chip:{name}'.casefold() for name in getattr(owned_saved,'chips',())} | {
                                    f'module:{name}'.casefold() for name in getattr(owned_saved,'modules',())} | {
                                    f'recipe:{name}'.casefold() for name in getattr(owned_saved,'recipes',())}
                                already_owned={item_id for item_id,unlock in registry.items() if unlock.casefold() in owned_unlocks}
                                engine_registry={item_id:unlock for item_id,unlock in registry.items() if item_id not in already_owned}
                                if chat is not None:chat.handle_packet(packet)
                                task=asyncio.create_task(pump(BridgeEngine(state,adapter,engine_registry,noop_items={TEST_TOKEN}|already_owned),slot_data))
                                print('Connected to Archipelago.',flush=True)
                                if chat is not None:print('Type a message to chat, or /help for local commands.',flush=True)
                            elif command=='ReceivedItems':
                                for reply in await call(state.receive_items,packet):await send(reply)
                            elif command in ('PrintJSON','RoomUpdate','DataPackage','InvalidPacket'):
                                if chat is not None:chat.handle_packet(packet)
                finally:
                    if chat_task:
                        chat_task.cancel()
                        try:await chat_task
                        except asyncio.CancelledError:pass
                    if task:
                        task.cancel()
                        try:await task
                        except asyncio.CancelledError:pass
        finally:await call(state.close)


async def run(args, chat=None, *, connect_timeout=15.0):
    loop=asyncio.get_running_loop()
    if chat is None and getattr(args,'chat',False):
        chat=ChatSession()
    if chat is not None:
        chat.start(loop)
        chat.set_status('Starting client...')
    display_server=redact_server_address(getattr(args,'server',''))
    ever_connected=bool(chat is not None and chat.connected)
    deadline=loop.time()+connect_timeout
    try:
        while True:
            try:
                await run_once(args,chat=chat)
                if chat is not None and chat.quit_requested:return
                ever_connected=ever_connected or bool(chat is not None and chat.connected)
            except WorldMismatch:
                raise
            except (OSError,ConnectionClosed,IdentityError,SaveSnapshotError,BridgeTimeout) as exc:
                if chat is not None and chat.quit_requested:return
                ever_connected=ever_connected or bool(chat is not None and chat.connected)
                if not ever_connected and loop.time()>=deadline:
                    raise TimeoutError(str(exc).replace(getattr(args,'server',''),display_server)) from exc
                message=str(exc).replace(getattr(args,'server',''),display_server)
                print('Waiting to reconnect:',message,flush=True)
                if chat is not None:chat.set_status('Waiting for game: '+message)
            if chat is not None and chat.quit_requested:return
            print('Retrying',flush=True)
            if chat is not None:chat.set_status('Retrying')
            await asyncio.sleep(2)
    finally:
        if chat is not None:chat.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('server','slot','save','identity-dir','correlated-dir','journal'):
        parser.add_argument('--'+name,required=True)
    parser.add_argument('--upgrade-dir',default=str(pathlib.Path(__file__).resolve().parents[1]/'data/runtime/upgrade-bridge'))
    parser.add_argument('--recipe-dir',default=str(pathlib.Path(__file__).resolve().parents[1]/'data/runtime/recipe-bridge'))
    parser.add_argument('--quest-events',default=str(pathlib.Path(__file__).resolve().parents[1]/'data/runtime/quest-completions.tsv'))
    parser.add_argument('--research-events',default=str(pathlib.Path(__file__).resolve().parents[1]/'data/runtime/research-events.tsv'))
    parser.add_argument('--auto-save',action='store_true',help='Experimental: request a game save after a batch of received unlocks')
    parser.add_argument('--checkpoint-seconds',type=int,default=120,help='Periodic save interval for check detection; 0 disables periodic saves')
    parser.add_argument('--save-bridge-dir',default=str(pathlib.Path(__file__).resolve().parents[1]/'data/runtime/save-test'))
    try:asyncio.run(run(parser.parse_args()))
    except KeyboardInterrupt:pass
