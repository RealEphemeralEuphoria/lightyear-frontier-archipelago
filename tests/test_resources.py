import json,pathlib,re,sys,unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'client'))
from resource_receipts import complete_receipts,session_tag
from grant_dispatch import process_one

class Journal:
    def __init__(self):self.intent=False;self.receipt=False;self.applied=False
    def binding(self):return ('seed','slot','world')
    def pending(self):return [] if self.applied else [(7,42,100,1)]
    def has_intent(self,index):return self.intent
    def has_receipt(self,index):return self.receipt
    def record_intent(self,index):self.intent=True
    def acknowledge(self,index):self.applied=True

class ResourceTests(unittest.TestCase):
    def test_game_whitelist_matches_world_catalog(self):
        rows=json.loads((ROOT/'worlds/lightyear_frontier/resources.json').read_text())
        script=(ROOT/'Mods/LightyearAPResourceBridge/Scripts/main.lua').read_text()
        raw=re.search(r'local amounts=\{([^}]+)\}',script).group(1)
        allowed={name:int(amount) for name,amount in re.findall(r'(\w+)=(\d+)',raw)}
        self.assertEqual(allowed,{r['game_id']:r['amount'] for r in rows})
        self.assertEqual(len(rows),len({r['item_id'] for r in rows}))
        self.assertEqual(len(rows),len({r['game_id'] for r in rows}))

    def test_only_complete_per_unit_receipts_confirm(self):
        tag=session_tag('seed','slot','world')
        names=[f'APResource_{tag}_7_{i}_3' for i in (1,2)]
        self.assertFalse(complete_receipts(names))
        self.assertEqual(complete_receipts(names+[f'APResource_{tag}_7_3_3']),{f'resource:{tag}:7:3'})
        self.assertNotEqual(tag,session_tag('seed','different','world'))

    def test_replay_requires_saved_receipt_and_game_ack(self):
        journal=Journal();requests=[];tag=session_tag('seed','slot','world')
        key=lambda index,unlock:f'resource:{tag}:{index}:3'
        args=dict(runtime_world_id='world',saved_world_id='world',registry={42:'resource:Wood:3'},
                  request=lambda index,name:requests.append((index,name)),saved_key=key)
        self.assertEqual(process_one(journal,saved_unlocks=set(),**args),'requested')
        self.assertEqual(len(requests),1)
        # A saved marker alone does not prove this process invoked the request.
        self.assertEqual(process_one(journal,saved_unlocks={key(7,'')},**args),'requested')
        journal.receipt=True
        self.assertEqual(process_one(journal,saved_unlocks={key(7,'')},**args),'confirmed')
        self.assertTrue(journal.applied)
        self.assertEqual(process_one(journal,saved_unlocks=set(),**args),'idle')

class ResourceTransportTests(unittest.TestCase):
    def test_full_response_defers_without_removing_request(self):
        import tempfile
        from resource_transport import ResourceGrantDeferred, request_resource
        with tempfile.TemporaryDirectory() as tmp:
            directory=pathlib.Path(tmp)
            nonce='a'*32
            request=directory/'grant.request'
            request.write_text('\t'.join([nonce,'world','7','b'*12,'Wood','10'])+'\n',encoding='utf8')
            (directory/'grant.response').write_text('\t'.join([nonce,'world','7','full'])+'\n',encoding='utf8')
            with self.assertRaises(ResourceGrantDeferred):
                request_resource(directory,world_id='world',item_index=7,tag='b'*12,item='Wood',amount=10,allowed={'Wood':10},timeout=0.2,interval=0.01)
            self.assertTrue(request.exists())

if __name__=='__main__':unittest.main()
