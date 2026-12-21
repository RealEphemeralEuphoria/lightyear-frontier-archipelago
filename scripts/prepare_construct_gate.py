"""Build construct gate configuration from exact game IDs."""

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
