"""Experimental correlated chip/module grant transport; not a playable client."""
import pathlib,re,time
from correlated_bridge import BridgeProtocolError,BridgeTimeout,publish_or_resume

def request_upgrade(directory, *, world_id, item_index, kind, unlock, allowed, timeout=5, interval=.05):
    if not isinstance(world_id,str) or not world_id or any(c in world_id for c in '\t\r\n'):
        raise BridgeProtocolError('Invalid world ID')
    if not isinstance(item_index,int) or isinstance(item_index,bool) or item_index<0 or kind not in ('chip','module'):
        raise BridgeProtocolError('Invalid item index or upgrade type')
    if not isinstance(unlock,str) or not re.fullmatch(r'[A-Za-z0-9_]+',unlock) or unlock not in allowed.get(kind,()):
        raise BridgeProtocolError('Upgrade is not configured')
    directory=pathlib.Path(directory);directory.mkdir(parents=True,exist_ok=True)
    request=directory/'grant.request';response=directory/'grant.response'
    nonce=publish_or_resume(request,[world_id,str(item_index),kind,unlock])
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        try:data=response.read_bytes()
        except FileNotFoundError:data=b''
        if data.endswith(b'\n'):
            try:fields=data.decode('utf8').rstrip('\r\n').split('\t')
            except UnicodeError:fields=[]
            if len(fields)==4 and fields[0]==nonce:
                if fields[1]!=world_id or fields[2]!=str(item_index):raise BridgeProtocolError('Receipt identity mismatch')
                if fields[3]!='invoked':raise BridgeProtocolError('Game rejected request: '+fields[3])
                return nonce
        time.sleep(interval)
    raise BridgeTimeout('Timed out waiting for the game to acknowledge the upgrade')
