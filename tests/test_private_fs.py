import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'client'))
import private_fs


class PrivateFsWindowsTests(unittest.TestCase):
    def setUp(self):
        private_fs._WINDOWS_SECURED.clear()

    def test_acl_failure_prevents_write_and_is_not_cached(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / 'settings.json'
            failure = subprocess.CompletedProcess(['icacls'], 1)
            with mock.patch.object(sys, 'platform', 'win32'), \
                 mock.patch.dict('os.environ', {'USERNAME': 'Player'}, clear=False), \
                 mock.patch.object(private_fs.subprocess, 'run', return_value=failure):
                with self.assertRaises(PermissionError):
                    private_fs.write_private_text(path, 'secret')
            self.assertFalse(path.exists())
            self.assertNotIn(str(path.parent.resolve()), private_fs._WINDOWS_SECURED)

    def test_successful_acl_is_cached_and_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / 'settings.json'
            success = subprocess.CompletedProcess(['icacls'], 0)
            with mock.patch.object(sys, 'platform', 'win32'), \
                 mock.patch.dict('os.environ', {'USERNAME': 'Player'}, clear=False), \
                 mock.patch.object(private_fs.subprocess, 'run', return_value=success) as run:
                private_fs.write_private_text(path, 'secret')
                self.assertEqual(path.read_text(encoding='utf8'), 'secret')
                self.assertIn(str(path.parent.resolve()), private_fs._WINDOWS_SECURED)
                first_calls = run.call_count
                private_fs.write_private_text(path, 'new')
                # Directory ACL was cached; only the file ACL commands run.
                self.assertLess(run.call_count - first_calls, first_calls)


if __name__ == '__main__':
    unittest.main()
