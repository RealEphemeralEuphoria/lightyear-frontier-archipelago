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


class GateFileTests(unittest.TestCase):
    def test_gate_ready_requires_matching_world(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = pathlib.Path(tmp)
            gate = runtime / 'construct-bridge' / 'gate.tsv'
            gate.parent.mkdir(parents=True)
            gate.write_text('world\tworld-a\nsink\tHomeBase\nunlock\tOilPresser\n', encoding='utf8')
            self.assertTrue(gates_ready_for_world('world-a', runtime_root=runtime))
            self.assertFalse(gates_ready_for_world('world-b', runtime_root=runtime))
            other = runtime / 'resource-bridge' / 'gate.tsv'
            other.parent.mkdir(parents=True)
            other.write_text('world\tworld-b\n', encoding='utf8')
            self.assertFalse(gates_ready_for_world('world-a', runtime_root=runtime))


if __name__ == '__main__':
    unittest.main()
