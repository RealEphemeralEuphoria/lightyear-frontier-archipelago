"""Request a world-bound game save; a receipt is not a saved-state check."""
import pathlib
import time
from correlated_bridge import BridgeProtocolError,BridgeTimeout,publish_or_resume

class SaveAfterGrants:
    """Coalesce invoked grants until the queue is waiting for a save."""
    def __init__(self):self.dirty=False
    def should_request(self,status):
        if status=='requested':self.dirty=True
        if status=='awaiting_save' and self.dirty:
            self.dirty=False
            return True
        return False

class PeriodicSave:
    """Request occasional saves so saved-state checks are delivered during play."""
    def __init__(self,interval,now):
        if not isinstance(interval,(int,float)) or isinstance(interval,bool) or interval<0:
            raise ValueError('Save interval must be nonnegative')
        self.interval=interval;self.next=now+interval
    def due(self,now):return bool(self.interval) and now>=self.next
    def reset(self,now):self.next=now+self.interval


def request_save(directory, *, world_id, timeout=5, interval=.05):
    if not isinstance(world_id,str) or not world_id or any(c in world_id for c in '\t\r\n'):
        raise BridgeProtocolError('Invalid world ID')
    directory=pathlib.Path(directory)
    directory.mkdir(parents=True,exist_ok=True)
    request=directory/'request.tsv';response=directory/'response.tsv'
    nonce=publish_or_resume(request,[world_id])
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        try:data=response.read_bytes()
        except FileNotFoundError:data=b''
        if data.endswith(b'\n'):
            try:fields=data.decode('utf8').rstrip('\r\n').split('\t')
            except UnicodeError:fields=[]
            if len(fields)==3 and fields[0]==nonce:
                if fields[1]!=world_id:raise BridgeProtocolError('Save receipt identity mismatch')
                if fields[2]!='accepted':raise BridgeProtocolError('Game did not accept save: '+fields[2])
                return nonce
        time.sleep(interval)
    raise BridgeTimeout('Timed out waiting for the game to acknowledge the save')
