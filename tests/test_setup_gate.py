import asyncio
import json
import pathlib
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT / 'client'))
sys.path.insert(0, str(ROOT / 'scripts'))
import setup_gate


class GatePreparationMigrationTests(unittest.IsolatedAsyncioTestCase):
    def make_saved(self, constructs):
        return SimpleNamespace(
            world_id='world-a', constructs=frozenset(constructs),
            recipes=frozenset(), chips=frozenset(), modules=frozenset(),
        )

    async def prepare(self, *, old_gate, saved_constructs, slot_constructs):
        sandbox = ROOT / 'data/runtime'
        with tempfile.TemporaryDirectory(prefix='gate-migration-', dir=sandbox) as tmp:
            root = pathlib.Path(tmp)
            construct = root / 'construct-bridge/gate.tsv'
            upgrade = root / 'upgrade-bridge/gate.tsv'
            recipe = root / 'recipe-bridge/gate.tsv'
            resource = root / 'resource-bridge/gate.tsv'
            construct.parent.mkdir(parents=True)
            if old_gate is not None:
                construct.write_text(old_gate, encoding='utf8')
            data = {'construct_ids': slot_constructs, 'recipe_ids': [], 'upgrade_ids': [], 'resource_ids': []}
            async def fake_fetch(*args, **kwargs):
                return data, None, 'Kirin'
            with mock.patch.object(setup_gate, '_fetch_slot_session', fake_fetch), \
                 mock.patch.object(setup_gate, 'read_state', lambda path: self.make_saved(saved_constructs)):
                await setup_gate.prepare_gates(
                    'ws://localhost:38281', 'Kirin', root / 'World_1.sav',
                    output=construct, upgrade_output=upgrade, recipe_output=recipe, resource_output=resource,
                )
            return construct.read_text(encoding='utf8'), json.loads(pathlib.Path(str(construct) + '.meta.json').read_text(encoding='utf8'))

    async def test_legacy_matching_gate_is_backfilled_without_rebuilding(self):
        old = 'world\tworld-a\nsink\tHomeBase\nunlock\tAlienChair\nunlock\tAlienFence\n'
        content, meta = await self.prepare(old_gate=old, saved_constructs={'HomeBase', 'AlienChair'}, slot_constructs=['AlienChair', 'AlienFence'])
        self.assertEqual(content, old)
        self.assertEqual(meta['world'], 'world-a')
        self.assertEqual(meta['slot'], 'Kirin')
        self.assertEqual(meta['construct_ids'], ['AlienChair', 'AlienFence'])

    async def test_regeneration_skips_already_owned_blueprints(self):
        old = 'world\tworld-a\nsink\tHomeBase\nunlock\tAlienChair\n'
        content, meta = await self.prepare(old_gate=old, saved_constructs={'HomeBase', 'AlienChair'}, slot_constructs=['AlienChair', 'AlienFence'])
        self.assertIn('sink\tHomeBase\n', content)
        self.assertIn('unlock\tAlienFence\n', content)
        self.assertNotIn('unlock\tAlienChair\n', content)
        self.assertEqual(meta['construct_ids'], ['AlienChair', 'AlienFence'])

    async def test_fully_owned_constructor_gate_becomes_inactive_with_metadata(self):
        old = 'world\tworld-a\nsink\tHomeBase\nunlock\tAlienChair\n'
        content, meta = await self.prepare(old_gate=old, saved_constructs={'HomeBase', 'AlienChair', 'AlienFence'}, slot_constructs=['AlienChair', 'AlienFence'])
        self.assertEqual(content, 'world\tworld-a\n')
        self.assertEqual(meta['construct_ids'], ['AlienChair', 'AlienFence'])


if __name__ == '__main__':
    unittest.main()
