"""Send a save-bound resource request to the game thread."""
import pathlib,re,time
from correlated_bridge import BridgeProtocolError, BridgeTimeout, publish_or_resume

class ResourceGrantDeferred(RuntimeError): pass

def request_resource(directory, *, world_id, item_index, tag, item, amount, allowed, timeout=5, interval=.05):
    if not isinstance(world_id,str) or not world_id or any(c in world_id for c in '\t\r\n'):
        raise BridgeProtocolError('Invalid world ID')
    if not isinstance(item_index,int) or isinstance(item_index,bool) or item_index<0:
        raise BridgeProtocolError('Invalid item index')
    if not isinstance(tag,str) or not re.fullmatch(r'[a-f0-9]{12}',tag) or allowed.get(item)!=amount:
        raise BridgeProtocolError('Invalid resource request')
    directory=pathlib.Path(directory);directory.mkdir(parents=True,exist_ok=True)
    if (directory/'grant.blocked').exists():
        raise BridgeProtocolError('A resource grant needs inspection before retrying: '+str(directory/'grant.blocked'))
    request=directory/'grant.request';response=directory/'grant.response'
    nonce=publish_or_resume(request,[world_id,str(item_index),tag,item,str(amount)])
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        try:data=response.read_text(encoding='utf8')
        except FileNotFoundError:data=''
        fields=data.rstrip('\r\n').split('\t') if data.endswith('\n') else []
        if len(fields)==4 and fields[0]==nonce:
            if fields[1:3]!=[world_id,str(item_index)]:
                raise BridgeProtocolError('Invalid resource grant receipt')
            if fields[3]=='ambiguous':
                raise BridgeProtocolError('A resource grant could not be confirmed. Inspect grant.blocked and the save before retrying.')
            if fields[3]=='full':
                # The game verified zero inventory change and keeps the request
                # pending; defer this item without recording a receipt.
                raise ResourceGrantDeferred('Resource grant deferred until inventory space is available')
            if fields[3]!='invoked':raise BridgeProtocolError('Game rejected resource grant: '+fields[3])
            return nonce
        time.sleep(interval)
    raise BridgeTimeout('Resource grant is waiting for the game or inventory space')
