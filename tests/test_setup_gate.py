import json
import pathlib
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'client'))
sys.path.insert(0, str(ROOT / 'scripts'))
import setup_gate
import prototype_bridge


class GatePreparationMigrationTests(unittest.IsolatedAsyncioTestCase):
    def make_saved(self, constructs, *, chips=(), modules=(), recipes=()):
        return SimpleNamespace(
            world_id='world-a', constructs=frozenset(constructs),
            recipes=frozenset(recipes), chips=frozenset(chips), modules=frozenset(modules),
        )

    async def prepare(self, *, old_gate, saved_constructs, slot_constructs, slot_upgrades=(), saved_chips=(), saved_modules=(), old_upgrade=None):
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
            upgrade.parent.mkdir(parents=True)
            if old_upgrade is not None:
                upgrade.write_text(old_upgrade, encoding='utf8')
            data = {'construct_ids': slot_constructs, 'recipe_ids': [], 'upgrade_ids': list(slot_upgrades), 'resource_ids': []}
            async def fake_fetch(*args, **kwargs):
                return data, None, 'Kirin'
            saved = self.make_saved(saved_constructs, chips=saved_chips, modules=saved_modules)
            with mock.patch.object(setup_gate, '_fetch_slot_session', fake_fetch), \
                 mock.patch.object(setup_gate, 'read_state', lambda path: saved):
                await setup_gate.prepare_gates(
                    'ws://localhost:38281', 'Kirin', root / 'World_1.sav',
                    output=construct, upgrade_output=upgrade, recipe_output=recipe, resource_output=resource,
                )
            args = SimpleNamespace(
                correlated_dir=str(construct.parent), upgrade_dir=str(upgrade.parent),
                recipe_dir=str(recipe.parent), resource_dir=str(resource.parent),
            )
            prototype_bridge.validate_gate_metadata(args, data)
            prototype_bridge.configured_blueprints(data, args.correlated_dir, 'world-a', saved_constructs)
            prototype_bridge.configured_upgrades(data, args.upgrade_dir, 'world-a', saved_chips, saved_modules)
            prototype_bridge.configured_recipes(data, args.recipe_dir, 'world-a', ())
            content = construct.read_text(encoding='utf8')
            meta = json.loads(pathlib.Path(str(construct) + '.meta.json').read_text(encoding='utf8'))
            upgrade_content = upgrade.read_text(encoding='utf8') if upgrade.exists() else None
            upgrade_meta = json.loads(pathlib.Path(str(upgrade) + '.meta.json').read_text(encoding='utf8')) if upgrade.exists() else None
            return content, meta, upgrade_content, upgrade_meta

    async def test_legacy_matching_gate_is_backfilled_without_rebuilding(self):
        old = 'world\tworld-a\nsink\tHomeBase\nunlock\tAnimalDresser\nunlock\tAutoWaterPump\n'
        content, meta, _, _ = await self.prepare(old_gate=old, saved_constructs={'HomeBase', 'AnimalDresser'}, slot_constructs=['AnimalDresser', 'AutoWaterPump'])
        self.assertEqual(content, old)
        self.assertEqual(meta['world'], 'world-a')
        self.assertEqual(meta['slot'], 'Kirin')
        self.assertEqual(meta['construct_ids'], ['AnimalDresser', 'AutoWaterPump'])

    async def test_regeneration_skips_already_owned_blueprints_and_passes_bridge_validation(self):
        old = 'world\tworld-a\nsink\tHomeBase\nunlock\tAnimalDresser\n'
        content, meta, _, _ = await self.prepare(old_gate=old, saved_constructs={'HomeBase', 'AnimalDresser'}, slot_constructs=['AnimalDresser', 'AutoWaterPump'])
        self.assertIn('sink\tHomeBase\n', content)
        self.assertIn('unlock\tAutoWaterPump\n', content)
        self.assertNotIn('unlock\tAnimalDresser\n', content)
        self.assertEqual(meta['construct_ids'], ['AnimalDresser', 'AutoWaterPump'])

    async def test_fully_owned_constructor_gate_becomes_inactive_with_metadata(self):
        old = 'world\tworld-a\nsink\tHomeBase\nunlock\tAnimalDresser\n'
        content, meta, _, _ = await self.prepare(old_gate=old, saved_constructs={'HomeBase', 'AnimalDresser', 'AutoWaterPump'}, slot_constructs=['AnimalDresser', 'AutoWaterPump'])
        self.assertEqual(content, 'world\tworld-a\n')
        self.assertEqual(meta['construct_ids'], ['AnimalDresser', 'AutoWaterPump'])

    async def test_fully_owned_upgrade_gate_writes_one_world_row_and_passes_bridge_validation(self):
        content, _, upgrade_content, upgrade_meta = await self.prepare(
            old_gate='world\tworld-a\nsink\tHomeBase\nunlock\tAnimalDresser\n',
            saved_constructs={'HomeBase', 'AnimalDresser'},
            slot_constructs=['AnimalDresser'],
            slot_upgrades=[{'kind': 'chip', 'game_id': 'AllDefense0'}],
            saved_chips={'AllDefense0'},
        )
        self.assertEqual(upgrade_content, 'world\tworld-a\n')
        self.assertEqual(upgrade_content.count('world\t'), 1)
        self.assertEqual(upgrade_meta['upgrade_ids'], [{'kind': 'chip', 'game_id': 'AllDefense0'}])
        self.assertEqual(content.count('world\t'), 1)

    async def test_fresh_world_bootstrap_chip_sink_passes_bridge_validation(self):
        _, _, upgrade_content, upgrade_meta = await self.prepare(
            old_gate=None,
            saved_constructs={'HomeBase', 'AnimalDresser'},
            slot_constructs=['AnimalDresser'],
            slot_upgrades=[{'kind': 'chip', 'game_id': 'AllDefense0'}],
            saved_chips=(),
        )
        self.assertIn('chip_sink\tSproutVolley0\n', upgrade_content)
        self.assertIn('chip\tAllDefense0\n', upgrade_content)
        self.assertEqual(upgrade_meta['upgrade_ids'], [{'kind': 'chip', 'game_id': 'AllDefense0'}])

    async def test_existing_upgrade_gate_migrates_without_type_error(self):
        old_upgrade = 'world\tworld-a\nchip_sink\tAllDefense1\nchip\tAllDefense0\n'
        _, _, upgrade_content, upgrade_meta = await self.prepare(
            old_gate=None,
            old_upgrade=old_upgrade,
            saved_constructs={'HomeBase', 'AnimalDresser'},
            slot_constructs=['AnimalDresser'],
            slot_upgrades=[{'kind': 'chip', 'game_id': 'AllDefense0'}],
            saved_chips={'AllDefense1'},
        )
        self.assertEqual(upgrade_content, old_upgrade)
        self.assertEqual(upgrade_meta['upgrade_ids'], [{'kind': 'chip', 'game_id': 'AllDefense0'}])

    async def test_existing_bootstrap_gate_migrates_without_type_error(self):
        old_upgrade = 'world\tworld-a\nchip_sink\tSproutVolley0\nchip\tAllDefense0\n'
        _, _, upgrade_content, upgrade_meta = await self.prepare(
            old_gate=None,
            old_upgrade=old_upgrade,
            saved_constructs={'HomeBase', 'AnimalDresser'},
            slot_constructs=['AnimalDresser'],
            slot_upgrades=[{'kind': 'chip', 'game_id': 'AllDefense0'}],
            saved_chips=(),
        )
        self.assertEqual(upgrade_content, old_upgrade)
        self.assertEqual(upgrade_meta['upgrade_ids'], [{'kind': 'chip', 'game_id': 'AllDefense0'}])

    async def test_partial_upgrade_gate_passes_bridge_validation(self):
        _, _, upgrade_content, upgrade_meta = await self.prepare(
            old_gate=None,
            saved_constructs={'HomeBase', 'AnimalDresser'},
            slot_constructs=['AnimalDresser'],
            slot_upgrades=[{'kind': 'chip', 'game_id': 'AllDefense0'}, {'kind': 'chip', 'game_id': 'AllDefense2'}],
            saved_chips={'AllDefense0', 'AllDefense1'},
        )
        self.assertIn('world\tworld-a\n', upgrade_content)
        self.assertEqual(upgrade_content.count('world\t'), 1)
        self.assertIn('chip\tAllDefense2\n', upgrade_content)
        self.assertNotIn('chip\tAllDefense0\n', upgrade_content)
        self.assertEqual(upgrade_meta['upgrade_ids'], [{'kind': 'chip', 'game_id': 'AllDefense0'}, {'kind': 'chip', 'game_id': 'AllDefense2'}])


if __name__ == '__main__':
    unittest.main()
