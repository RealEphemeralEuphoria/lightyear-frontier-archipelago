#!/usr/bin/env python3
"""Launch the experimental Lightyear AP client with project-local paths.

This is for disposable tests: progression logic and recipe gating remain
incomplete. Run setup_gate.py and install_experimental_bridge.py first.
"""
import argparse,asyncio,hashlib,pathlib,sys,types
from saved_state import SaveSnapshotError, read_state
from prototype_bridge import run
from correlated_bridge import BridgeProtocolError
from resource_receipts import ResourceRecoveryError

ROOT=pathlib.Path(__file__).resolve().parents[1]

def make_args(*,server,slot,save,manual_save=False,journal=None,checkpoint_seconds=30):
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
        save_bridge_dir=str(runtime/'save-test'),auto_save=not manual_save,checkpoint_seconds=checkpoint_seconds)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--server',required=True);p.add_argument('--slot',required=True)
    p.add_argument('--save',type=pathlib.Path,required=True);p.add_argument('--journal',type=pathlib.Path)
    p.add_argument('--manual-save',action='store_true')
    p.add_argument('--checkpoint-seconds',type=int,default=30,help='Seconds between periodic saves for checks; 0 disables periodic saves')
    args=p.parse_args()
    try:
        client=make_args(server=args.server,slot=args.slot,save=args.save,manual_save=args.manual_save,journal=args.journal,checkpoint_seconds=args.checkpoint_seconds)
        print('Starting experimental client; journal:',client.journal,flush=True)
        asyncio.run(run(client))
    except (OSError,ValueError,SaveSnapshotError,BridgeProtocolError,ResourceRecoveryError) as exc:p.exit(1,str(exc)+'\n')
    except KeyboardInterrupt:pass
if __name__=='__main__':main()
