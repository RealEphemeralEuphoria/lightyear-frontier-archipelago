import json
import os
import pathlib
import stat
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'client'))
sys.path.insert(0, str(ROOT / 'scripts'))
import runtime_bundle
import install_client


def write_bundle(directory: pathlib.Path, platform='linux-x64', *, interpreter_body='#!/bin/sh\necho "sidecar runtime ok"\n'):
    directory.mkdir(parents=True, exist_ok=True)
    interpreter_rel = 'python/bin/python3' if platform == 'linux-x64' else 'python/python.exe'
    interpreter = directory / interpreter_rel
    interpreter.parent.mkdir(parents=True, exist_ok=True)
    interpreter.write_text(interpreter_body, encoding='utf8')
    interpreter.chmod(interpreter.stat().st_mode | stat.S_IXUSR)
    windowed = None
    if platform == 'windows-x64':
        windowed = 'python/pythonw.exe'
        (directory / windowed).write_bytes(interpreter.read_bytes())
    site_rel = 'python/lib/python3.12/site-packages' if platform == 'linux-x64' else 'python/Lib/site-packages'
    site = directory / site_rel
    (site / 'websockets').mkdir(parents=True)
    manifest = {
        'schema': 1,
        'platform': platform,
        'python_version': '3.12.16',
        'archive': 'archive.tar.gz',
        'archive_sha256': '0' * 64,
        'interpreter': interpreter_rel,
        'windowed_interpreter': windowed,
        'site_packages': site_rel,
        'dependencies': {'websockets': '15.0.1'},
    }
    (directory / 'manifest.json').write_text(json.dumps(manifest), encoding='utf8')
    return interpreter


class RuntimeBundleTests(unittest.TestCase):
    def test_platform_detection(self):
        with mock.patch.object(sys, 'platform', 'linux'), mock.patch('platform.machine', return_value='x86_64'):
            self.assertEqual(runtime_bundle.current_platform(), 'linux-x64')
        with mock.patch.object(sys, 'platform', 'win32'), mock.patch('platform.machine', return_value='AMD64'):
            self.assertEqual(runtime_bundle.current_platform(), 'windows-x64')
        with mock.patch.object(sys, 'platform', 'darwin'), mock.patch('platform.machine', return_value='arm64'):
            with self.assertRaises(ValueError):
                runtime_bundle.current_platform()

    def test_validate_runtime_runs_self_test_and_rejects_bad_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = pathlib.Path(tmp) / 'bundle'
            interpreter = write_bundle(bundle)
            validated = runtime_bundle.validate_runtime_bundle(bundle, platform='linux-x64', root=ROOT, self_test=True)
            self.assertEqual(validated.interpreter, interpreter.resolve())
            manifest_path = bundle / 'manifest.json'
            manifest = json.loads(manifest_path.read_text(encoding='utf8'))
            manifest['interpreter'] = '../outside/python'
            manifest_path.write_text(json.dumps(manifest), encoding='utf8')
            with self.assertRaises(ValueError):
                runtime_bundle.validate_runtime_bundle(bundle, self_test=False)

    def test_ensure_copies_runtime_from_dist_to_canonical_location(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            source = root / 'dist/runtime/linux-x64'
            write_bundle(source)
            result = runtime_bundle.ensure_bundled_runtime(root, platform='linux-x64', self_test=False)
            canonical = root / 'runtime/linux-x64'
            self.assertEqual(result.directory, canonical.resolve())
            self.assertTrue((canonical / 'manifest.json').is_file())
            self.assertTrue(result.interpreter.is_file())

    def test_installer_uses_bundled_runtime_without_creating_venv(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            write_bundle(root / 'dist/runtime/linux-x64')
            with mock.patch.object(runtime_bundle, 'current_platform', return_value='linux-x64'):
                interpreter = install_client.ensure_environment(root, self_test=False)
            self.assertTrue(interpreter.is_file())
            self.assertFalse((root / '.venv').exists())

    def test_sidecar_self_test_mode_exits_cleanly(self):
        import subprocess
        result = subprocess.run(
            [sys.executable, str(ROOT / 'client/sidecar_main.py'), '--self-test'],
            cwd=ROOT, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('sidecar runtime ok', result.stdout)


if __name__ == '__main__':
    unittest.main()
