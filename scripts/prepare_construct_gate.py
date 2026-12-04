#!/usr/bin/env python3
"""Stage a construct gate config from exact game IDs; does not install a mod."""
import argparse,json,pathlib,sys
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'client'))
from saved_state import read_state

def scope_config(world, config):
    if not isinstance(world,str) or not world or any(c in world for c in '\t\r\n'):
        raise ValueError('Invalid saved world ID')
    return 'world\t'+world+'\n'+config

def make_config(*,sink,unlocks,known,saved_unlocks):
    ids=list(unlocks)
    if not ids or any(not isinstance(name,str) or not name.isascii() or not name.replace('_','').isalnum() for name in [sink,*ids]):
        raise ValueError('Use one or more distinct alphanumeric/underscore construct IDs')
    canonical={}
    for name in known:
        folded=name.casefold()
        if folded in canonical:raise ValueError('Ambiguous construct FNames')
        canonical[folded]=name
    if sink.casefold() not in canonical or any(name.casefold() not in canonical for name in ids):raise ValueError('Unknown construct ID')
    sink=canonical[sink.casefold()];ids=[canonical[name.casefold()] for name in ids]
    if len(ids)!=len(set(ids)):raise ValueError('Duplicate construct FNames')
    if sink in ids:raise ValueError('Sink cannot also be gated')
    saved={name.casefold() for name in saved_unlocks}
    if sink.casefold() not in saved:raise ValueError('Sink must already be unlocked in the supplied save')
    if any(name.casefold() in saved for name in ids):raise ValueError('Gated constructs must start locked in the supplied save')
    return 'sink\t'+sink+'\n'+''.join('unlock\t'+name+'\n' for name in sorted(ids))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--save',type=pathlib.Path,required=True);parser.add_argument('--sink',required=True)
    parser.add_argument('--construct',action='append',required=True,help='Exact construct ID; repeat for each gated item')
    parser.add_argument('--output',type=pathlib.Path,default=ROOT/'data/runtime/construct-bridge-staged/gate.tsv')
    args=parser.parse_args();output=args.output.resolve()
    if not output.is_relative_to(ROOT):parser.error('Output must be inside the project')
    known=json.loads((ROOT/'data/ap-candidates/DT_Constructs.json').read_text())
    saved=read_state(args.save)
    config=scope_config(saved.world_id,make_config(sink=args.sink,unlocks=args.construct,known=known,saved_unlocks=saved.constructs))
    output.parent.mkdir(parents=True,exist_ok=True);output.write_text(config,encoding='ascii')
    print('Staged',output,'for',len(args.construct),'constructs; no game files changed')
if __name__=='__main__':main()
