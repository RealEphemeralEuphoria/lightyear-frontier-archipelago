import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'client'))
from grant_dispatch import process_one
from grant_retry import GrantReceipts
from journal import Journal


class GrantRetryTest(unittest.TestCase):
    def test_previously_applied_blueprint_accepts_duplicate_delivery(self):
        journal = Journal(':memory:', seed='seed', slot='slot', save_id='world')
        self.addCleanup(journal.close)
        journal.receive(0, [{'item': 42, 'location': -1, 'player': 1},
                            {'item': 42, 'location': 100, 'player': 1}])
        journal.acknowledge(0)
        calls = []
        result = process_one(journal, runtime_world_id='world', saved_world_id='world',
                             saved_unlocks={'construct:Pipe'}, registry={42: 'construct:Pipe'},
                             request=lambda *args: calls.append(args))
        self.assertEqual(result, 'confirmed')
        self.assertEqual(calls, [])
        self.assertEqual(journal.pending(), [])

    def test_unconfirmed_grant_retries_then_confirms_saved_unlock(self):
        now = [0]
        receipts = GrantReceipts(clock=lambda: now[0], retry_after=30)
        journal = Journal(':memory:', seed='seed', slot='slot', save_id='world')
        self.addCleanup(journal.close)
        journal.receive(0, [{'item': 42, 'location': 1, 'player': 1}])
        calls = []

        def request(index, unlock):
            calls.append((index, unlock))
            receipts.add(index)

        def tick(saved):
            active = receipts.awaiting_save()
            for index in active:
                journal.record_receipt(index)
            return process_one(journal, runtime_world_id='world', saved_world_id='world',
                               saved_unlocks=saved, registry={42: 'construct:Sawmill'},
                               request=request, awaiting_save=active)

        self.assertEqual(tick(set()), 'requested')
        now[0] = 29
        self.assertEqual(tick(set()), 'awaiting_save')
        self.assertEqual(len(calls), 1)
        now[0] = 30
        self.assertEqual(tick(set()), 'requested')
        self.assertEqual(len(calls), 2)
        self.assertEqual(tick({'construct:Sawmill'}), 'confirmed')
        self.assertEqual(tick({'construct:Sawmill'}), 'idle')


if __name__ == '__main__':
    unittest.main()
