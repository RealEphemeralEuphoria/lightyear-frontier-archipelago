import pathlib
import stat
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'client'))
sys.path.insert(0, str(ROOT / 'scripts'))
from ui_ipc import UIMailbox
import install_experimental_bridge as installer


class MailboxTests(unittest.TestCase):
    def test_publish_state_and_parse_requests(self):
        with tempfile.TemporaryDirectory() as tmp:
            mailbox = UIMailbox(pathlib.Path(tmp) / 'ui')
            mailbox.publish(status_state='connected', status_text='Connected as Kirin', login=False,
                            default_server='ws://localhost:38281', default_slot='Kirin',
                            world_id='world-a', message_seq=3,
                            messages=['first message', 'second\tmessage\nline'])
            text = mailbox.state_path.read_text(encoding='utf8')
            self.assertIn('status_state\tconnected\n', text)
            self.assertNotIn('default_password', text)
            self.assertIn('world_id\tworld-a\n', text)
            self.assertIn('message_seq\t3\n', text)
            self.assertIn('message\tsecond message line\n', text)
            self.assertEqual(stat.S_IMODE(mailbox.state_path.stat().st_mode), 0o600)
            mailbox.ensure()
            (mailbox.requests_dir / 'request-test.txt').write_text(
                'connect\tws://localhost:38281\tKirin\tsecret\nsay\thello world\n', encoding='utf8')
            self.assertEqual(stat.S_IMODE(mailbox.requests_dir.stat().st_mode), 0o700)
            requests = mailbox.read_requests()
            self.assertEqual(requests, [('connect', 'ws://localhost:38281', 'Kirin', 'secret'), ('say', 'hello world')])
            self.assertEqual(mailbox.read_requests(), [])

    def test_malformed_request_file_is_ignored_and_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            mailbox = UIMailbox(pathlib.Path(tmp) / 'ui')
            mailbox.ensure()
            bad = mailbox.requests_dir / 'request-bad.txt'
            bad.write_bytes(b'\xff\xfe\x00')
            good = mailbox.requests_dir / 'request-good.txt'
            good.write_text('say\thello\n', encoding='utf8')
            self.assertEqual(mailbox.read_requests(), [('say', 'hello')])
            self.assertFalse(bad.exists())
            self.assertFalse(good.exists())

    def test_lua_overlay_has_valid_syntax(self):
        script = ROOT / 'Mods/LightyearAPOverlay/Scripts/main.lua'
        subprocess.run(['luac5.4', '-p', str(script)], check=True)

    def test_construct_gate_reloads_lua(self):
        subprocess.run(['lua5.4', str(ROOT / 'tests/test_gate_reload.lua')], cwd=ROOT, check=True)

    def test_overlay_mod_is_rendered_for_project_root(self):
        rendered = installer._render(ROOT / 'Mods/LightyearAPOverlay/Scripts/main.lua', ROOT).decode('utf8')
        self.assertIn('lightyear-frontier-archipelago', rendered)
        self.assertIn('requests', rendered)
        self.assertIn('SetAnchors', rendered)
        self.assertIn('Widget_PauseMenu_C', rendered)
        self.assertIn('ensure_pause_umg', rendered)
        self.assertIn('local ensure_hud_reported = false', rendered)
        self.assertIn('panel_focused', rendered)
        self.assertIn('DISPLAY_SECONDS', rendered)
        self.assertIn('display_until', rendered)
        self.assertIn('SetClipping(1)', rendered)
        self.assertIn('max_lines = 4', rendered)
        self.assertIn('message_seq', rendered)
        self.assertIn('default_server', rendered)
        self.assertNotIn('default_password', rendered)
        self.assertIn('SetIgnoreMoveInput(true)', rendered)
        self.assertIn('SetIgnoreMoveInput(false)', rendered)
        self.assertNotIn('ResetIgnoreMoveInput', rendered)
        self.assertNotIn('ResetIgnoreLookInput', rendered)
        self.assertIn('last_login', rendered)
        self.assertNotIn('SetGamePaused', rendered)
        self.assertNotIn('Key.F7', rendered)
        self.assertNotIn('Tab/Enter: next or connect', rendered)
        self.assertNotIn('Click outside: release', rendered)
        self.assertNotIn('lightyear-archipelago\\\\data', rendered)


if __name__ == '__main__':
    unittest.main()
