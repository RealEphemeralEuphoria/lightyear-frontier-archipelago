import asyncio
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'client'))
from archipelago_chat import QueueInput
from overlay import (
    OverlayChatSession,
    overlay_position,
    parse_wmctrl_window,
    parse_xdotool_geometry,
    parse_xrandr_screens,
)


class OverlayGeometryTests(unittest.TestCase):
    def test_parse_xdotool_geometry(self):
        self.assertEqual(
            parse_xdotool_geometry('WINDOW=123\nX=0\nY=0\nWIDTH=2560\nHEIGHT=1440\nSCREEN=0\n'),
            (0, 0, 2560, 1440),
        )
        self.assertIsNone(parse_xdotool_geometry('WINDOW=123\n'))

    def test_parse_wmctrl_window(self):
        parsed = parse_wmctrl_window('0x04000007  0 0 0 2560 1440 host Lightyear Frontier')
        self.assertEqual(parsed, ('Lightyear Frontier', (0, 0, 2560, 1440)))

    def test_parse_xrandr_screens(self):
        text = 'HDMI-A-1 connected 2560x1440+0+0 (normal)\nDP-1 connected 1920x1080+2560+0 (normal)\n'
        self.assertEqual(parse_xrandr_screens(text), [(0, 0, 2560, 1440), (2560, 0, 1920, 1080)])

    def test_overlay_position_uses_game_monitor(self):
        self.assertEqual(overlay_position((0, 0, 2560, 1440), (430, 330), 20), (2110, 20))
        self.assertEqual(overlay_position((2560, 0, 1920, 1080), (430, 330), 20), (4030, 20))


class FakeOverlay:
    def __init__(self):
        self.logs = []
        self.statuses = []
        self.closed = False
        self.on_send = None
        self.on_close = None

    def append_log(self, text):
        self.logs.append(text)

    def set_status(self, text, state='info'):
        self.statuses.append((text, state))

    def request_close(self):
        self.closed = True


class OverlaySessionTests(unittest.TestCase):
    def test_queue_input_keeps_lines_typed_before_start(self):
        async def run_test():
            source = QueueInput()
            source.push('hello')
            source.start(asyncio.get_running_loop())
            self.assertEqual(await asyncio.wait_for(source.next_line(), 1), 'hello')
        asyncio.run(run_test())

    def test_overlay_renders_chat_and_sets_connected_status(self):
        overlay = FakeOverlay()
        session = OverlayChatSession(overlay)

        async def run_test():
            session.start(asyncio.get_running_loop())
            session.handle_packet({
                'cmd': 'Connected',
                'slot': 1,
                'team': 0,
                'players': [{'team': 0, 'slot': 1, 'alias': 'Kirin', 'name': 'Kirin'}],
                'slot_info': {'1': {'name': 'Kirin', 'game': 'Lightyear Frontier Prototype'}},
            })
            session.handle_packet({
                'cmd': 'PrintJSON',
                'data': [
                    {'type': 'player_id', 'text': '1'},
                    {'type': 'text', 'text': ': hello'},
                ],
            })
            session.close()
        asyncio.run(run_test())
        self.assertEqual(session.status, 'Connected as Kirin')
        self.assertTrue(any('Connected as Kirin' == text and state == 'connected' for text, state in overlay.statuses))
        self.assertEqual(overlay.logs, ['Kirin: hello'])

    def test_quit_from_overlay_closes_window(self):
        overlay = FakeOverlay()
        session = OverlayChatSession(overlay)

        async def run_test():
            session.start(asyncio.get_running_loop())
            overlay.on_send('/quit')
            async def send(packet):
                pass
            async def close():
                pass
            await asyncio.wait_for(session.send_loop(send, close), 1)
        asyncio.run(run_test())
        self.assertTrue(session.quit_requested)
        self.assertTrue(overlay.closed)


if __name__ == '__main__':
    unittest.main()
