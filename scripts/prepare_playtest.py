#!/usr/bin/env python3
"""Prepare the experimental AP gates and install the matching UE4SS bridges.

Requires an already-hosted seed, a fresh throwaway save, and a closed game.
Progression and several gate behaviors remain unverified.
"""
import argparse,pathlib,subprocess,sys
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from install_experimental_bridge import DEFAULT_GAME,_game_running,infer_options,install

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--server',required=True);parser.add_argument('--slot',required=True)
    parser.add_argument('--save',type=pathlib.Path,required=True)
    parser.add_argument('--game-root',type=pathlib.Path,default=DEFAULT_GAME)
    parser.add_argument('--manual-save',action='store_true')
    args=parser.parse_args()
    if _game_running(args.game_root):parser.error('Close Lightyear Frontier before preparing the playtest')
    for directory,name in [('construct-bridge','grant.request'),('upgrade-bridge','grant.request'),('recipe-bridge','grant.request'),('resource-bridge','grant.request'),('resource-bridge','grant.blocked'),('save-test','request.tsv')]:
        if (ROOT/'data/runtime'/directory/name).exists():parser.error('Resolve the pending request first: '+directory+'/'+name)
    command=[sys.executable,'-I',str(ROOT/'client/setup_gate.py'),'--server',args.server,'--slot',args.slot,'--save',str(args.save)]
    subprocess.run(command,cwd=ROOT,check=True)
    options=infer_options(ROOT,manual_save=args.manual_save)
    manifest=install(args.game_root,ROOT,options)
    print('Bridge installed. Undo manifest:',manifest,flush=True)
    print('Close the game before running ./lightyear connect with the same server, slot, and save, or use ./lightyear install for the normal in-game client flow.',flush=True)

if __name__=='__main__':main()
