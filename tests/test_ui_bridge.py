import asyncio
import pathlib
import sys
import tempfile
import unittest
from types import SimpleNamespace

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'client'))
from sidecar import ConnectionSettings, SidecarController, StatusEvent, WorldSettingsStore
from ui_bridge import UIBridge
from ui_ipc import UIMailbox


def write_request(mailbox, lines):
    mailbox.ensure()
    target = mailbox.requests_dir / 'request-test.txt'
    content = '\n'.join('\t'.join(str(item) for item in line) for line in lines) + '\n'
    target.write_text(content, encoding='utf8')


CONNECTED = {
    'cmd': 'Connected', 'slot': 1, 'team': 0,
    'players': [{'team': 0, 'slot': 1, 'alias': 'Kirin', 'name': 'Kirin'}],
    'slot_info': {'1': {'name': 'Kirin', 'game': 'Lightyear Frontier Prototype'}},
    'missing_locations': [], 'checked_locations': [],
}


class HoldBridge:
    def __init__(self, *, failure=None, chat_message=None):
        self.failure = failure
        self.chat_message = chat_message
        self.calls = []
        self.sent = []
        self.hold = asyncio.Event()

    async def __call__(self, args, chat):
        self.calls.append(args)
        if self.failure:
            raise self.failure
        chat.handle_packet(CONNECTED)
        if self.chat_message:
            chat.handle_packet(self.chat_message)
        sent_event = asyncio.Event()

        async def send(packet):
            self.sent.append(packet)
            sent_event.set()

        async def close():
            pass

        task = asyncio.create_task(chat.send_loop(send, close))
        try:
            await self.hold.wait()
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


class UIBridgeTests(unittest.IsolatedAsyncioTestCase):
    async def wait_for_file(self, path, needle, timeout=2):
        async def loop():
            while True:
                try:
                    text = path.read_text(encoding='utf8')
                    if needle in text:
                        return text
                except OSError:
                    pass
                await asyncio.sleep(0.01)
        return await asyncio.wait_for(loop(), timeout)

    async def start(self, *, store, root, bridge, default_slot=''):
        controller = SidecarController(
            settings_store=store,
            identity=lambda: 'world-a',
            save_paths=lambda: [root / 'World_1.sav'],
            read_save=lambda path: SimpleNamespace(world_id='world-a'),
            gates_ready=lambda world: True,
            make_client_args=lambda settings, save, world: SimpleNamespace(server=settings.server, slot=settings.slot, password=settings.password),
            bridge_runner=bridge,
        )
        mailbox = UIMailbox(root / 'ui')
        bridge_ui = UIBridge(controller, mailbox, poll_interval=0.01,
                             default_server='ws://localhost:38281', default_slot=default_slot)
        task = asyncio.create_task(controller.run())
        poll = asyncio.create_task(bridge_ui.poll_requests())
        self.addAsyncCleanup(self._cleanup, controller, task, poll)
        return controller, mailbox, bridge_ui

    async def _cleanup(self, controller, task, poll):
        controller.stop()
        for runner in (poll, task):
            if not runner.done():
                runner.cancel()
        await asyncio.gather(task, poll, return_exceptions=True)

    async def test_first_connect_form_saves_per_world_and_connects(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            store = WorldSettingsStore(root / 'world-connections.json')
            bridge = HoldBridge()
            controller, mailbox, ui = await self.start(store=store, root=root, bridge=bridge)
            text = await self.wait_for_file(mailbox.state_path, 'login\t1')
            self.assertIn('needs_connection', text)
            self.assertIn('default_server\t\n', text)
            self.assertIn('default_slot\t\n', text)
            self.assertNotIn('default_password', text)
            self.assertIn('world_id\tworld-a\n', text)
            write_request(mailbox, [['connect', 'example.com:4000', 'Kirin', 'secret']])
            text = await self.wait_for_file(mailbox.state_path, 'status_state\tconnected')
            self.assertIn('login\t0', text)
            self.assertNotIn('secret', text)
            self.assertEqual(bridge.calls[-1].server, 'ws://example.com:4000')
            self.assertEqual(store.load('world-a').password, 'secret')

    async def test_auth_failure_returns_to_form_and_retry_works(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            store = WorldSettingsStore(root / 'world-connections.json')
            bridge = HoldBridge(failure=RuntimeError('Connection refused: [InvalidPassword]'))
            controller, mailbox, ui = await self.start(store=store, root=root, bridge=bridge)
            await self.wait_for_file(mailbox.state_path, 'login\t1')
            write_request(mailbox, [['connect', 'localhost', 'Kirin', 'bad']])
            text = await self.wait_for_file(mailbox.state_path, 'InvalidPassword')
            self.assertIn('login\t1', text)
            self.assertNotIn('bad', text)
            bridge.failure = None
            write_request(mailbox, [['connect', 'localhost', 'Kirin', 'good']])
            text = await self.wait_for_file(mailbox.state_path, 'status_state\tconnected')
            self.assertIn('login\t0', text)

    async def test_failed_auto_connect_prefills_last_good_settings_and_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            store = WorldSettingsStore(root / 'world-connections.json')
            store.save('world-a', ConnectionSettings.from_values('old.example.com:4000', 'Kirin', 'secret'))
            bridge = HoldBridge(failure=RuntimeError('Connection refused: room not found'))
            controller, mailbox, ui = await self.start(store=store, root=root, bridge=bridge)
            text = await self.wait_for_file(mailbox.state_path, 'room address changed')
            self.assertIn('login\t1', text)
            self.assertIn('Connection refused: room not found', text)
            self.assertIn('default_server\tws://old.example.com:4000', text)
            self.assertIn('default_slot\tKirin', text)
            self.assertNotIn('secret', text)
            self.assertEqual(store.load('world-a').server, 'ws://old.example.com:4000')
            bridge.failure = None
            write_request(mailbox, [['connect', 'old.example.com:4000', 'Kirin', '']])
            text = await self.wait_for_file(mailbox.state_path, 'status_state\tconnected')
            self.assertIn('login\t0', text)
            self.assertEqual(bridge.calls[-1].password, 'secret')

    async def test_world_change_clears_old_chat_and_pending_requests(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            store = WorldSettingsStore(root / 'world-connections.json')
            store.save('world-a', ConnectionSettings.from_values('localhost', 'Kirin', 'secret'))
            bridge = HoldBridge(chat_message={'cmd': 'PrintJSON', 'data': [{'type': 'text', 'text': 'old world'}]})
            controller, mailbox, ui = await self.start(store=store, root=root, bridge=bridge)
            await self.wait_for_file(mailbox.state_path, 'message\told world')
            write_request(mailbox, [['say', 'pending']])
            ui.handle_event(StatusEvent('Loading game world...', 'world_changed'))
            text = mailbox.state_path.read_text(encoding='utf8')
            self.assertNotIn('message\told world', text)
            self.assertNotIn('old world', text)
            self.assertEqual(mailbox.read_requests(), [])

    async def test_saved_connection_auto_connects_without_form(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            store = WorldSettingsStore(root / 'world-connections.json')
            store.save('world-a', ConnectionSettings.from_values('localhost', 'Kirin', 'secret'))
            bridge = HoldBridge()
            controller, mailbox, ui = await self.start(store=store, root=root, bridge=bridge)
            text = await self.wait_for_file(mailbox.state_path, 'status_state\tconnected')
            self.assertIn('login\t0', text)
            self.assertEqual(len(bridge.calls), 1)
            self.assertEqual(bridge.calls[0].slot, 'Kirin')

    async def test_item_send_announcement_reaches_mailbox_chat(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            store = WorldSettingsStore(root / 'world-connections.json')
            store.save('world-a', ConnectionSettings.from_values('localhost', 'Kirin', 'secret'))
            packet = {
                'cmd': 'PrintJSON', 'type': 'ItemSend',
                'data': [
                    {'type': 'player_id', 'text': '1'},
                    {'type': 'text', 'text': ' sent '},
                    {'type': 'item_name', 'text': 'Wood Bundle', 'flags': 0},
                    {'type': 'text', 'text': ' to Alice'},
                ],
            }
            bridge = HoldBridge(chat_message=packet)
            controller, mailbox, ui = await self.start(store=store, root=root, bridge=bridge)
            text = await self.wait_for_file(mailbox.state_path, 'message\tKirin sent Wood Bundle to Alice')
            self.assertIn('login\t0', text)

    async def test_chat_request_and_server_message_reach_mailbox(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            store = WorldSettingsStore(root / 'world-connections.json')
            store.save('world-a', ConnectionSettings.from_values('localhost', 'Kirin', 'secret'))
            packet = {'cmd': 'PrintJSON', 'data': [{'type': 'text', 'text': 'Kirin: hello'}]}
            bridge = HoldBridge(chat_message=packet)
            controller, mailbox, ui = await self.start(store=store, root=root, bridge=bridge)
            await self.wait_for_file(mailbox.state_path, 'status_state\tconnected')
            await self.wait_for_file(mailbox.state_path, 'message\tKirin: hello')
            write_request(mailbox, [['say', 'hello world']])
            for _ in range(100):
                if bridge.sent:
                    break
                await asyncio.sleep(0.01)
            self.assertEqual(bridge.sent, [{'cmd': 'Say', 'text': 'hello world'}])
            bridge.sent.clear()
            write_request(mailbox, [['say', '/help']])
            await self.wait_for_file(mailbox.state_path, 'Local commands:')
            self.assertEqual(bridge.sent, [])
            write_request(mailbox, [['say', '!hint Kirin']])
            for _ in range(100):
                if bridge.sent:
                    break
                await asyncio.sleep(0.01)
            self.assertEqual(bridge.sent, [{'cmd': 'Say', 'text': '!hint Kirin'}])


if __name__ == '__main__':
    unittest.main()
