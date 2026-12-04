"""Experimental file transport for game-thread grants; not wired to real saves.

Each request contains a fresh nonce, world ID, item index and a whitelisted game
unlock. A receipt proves only that the game-side adapter reported a call, not
that the game has saved it. Single-client and single-request only.
"""
import os,pathlib,re,secrets,time

class BridgeProtocolError(RuntimeError): pass
class BridgeTimeout(BridgeProtocolError): pass

def _field(value):
    return isinstance(value,str) and bool(value) and not any(c in value for c in '\t\r\n')

def publish_or_resume(request,fields):
    """Publish once or resume the exact request left by an interrupted client."""
    request=pathlib.Path(request)
    while True:
        try:raw=request.read_text(encoding='utf8')
        except FileNotFoundError:raw=None
        if raw is not None:
            parts=raw.rstrip('\r\n').split('\t') if raw.endswith('\n') else []
            if len(parts)!=len(fields)+1 or not re.fullmatch(r'[a-f0-9]{32}',parts[0]) or parts[1:]!=list(fields):
                raise BridgeProtocolError('A different or invalid request is pending; inspect before retrying')
            return parts[0]
        nonce=secrets.token_hex(16);temp=request.with_name('request.'+nonce+'.tmp')
        try:
            with temp.open('x',encoding='utf8',newline='') as f:
                f.write('\t'.join([nonce,*fields])+'\n');f.flush();os.fsync(f.fileno())
            try:os.link(temp,request)
            except FileExistsError:continue
            return nonce
        finally:temp.unlink(missing_ok=True)

def request_grant(directory, *, world_id, item_index, unlock, timeout=5, interval=.05, allowed_unlocks=None):
    if not _field(world_id) or not isinstance(item_index,int) or isinstance(item_index,bool) or item_index<0:
        raise BridgeProtocolError('Invalid world or item index')
    allowed=frozenset({'LargeRockCutter'} if allowed_unlocks is None else allowed_unlocks)
    if not isinstance(unlock,str) or not re.fullmatch(r'[A-Za-z0-9_]+',unlock) or unlock not in allowed:
        raise BridgeProtocolError('Unlock not supported by configured test bridge')
    directory=pathlib.Path(directory);directory.mkdir(parents=True,exist_ok=True)
    req=directory/'grant.request';ack=directory/'grant.response'
    nonce=publish_or_resume(req,[world_id,str(item_index),unlock])
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        try: data=ack.read_bytes()
        except FileNotFoundError: data=b''
        if data.endswith(b'\n'):
            try: fields=data.decode('utf8').rstrip('\r\n').split('\t')
            except UnicodeError: fields=[]
            if len(fields)==4 and fields[0]==nonce:
                if fields[1]!=world_id or fields[2]!=str(item_index): raise BridgeProtocolError('Receipt identity mismatch')
                if fields[3]!='invoked': raise BridgeProtocolError('Game rejected the request: '+fields[3])
                return nonce
        time.sleep(interval)
    raise BridgeTimeout('Timed out waiting for the game to acknowledge the item')
