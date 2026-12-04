"""AP session state used by the experimental Lightyear client.

The caller must supply a trustworthy save identity; manually entered labels do
not prove that the currently loaded save matches. Effects must be idempotent.
"""
from journal import Journal, ItemSequenceGap

class SessionError(RuntimeError): pass

class Session:
    def __init__(self, journal_path, slot, save_id):
        self.journal_path=journal_path
        self.slot=slot
        self.save_id=save_id
        self.journal=None
        self.seed=None
        self.connected=False
        self.valid_locations=set()

    def close(self):
        if self.journal is not None:
            self.journal.close()
            self.journal=None
        self.connected=False

    def room_info(self, packet):
        seed=packet.get('seed_name')
        if not isinstance(seed,str) or not seed:
            raise SessionError('Server did not provide a seed identity')
        if self.seed is not None and seed!=self.seed:
            raise SessionError('Server seed changed during connection')
        if self.journal is None:
            self.journal=Journal(self.journal_path, seed=seed, slot=self.slot, save_id=self.save_id)
            self.seed=seed

    def connected_packet(self, packet):
        if self.journal is None: raise SessionError('Connected before RoomInfo')
        missing=packet.get('missing_locations'); checked=packet.get('checked_locations')
        if not isinstance(missing,list) or not isinstance(checked,list):
            raise SessionError('Missing server location list')
        self.valid_locations=set(missing)|set(checked)
        stale=set(self.journal.checks())-self.valid_locations
        if stale: raise SessionError('Journal contains checks outside this slot')
        self.connected=True
        return {'cmd':'LocationChecks','locations':self.journal.checks()}

    def observe_check(self, location):
        return self.observe_checks([location])

    def observe_checks(self, locations):
        if not self.connected or self.journal is None: raise SessionError('Not connected')
        locations=list(locations)
        if any(location not in self.valid_locations for location in locations): raise SessionError('Location not present in this slot')
        self.journal.add_checks(locations)
        return {'cmd':'LocationChecks','locations':self.journal.checks()}

    def receive_items(self, packet):
        if not self.connected or self.journal is None: raise SessionError('Not connected')
        index=packet.get('index');items=packet.get('items')
        if not isinstance(index,int) or isinstance(index,bool) or not isinstance(items,list):
            raise SessionError('Malformed ReceivedItems packet')
        try: self.journal.receive(index,items)
        except ItemSequenceGap: return [{'cmd':'Sync'}, {'cmd':'LocationChecks','locations':self.journal.checks()}]
        return []

    def pending_items(self):
        if self.journal is None: raise SessionError('Not bound')
        return self.journal.pending()

    def acknowledge_item(self,index):
        if self.journal is None: raise SessionError('Not bound')
        self.journal.acknowledge(index)
