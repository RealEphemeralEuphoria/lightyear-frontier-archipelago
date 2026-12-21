import io
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'client'))
from archipelago_chat import (
    ChatRenderer,
    ChatSession,
    default_save_folder,
    find_saves,
    normalize_server_address,
    read_profile,
    redact_server_address,
    write_profile,
)


class ChatRendererTests(unittest.TestCase):
    def setUp(self):
        self.renderer = ChatRenderer(color=False)
        self.renderer.update_connected({
            'slot': 2,
            'team': 0,
            'players': [
                {'team': 0, 'slot': 1, 'name': 'Alice', 'alias': 'Alice'},
                {'team': 0, 'slot': 2, 'name': 'Kirin', 'alias': 'Kirin'},
            ],
            'slot_info': {
                '1': {'name': 'Alice', 'game': 'Other Game'},
                '2': {'name': 'Kirin', 'game': 'Lightyear Frontier Prototype'},
            },
        })

    def test_renders_chat_players_items_and_locations(self):
        packet = {
            'cmd': 'PrintJSON',
            'type': 'ItemSend',
            'data': [
                {'type': 'player_id', 'text': '1'},
                {'type': 'text', 'text': ' found '},
                {'type': 'item_name', 'text': 'Wood Bundle', 'flags': 0},
                {'type': 'text', 'text': ' at '},
                {'type': 'location_id', 'text': '1078900000', 'player': 2},
                {'type': 'text', 'text': ' for '},
                {'type': 'player_id', 'text': '2'},
            ],
        }
        text = self.renderer.render_packet(packet)
        self.assertEqual(text, 'Alice found Wood Bundle at Wheat_1 for Kirin')

    def test_renders_names_from_server_data_package(self):
        self.renderer.update_data_package({'games': {
            'Lightyear Frontier Prototype': {
                'item_name_to_id': {'Wood Bundle': 42},
                'location_name_to_id': {'Discover Amber': 100},
            },
            'Other Game': {
                'item_name_to_id': {'Other Item': 7},
                'location_name_to_id': {},
            },
        }})
        packet = {
            'cmd': 'PrintJSON',
            'data': [
                {'type': 'item_id', 'text': '42', 'player': 2, 'flags': 0},
                {'type': 'text', 'text': ' at '},
                {'type': 'location_id', 'text': '100', 'player': 2},
            ],
        }
        self.assertEqual(self.renderer.render_packet(packet), 'Wood Bundle at Discover Amber')

    def test_color_output_contains_ansi_codes_when_enabled(self):
        renderer = ChatRenderer(color=True)
        renderer.update_connected({'slot': 1, 'team': 0, 'players': [{'team': 0, 'slot': 1, 'name': 'Kirin'}], 'slot_info': {}})
        packet = {'cmd': 'PrintJSON', 'data': [{'type': 'player_id', 'text': '1'}, {'type': 'text', 'text': ': hi'}]}
        rendered = renderer.render_packet(packet)
        self.assertIn('\x1b[', rendered)
        self.assertIn('Kirin', rendered)

    def test_players_and_help(self):
        self.assertIn('1: Alice', self.renderer.players())
        self.assertIn('/help', self.renderer.help_text())


class AddressAndProfileTests(unittest.TestCase):
    def test_normalizes_common_server_inputs(self):
        self.assertEqual(normalize_server_address('localhost'), 'ws://localhost:38281')
        self.assertEqual(normalize_server_address('example.com:4000'), 'ws://example.com:4000')
        self.assertEqual(normalize_server_address('wss://example.com/room'), 'wss://example.com:38281/room')
        self.assertEqual(normalize_server_address('http://127.0.0.1:8080'), 'ws://127.0.0.1:8080')
        with self.assertRaises(ValueError):
            normalize_server_address('')

    def test_profile_round_trip_omits_secrets(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / 'profile.json'
            write_profile(path, {'server': 'ws://host:38281', 'slot': 'Kirin', 'save': '/tmp/World_1.sav', 'password': 'secret'})
            profile = read_profile(path)
            self.assertEqual(profile['slot'], 'Kirin')
            self.assertNotIn('password', profile)
            self.assertEqual(read_profile(path.with_name('missing.json')), {})


class SaveDiscoveryTests(unittest.TestCase):
    def test_default_save_folder_uses_override_and_windows_localappdata(self):
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {'LIGHTYEAR_SAVE_DIR': '/tmp/custom-saves'}, clear=False):
            self.assertEqual(default_save_folder(), pathlib.Path('/tmp/custom-saves'))
        with mock.patch.dict(os.environ, {'LOCALAPPDATA': 'C:/Users/Player/AppData/Local'}, clear=False):
            os.environ.pop('LIGHTYEAR_SAVE_DIR', None)
            with mock.patch.object(sys, 'platform', 'win32'):
                self.assertEqual(default_save_folder(), pathlib.Path('C:/Users/Player/AppData/Local/FarMech/Saved/SaveGames'))

    def test_redacts_embedded_server_credentials(self):
        self.assertEqual(redact_server_address('ws://user:secret@example.com:4000/room'), 'ws://***@example.com:4000/room')
        self.assertEqual(redact_server_address('example.com:38281'), 'ws://example.com:38281')


class ChatInputSessionTests(unittest.TestCase):
    def test_quit_command_requests_shutdown(self):
        import asyncio
        session = ChatSession(color=False, input_stream=io.StringIO('/quit\n'))
        sent = []
        closed = []

        async def run_test():
            session.start(asyncio.get_running_loop())
            async def send(packet):
                sent.append(packet)
            async def close():
                closed.append(True)
            await asyncio.wait_for(session.send_loop(send, close), 2)
        asyncio.run(run_test())
        session.close()
        self.assertTrue(session.quit_requested)
        self.assertEqual(sent, [])
        self.assertEqual(closed, [True])

    def test_chat_line_is_sent_as_say(self):
        import asyncio
        session = ChatSession(color=False, input_stream=io.StringIO('hello world\n/status\n/quit\n'))
        sent = []

        async def run_test():
            session.start(asyncio.get_running_loop())
            async def send(packet):
                sent.append(packet)
            async def close():
                pass
            await asyncio.wait_for(session.send_loop(send, close), 2)
        asyncio.run(run_test())
        session.close()
        self.assertEqual(sent, [{'cmd': 'Say', 'text': 'hello world'}])


if __name__ == '__main__':
    unittest.main()
