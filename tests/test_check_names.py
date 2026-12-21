import json
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORLD = ROOT / 'worlds/lightyear_frontier'


class CheckNameTests(unittest.TestCase):
    def test_location_names_are_human_readable_and_unique(self):
        names = []
        for path in sorted(WORLD.glob('*.json')):
            rows = json.loads(path.read_text(encoding='utf8'))
            if not isinstance(rows, list):
                continue
            for row in rows:
                if isinstance(row, dict) and row.get('location_name'):
                    names.append((row['location_name'], path.name))
        self.assertEqual(len(names), len({name for name, _ in names}))
        for name, source in names:
            self.assertIsNone(re.search(r'\[[^\]]*\]', name), f'{source}: {name}')
            self.assertIsNone(re.search(r'\.json\b|0x[0-9A-Fa-f]+', name), f'{source}: {name}')

    def test_internal_ids_remain_in_world_data(self):
        discoveries = json.loads((WORLD / 'discoveries.json').read_text(encoding='utf8'))
        self.assertTrue(all(row['game_id'] for row in discoveries))
        self.assertTrue(all(row['location_id'] == 100 or row['location_id'] > 0 for row in discoveries))
        quests = json.loads((WORLD / 'completed_quest_checks.json').read_text(encoding='utf8'))
        self.assertTrue(all(row['objective'].startswith('__completed_quest_only__:') for row in quests))
        self.assertTrue(all(row['candidate_id'].startswith('QFlow_') for row in quests))


if __name__ == '__main__':
    unittest.main()
