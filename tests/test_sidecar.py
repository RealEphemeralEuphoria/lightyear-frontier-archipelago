import asyncio
import io
import json
import pathlib
import stat
import sys
import tempfile
import unittest
from types import SimpleNamespace

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'client'))
from sidecar import (
    ChatEvent,
    ConnectionSettings,
    SaveMatchError,
    SidecarController,
    StatusEvent,
    WorldSettingsStore,
    find_matching_save,
    gates_ready_for_world,
)
from terminal_adapter import TerminalSidecarAdapter


CONNECTED_PACKET = {
    'cmd': 'Connected',
    'slot': 1,
    'team': 0,
    'players': [{'team': 0, 'slot': 1, 'alias': 'Kirin', 'name': 'Kirin'}],
    'slot_info': {'1': {'name': 'Kirin', 'game': 'Lightyear Frontier Prototype'}},
    'missing_locations': [],
    'checked_locations': [],
}


class FakeArchipelago:
    """Fake bridge/server peer used by the controller tests."""

    def __init__(self, *, failure=None, wait_for_chat=False, chat_message=None):
        self.failure = failure
        self.wait_for_chat = wait_for_chat
        self.chat_message = chat_message
        self.calls = []
        self.sent = []

    async def __call__(self, args, chat):
        self.calls.append(args)
        if self.failure:
            raise self.failure
        chat.handle_packet(CONNECTED_PACKET)
        if self.chat_message is not None:
            chat.handle_packet(self.chat_message)
        if self.wait_for_chat:
            sent_event = asyncio.Event()

            async def send(packet):
                self.sent.append(packet)
                sent_event.set()

            async def close():
                pass

            task = asyncio.create_task(chat.send_loop(send, close))
            try:
                await asyncio.wait_for(sent_event.wait(), 2)
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        return None


class SidecarTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = pathlib.Path(self.tmp.name)
        self.store = WorldSettingsStore(self.root / 'world-connections.json')
        self.save_a = self.root / 'World_1.sav'
        self.save_b = self.root / 'World_2.sav'
        self.saves = {self.save_a: 'world-a', self.save_b: 'world-b'}
        self.prepared = []
        self.ready = set()
        self.bridge = FakeArchipelago()
        self.client_args = []

    def make_controller(self, *, identity='world-a', bridge=None, ready=None, prepare=None, paths=None):
        bridge = bridge or self.bridge
        ready_set = self.ready if ready is None else ready

        def make_args(settings, save_path, world_id):
            args = SimpleNamespace(
                server=settings.server,
                slot=settings.slot,
                password=settings.password,
                checkpoint_seconds=settings.checkpoint_seconds,
                auto_save=not settings.manual_save,
                save=str(save_path),
                world_id=world_id,
            )
            self.client_args.append(args)
            return args

        async def prepare_gates(settings, save_path, world_id):
            self.prepared.append((settings.server, settings.slot, str(save_path), world_id))
            ready_set.add(world_id)

        def read_save(path):
            if path in self.saves:
                return SimpleNamespace(world_id=self.saves[path])
            raise OSError('missing save')

        return SidecarController(
            settings_store=self.store,
            identity=lambda: identity,
            save_paths=paths if paths is not None else (lambda: list(self.saves)),
            read_save=read_save,
            gates_ready=lambda world_id: world_id in ready_set,
            prepare_gates=prepare or prepare_gates,
            make_client_args=make_args,
            bridge_runner=bridge,
        )

    async def test_request_connection_reports_validation_connecting_and_connected(self):
        controller = self.make_controller()
        await controller.bind_world()
        self.assertFalse(controller.request_connection('', 'Kirin'))
        self.assertEqual(controller.events[-1].state, 'validation_error')
        self.assertTrue(controller.request_connection('localhost', 'Kirin', 'secret'))
        self.assertEqual(controller.events[-1].state, 'connecting')
        self.ready.add('world-a')
        await controller.run()
        states = [event.state for event in controller.events if isinstance(event, StatusEvent)]
        self.assertIn('connecting', states)
        self.assertIn('connected', states)
        self.assertEqual(self.client_args[-1].server, 'ws://localhost:38281')
        self.assertEqual(self.client_args[-1].slot, 'Kirin')

    async def test_connection_settings_are_saved_per_world_and_loaded_next_session(self):
        controller = self.make_controller()
        self.ready.update({'world-a', 'world-b'})
        settings = ConnectionSettings.from_values('example.com:4000', 'Kirin', 'secret', checkpoint_seconds=0, manual_save=True)
        self.assertTrue(await controller.connect(settings))
        saved = self.store.load('world-a')
        self.assertEqual(saved.server, 'ws://example.com:4000')
        self.assertEqual(saved.slot, 'Kirin')
        self.assertEqual(saved.password, 'secret')
        self.assertEqual(saved.checkpoint_seconds, 0)
        self.assertTrue(saved.manual_save)
        self.assertNotIn('secret', repr(saved))
        self.assertEqual(stat.S_IMODE(self.store.path.stat().st_mode), 0o600)

        next_controller = self.make_controller(identity='world-a')
        await next_controller.bind_world()
        self.assertEqual(next_controller.current_settings.slot, 'Kirin')
        self.assertEqual(self.store.load('world-b'), None)
        bridge = FakeArchipelago()
        next_controller = self.make_controller(identity='world-a', bridge=bridge)
        await next_controller.run()
        self.assertEqual(len(bridge.calls), 1)
        self.assertEqual(bridge.calls[0].slot, 'Kirin')
        self.assertTrue(any(isinstance(event, StatusEvent) and event.state == 'connected' for event in next_controller.events))

    async def test_live_world_must_match_a_save_before_gate_or_bridge_work(self):
        controller = self.make_controller(identity='world-missing')
        settings = ConnectionSettings.from_values('localhost', 'Kirin')
        self.assertFalse(await controller.connect(settings))
        self.assertEqual(controller.events[-1].state, 'error')
        self.assertIn('No save file matches loaded world', controller.events[-1].text)
        self.assertEqual(self.prepared, [])
        self.assertEqual(self.bridge.calls, [])
        with self.assertRaises(SaveMatchError):
            find_matching_save('world-missing', list(self.saves), read_save=lambda p: SimpleNamespace(world_id=self.saves.get(p)))

    async def test_gate_preparation_runs_only_when_the_save_needs_it(self):
        controller = self.make_controller()
        settings = ConnectionSettings.from_values('localhost', 'Kirin')
        self.assertTrue(await controller.connect(settings))
        self.assertEqual(len(self.prepared), 1)
        self.assertEqual(self.prepared[0][2], str(self.save_a))
        self.assertTrue(await controller.connect(settings))
        self.assertEqual(len(self.prepared), 1)

    async def test_auth_failure_emits_error_event_and_does_not_mark_connected(self):
        bridge = FakeArchipelago(failure=RuntimeError('Connection refused: [InvalidPassword]'))
        controller = self.make_controller(bridge=bridge, ready={'world-a'})
        settings = ConnectionSettings.from_values('localhost', 'Kirin', 'bad')
        self.assertFalse(await controller.connect(settings))
        self.assertFalse(controller.connected)
        self.assertEqual(controller.events[-1].state, 'error')
        self.assertIn('InvalidPassword', controller.events[-1].text)

    async def test_chat_input_and_rendered_messages_are_toolkit_free_events(self):
        packet = {
            'cmd': 'PrintJSON',
            'type': 'Chat',
            'data': [
                {'type': 'player_id', 'text': '1'},
                {'type': 'text', 'text': ': hello'},
            ],
        }
        bridge = FakeArchipelago(wait_for_chat=True, chat_message=packet)
        controller = self.make_controller(bridge=bridge, ready={'world-a'})
        settings = ConnectionSettings.from_values('localhost', 'Kirin')
        task = asyncio.create_task(controller.connect(settings))
        for _ in range(100):
            if controller.connected:
                break
            await asyncio.sleep(0.01)
        self.assertTrue(controller.send_chat('hello'))
        self.assertTrue(await asyncio.wait_for(task, 2))
        self.assertEqual(bridge.sent, [{'cmd': 'Say', 'text': 'hello'}])
        chat_events = [event.text for event in controller.events if isinstance(event, ChatEvent)]
        self.assertIn('Kirin: hello', chat_events)
        self.assertNotIn('tkinter', sys.modules)

    async def test_terminal_adapter_prints_status_and_suppresses_chat_when_disabled(self):
        packet = {'cmd': 'PrintJSON', 'data': [{'type': 'text', 'text': 'Kirin: hello'}]}
        bridge = FakeArchipelago(chat_message=packet)
        controller = self.make_controller(bridge=bridge, ready={'world-a'})
        settings = ConnectionSettings.from_values('localhost', 'Kirin')
        output = []
        adapter = TerminalSidecarAdapter(controller, input_stream=io.StringIO(''), output=output.append, show_chat=False)
        await adapter.run(settings)
        self.assertTrue(any('Connected as Kirin' in line for line in output))
        self.assertNotIn('Kirin: hello', output)


def write_gate(path, content, world, slot='Kirin', server='ws://localhost:38281'):
    import hashlib, json
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding='utf8')
    path.with_name(path.name + '.meta.json').write_text(json.dumps({
        'version': 1, 'world': world, 'slot': slot, 'server': server,
        'file_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
    }), encoding='utf8')


class BridgeRunTests(unittest.IsolatedAsyncioTestCase):
    class Chat:
        def __init__(self):
            self.connected = False
            self.quit_requested = False
            self.statuses = []
        def start(self, loop):
            return self
        def set_status(self, text):
            self.statuses.append(text)
        def close(self):
            pass

    async def test_initial_connection_timeout_raises_without_logging_credentials(self):
        from unittest import mock
        from prototype_bridge import run
        async def fail(*args, **kwargs):
            raise OSError('dns failed')
        chat = self.Chat()
        with mock.patch('prototype_bridge.run_once', fail):
            with self.assertRaises(TimeoutError):
                await run(SimpleNamespace(server='ws://user:secret@example.com:38281'), chat=chat, connect_timeout=0)
        self.assertTrue(all('secret' not in status for status in chat.statuses))

    async def test_world_mismatch_propagates_for_rebinding(self):
        from unittest import mock
        from grant_dispatch import WorldMismatch
        from prototype_bridge import run
        async def mismatch(*args, **kwargs):
            raise WorldMismatch('world changed')
        with mock.patch('prototype_bridge.run_once', mismatch):
            with self.assertRaises(WorldMismatch):
                await run(SimpleNamespace(server='ws://localhost:38281'), chat=self.Chat(), connect_timeout=0)


class AttemptTests(unittest.IsolatedAsyncioTestCase):
    async def test_new_connection_replaces_active_attempt_and_saves_attempt_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            store = WorldSettingsStore(root / 'world-connections.json')
            calls = []
            cancelled = []
            second_started = asyncio.Event()

            async def bridge(args, chat):
                calls.append(args.server)
                if len(calls) == 1:
                    try:
                        await asyncio.Event().wait()
                    except asyncio.CancelledError:
                        cancelled.append(args.server)
                        raise
                chat.handle_packet(CONNECTED_PACKET)
                second_started.set()
                await asyncio.Event().wait()

            controller = SidecarController(
                settings_store=store,
                identity=lambda: 'world-a',
                save_paths=lambda: [root / 'World_1.sav'],
                read_save=lambda path: SimpleNamespace(world_id='world-a'),
                gates_ready=lambda world_id: True,
                make_client_args=lambda settings, save, world: SimpleNamespace(server=settings.server, slot=settings.slot),
                bridge_runner=bridge,
            )
            task = asyncio.create_task(controller.run())
            self.addAsyncCleanup(self._cleanup_task, controller, task)
            await asyncio.sleep(0.02)
            self.assertTrue(controller.request_connection('first.example:4000', 'Kirin', 'one'))
            for _ in range(100):
                if calls:
                    break
                await asyncio.sleep(0.01)
            self.assertEqual(calls, ['ws://first.example:4000'])
            self.assertTrue(controller.request_connection('second.example:4000', 'Kirin', 'two'))
            await asyncio.wait_for(second_started.wait(), 2)
            self.assertEqual(cancelled, ['ws://first.example:4000'])
            self.assertEqual(calls[-1], 'ws://second.example:4000')
            saved = store.load('world-a')
            self.assertEqual(saved.server, 'ws://second.example:4000')
            self.assertEqual(saved.password, 'two')

    async def _cleanup_task(self, controller, task):
        controller.stop()
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)


class SilentAttemptTests(unittest.IsolatedAsyncioTestCase):
    async def test_silent_bridge_times_out_before_connected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            store = WorldSettingsStore(root / 'world-connections.json')
            async def silent(args, chat):
                await asyncio.Event().wait()
            controller = SidecarController(
                settings_store=store,
                identity=lambda: 'world-a',
                save_paths=lambda: [root / 'World_1.sav'],
                read_save=lambda path: SimpleNamespace(world_id='world-a'),
                gates_ready=lambda world_id: True,
                make_client_args=lambda *args: SimpleNamespace(),
                bridge_runner=silent,
                attempt_timeout=0.05,
            )
            settings = ConnectionSettings.from_values('localhost', 'Kirin')
            self.assertFalse(await asyncio.wait_for(controller.connect(settings), 2))
            self.assertIn('Timed out connecting', controller.events[-1].text)

    async def test_async_identity_probe_is_cancelled_by_attempt_deadline(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            store = WorldSettingsStore(root / 'world-connections.json')
            async def slow_identity():
                await asyncio.sleep(0.3)
                return 'world-a'
            controller = SidecarController(
                settings_store=store,
                identity=slow_identity,
                save_paths=lambda: [root / 'World_1.sav'],
                read_save=lambda path: SimpleNamespace(world_id='world-a'),
                gates_ready=lambda world_id: True,
                make_client_args=lambda *args: SimpleNamespace(),
                bridge_runner=lambda args, chat: None,
                attempt_timeout=0.05,
            )
            controller.world_id = 'world-a'
            settings = ConnectionSettings.from_values('localhost', 'Kirin')
            loop = asyncio.get_running_loop()
            started = loop.time()
            self.assertFalse(await controller.connect(settings))
            self.assertLess(loop.time() - started, 0.2)
            self.assertIn('Timed out connecting', controller.events[-1].text)

    async def test_submission_cancels_in_flight_gate_preparation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            store = WorldSettingsStore(root / 'world-connections.json')
            started = asyncio.Event()
            cancelled = []
            calls = []
            async def prepare(settings, save, world):
                calls.append(settings.server)
                if len(calls) == 1:
                    started.set()
                    try:
                        await asyncio.Event().wait()
                    except asyncio.CancelledError:
                        cancelled.append(settings.server)
                        raise
            async def bridge(args, chat):
                chat.handle_packet(CONNECTED_PACKET)
                await asyncio.Event().wait()
            controller = SidecarController(
                settings_store=store,
                identity=lambda: 'world-a',
                save_paths=lambda: [root / 'World_1.sav'],
                read_save=lambda path: SimpleNamespace(world_id='world-a'),
                gates_ready=lambda world_id: False,
                prepare_gates=prepare,
                make_client_args=lambda *args: SimpleNamespace(),
                bridge_runner=bridge,
            )
            task = asyncio.create_task(controller.run())
            self.addAsyncCleanup(self._stop, controller, task)
            await asyncio.sleep(0.02)
            self.assertTrue(controller.request_connection('first.example:4000', 'Kirin'))
            await asyncio.wait_for(started.wait(), 2)
            self.assertTrue(controller.request_connection('second.example:4000', 'Kirin'))
            for _ in range(100):
                if len(calls) == 2:
                    break
                await asyncio.sleep(0.01)
            self.assertEqual(cancelled, ['ws://first.example:4000'])
            self.assertEqual(calls[-1], 'ws://second.example:4000')

    async def _stop(self, controller, task):
        controller.stop()
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)


class WorldRebindTests(unittest.IsolatedAsyncioTestCase):
    async def test_world_change_while_form_is_open_rebinds(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            store = WorldSettingsStore(root / 'world-connections.json')
            live = {'world': 'world-a'}
            controller = SidecarController(
                settings_store=store,
                identity=lambda: live['world'],
                save_paths=lambda: [root / 'World_1.sav'],
                read_save=lambda path: SimpleNamespace(world_id=live['world']),
                gates_ready=lambda world_id: True,
                make_client_args=lambda *args: SimpleNamespace(),
                bridge_runner=lambda args, chat: None,
                world_poll_interval=0.01,
            )
            task = asyncio.create_task(controller.run())
            self.addAsyncCleanup(self._stop_form_test, controller, task)
            for _ in range(100):
                if any(isinstance(event, StatusEvent) and event.state == 'needs_connection' for event in controller.events):
                    break
                await asyncio.sleep(0.01)
            live['world'] = 'world-b'
            for _ in range(100):
                if controller.world_id == 'world-b':
                    break
                await asyncio.sleep(0.01)
            self.assertEqual(controller.world_id, 'world-b')
            self.assertTrue(any(e.state == 'world_changed' for e in controller.events if isinstance(e, StatusEvent)))

    async def _stop_form_test(self, controller, task):
        controller.stop()
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    async def test_bind_world_change_clears_pending_and_emits_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            store = WorldSettingsStore(root / 'world-connections.json')
            live = {'world': 'world-a'}
            controller = SidecarController(
                settings_store=store,
                identity=lambda: live['world'],
                save_paths=lambda: [root / 'World_1.sav'],
                read_save=lambda path: SimpleNamespace(world_id=live['world']),
                gates_ready=lambda world_id: True,
                make_client_args=lambda *args: SimpleNamespace(),
                bridge_runner=lambda args, chat: None,
            )
            await controller.bind_world()
            controller._pending_settings = ConnectionSettings.from_values('old:4000', 'Kirin')
            live['world'] = 'world-b'
            await controller.bind_world()
            events = [event for event in controller.events if isinstance(event, StatusEvent)]
            self.assertTrue(any(event.state == 'world_changed' for event in events))
            self.assertIsNone(controller._pending_settings)
            self.assertEqual(controller.world_id, 'world-b')


class GateMetadataTests(unittest.TestCase):
    def test_bridge_rejects_stale_slot_registry_metadata(self):
        import json, tempfile
        from prototype_bridge import validate_gate_metadata, GateConfigurationError
        with tempfile.TemporaryDirectory() as tmp:
            directory = pathlib.Path(tmp) / 'construct-bridge'
            directory.mkdir()
            gate = directory / 'gate.tsv'
            gate.write_text('world\tworld-a\n', encoding='utf8')
            meta = gate.with_name(gate.name + '.meta.json')
            meta.write_text(json.dumps({'construct_ids': ['A']}), encoding='utf8')
            args = SimpleNamespace(correlated_dir=str(directory), recipe_dir=None, upgrade_dir=None, resource_dir=None)
            validate_gate_metadata(args, {'construct_ids': ['A']})
            with self.assertRaises(GateConfigurationError):
                validate_gate_metadata(args, {'construct_ids': ['B']})
            meta.unlink()
            with self.assertRaises(GateConfigurationError):
                validate_gate_metadata(args, {'construct_ids': ['A']})


class GateFileTests(unittest.TestCase):
    def test_gate_ready_requires_matching_world_slot_server_and_file_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = pathlib.Path(tmp)
            gate = runtime / 'construct-bridge' / 'gate.tsv'
            write_gate(gate, 'world\tworld-a\nsink\tHomeBase\nunlock\tOilPresser\n', 'world-a')
            self.assertTrue(gates_ready_for_world('world-a', runtime_root=runtime))
            self.assertTrue(gates_ready_for_world('world-a', runtime_root=runtime, slot='Kirin', server='localhost'))
            self.assertFalse(gates_ready_for_world('world-b', runtime_root=runtime))
            self.assertFalse(gates_ready_for_world('world-a', runtime_root=runtime, slot='Other'))
            self.assertFalse(gates_ready_for_world('world-a', runtime_root=runtime, server='other:4000'))
            gate.write_text('world\tworld-a\ntampered\n', encoding='utf8')
            self.assertFalse(gates_ready_for_world('world-a', runtime_root=runtime))
            write_gate(gate, 'world\tworld-a\nsink\tHomeBase\nunlock\tOilPresser\n', 'world-a')
            other = runtime / 'resource-bridge' / 'gate.tsv'
            write_gate(other, 'world\tworld-b\n', 'world-b')
            self.assertFalse(gates_ready_for_world('world-a', runtime_root=runtime))
            other.unlink()
            other.with_name(other.name + '.meta.json').unlink()
            self.assertTrue(gates_ready_for_world('world-a', runtime_root=runtime))


if __name__ == '__main__':
    unittest.main()
