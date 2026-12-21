#!/usr/bin/env python3
"""Launch the experimental Lightyear AP client with project-local paths.

This is for disposable tests: progression logic and recipe gating remain
incomplete. Run setup_gate.py and install_experimental_bridge.py first.
"""
import argparse,asyncio,atexit,hashlib,os,pathlib,sys,types
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'client'))
from saved_state import SaveSnapshotError, read_state
from prototype_bridge import run
from correlated_bridge import BridgeProtocolError
from resource_receipts import ResourceRecoveryError
from overlay import display_available, run_with_overlay
from instance_lock import InstanceLock
from sidecar import ConnectionSettings, SidecarController, WorldSettingsStore
from terminal_adapter import TerminalSidecarAdapter
from world_handshake import query_world_async


def make_args(*,server,slot,save,manual_save=False,journal=None,checkpoint_seconds=30,chat=False,password=None):
    if not server or not slot:raise ValueError('Server and slot are required')
    if checkpoint_seconds<0:raise ValueError('Checkpoint interval must be nonnegative')
    save=pathlib.Path(save).resolve();state=read_state(save)
    runtime=ROOT/'data/runtime'
    if journal is None:
        key=hashlib.sha256((server+'\0'+slot+'\0'+state.world_id).encode('utf8')).hexdigest()[:24]
        journal=runtime/'journals'/('session-'+key+'.sqlite')
    journal=pathlib.Path(journal).resolve()
    if not journal.is_relative_to(ROOT):raise ValueError('Journal must be inside the project')
    journal.parent.mkdir(parents=True,exist_ok=True)
    return types.SimpleNamespace(server=server,slot=slot,save=str(save),journal=str(journal),
        identity_dir=str(runtime/'identity'),correlated_dir=str(runtime/'construct-bridge'),
        upgrade_dir=str(runtime/'upgrade-bridge'),recipe_dir=str(runtime/'recipe-bridge'),
        resource_dir=str(runtime/'resource-bridge'),
        quest_events=str(runtime/'quest-completions.tsv'),research_events=str(runtime/'research-events.tsv'),
        save_bridge_dir=str(runtime/'save-test'),auto_save=not manual_save,checkpoint_seconds=checkpoint_seconds,chat=chat,password=password)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--server',required=True);p.add_argument('--slot',required=True)
    p.add_argument('--save',type=pathlib.Path,required=True);p.add_argument('--journal',type=pathlib.Path)
    p.add_argument('--manual-save',action='store_true')
    p.add_argument('--no-chat',action='store_true',help='Disable the interactive Archipelago chat prompt')
    p.add_argument('--no-overlay',action='store_true',help='Use terminal chat instead of the desktop overlay')
    p.add_argument('--checkpoint-seconds',type=int,default=30,help='Seconds between periodic saves for checks; 0 disables periodic saves')
    args=p.parse_args()
    lock=InstanceLock(ROOT/'data/runtime/sidecar.lock')
    if not lock.acquire():
        p.error('The hidden Lightyear AP sidecar is already running; close the game before running the diagnostic client')
    atexit.register(lock.release)
    try:
        use_overlay=not args.no_chat and not args.no_overlay and display_available()
        chat=False if use_overlay else (sys.stdin.isatty() and not args.no_chat)
        client=make_args(server=args.server,slot=args.slot,save=args.save,manual_save=args.manual_save,journal=args.journal,checkpoint_seconds=args.checkpoint_seconds,chat=chat)
        print('Starting experimental client; journal:',client.journal,flush=True)
        if use_overlay:
            try:
                run_with_overlay(client,run)
            except Exception as exc:
                print('Could not start the overlay; falling back to terminal chat:',exc,flush=True)
                client.chat=sys.stdin.isatty() and not args.no_chat
                asyncio.run(run(client))
        else:
            settings=ConnectionSettings.from_values(args.server,args.slot,os.environ.get('AP_PASSWORD'),
                checkpoint_seconds=args.checkpoint_seconds,manual_save=args.manual_save)
            def client_args_for(active,save_path,world_id):
                return types.SimpleNamespace(**{**vars(client),'server':active.server,'slot':active.slot,
                    'save':str(save_path),'password':active.password,'checkpoint_seconds':active.checkpoint_seconds,
                    'auto_save':not active.manual_save,'chat':False})
            controller=SidecarController(
                settings_store=WorldSettingsStore(ROOT/'data/runtime/world-connections.json'),
                identity=lambda:query_world_async(pathlib.Path(client.identity_dir)),
                save_paths=lambda:[pathlib.Path(client.save)],
                gates_ready=lambda world_id:True,
                make_client_args=client_args_for,
                renderer=None,
            )
            adapter=TerminalSidecarAdapter(controller,input_stream=sys.stdin,output=lambda text:print(text,flush=True),
                show_chat=sys.stdin.isatty() and not args.no_chat)
            asyncio.run(adapter.run(settings))
    except (OSError,ValueError,SaveSnapshotError,BridgeProtocolError,ResourceRecoveryError) as exc:p.exit(1,str(exc)+'\n')
    except KeyboardInterrupt:pass
if __name__=='__main__':main()
