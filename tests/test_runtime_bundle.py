import json
import os
import pathlib
import platform
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'client'))
sys.path.insert(0, str(ROOT / 'scripts'))
import runtime_bundle
import install_client


def write_bundle(directory: pathlib.Path, platform='linux-x64', *, python_version='3.12.16', websockets_version='15.0.1', interpreter_body=None):
    directory.mkdir(parents=True, exist_ok=True)
    interpreter_rel = 'python/bin/python3' if platform == 'linux-x64' else 'python/python.exe'
    if interpreter_body is None:
        interpreter_body = f'#!/bin/sh\necho "sidecar runtime ok python={python_version} websockets={websockets_version}"\n'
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
        'python_version': python_version,
        'archive': 'archive.tar.gz',
        'archive_sha256': '0' * 64,
        'interpreter': interpreter_rel,
        'windowed_interpreter': windowed,
        'site_packages': site_rel,
        'dependencies': {'websockets': websockets_version},
        'dependency_sha256': {'websockets': '1' * 64},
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

    def test_manifest_versions_must_match_loaded_interpreter(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = pathlib.Path(tmp) / 'bundle'
            write_bundle(bundle, python_version='3.11.0')
            validated = runtime_bundle.validate_runtime_bundle(bundle, root=ROOT, self_test=True)
            self.assertEqual(validated.platform, 'linux-x64')
            manifest_path = bundle / 'manifest.json'
            manifest = json.loads(manifest_path.read_text(encoding='utf8'))
            manifest['python_version'] = '3.12.16'
            manifest['dependencies']['websockets'] = '14.0'
            manifest_path.write_text(json.dumps(manifest), encoding='utf8')
            with self.assertRaises(ValueError):
                runtime_bundle.validate_runtime_bundle(bundle, root=ROOT, self_test=True)

    def test_broken_canonical_runtime_is_replaced_by_valid_dist_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / 'client').mkdir()
            (root / 'client/sidecar_main.py').write_text('', encoding='utf8')
            broken = root / 'runtime/linux-x64'
            write_bundle(broken)
            (broken / 'python/bin/python3').unlink()
            write_bundle(root / 'dist/runtime/linux-x64')
            result = runtime_bundle.ensure_bundled_runtime(root, platform='linux-x64', self_test=True)
            self.assertEqual(result.directory, broken.resolve())
            self.assertTrue(result.interpreter.is_file())

    def test_invalid_bundle_is_not_promoted_to_canonical_runtime(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / 'client').mkdir()
            (root / 'client/sidecar_main.py').write_text('', encoding='utf8')
            dist = root / 'dist/runtime/linux-x64'
            write_bundle(dist, interpreter_body='#!/bin/sh\nexit 1\n')
            with self.assertRaises(ValueError):
                runtime_bundle.ensure_bundled_runtime(root, platform='linux-x64', self_test=True)
            self.assertFalse((root / 'runtime/linux-x64').exists())
            self.assertFalse((root / 'runtime/linux-x64.installing').exists())

    def test_archive_preserves_executable_bits_and_symlinks(self):
        import tarfile
        import archive_runtime
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            bundle = root / 'bundle'
            interpreter = write_bundle(bundle)
            target = bundle / 'python/bin/python3.12'
            interpreter.rename(target)
            interpreter.symlink_to('python3.12')
            archive = root / 'runtime.tar.gz'
            archive_runtime.main(['--platform', 'linux-x64', '--input', str(bundle), '--output', str(archive)])
            out = root / 'extracted'
            with tarfile.open(archive, 'r:gz') as handle:
                handle.extractall(out, filter='data')
            restored = out / 'runtime/linux-x64/python/bin/python3'
            self.assertTrue(restored.is_symlink())
            self.assertTrue(os.access(out / 'runtime/linux-x64/python/bin/python3.12', os.X_OK))

    def test_timeout_falls_back_to_healthy_bundle_and_replaces_canonical(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / 'client').mkdir()
            (root / 'client/sidecar_main.py').write_text('', encoding='utf8')
            write_bundle(root / 'runtime/linux-x64', interpreter_body='#!/bin/sh\nsleep 2\n')
            write_bundle(root / 'dist/runtime/linux-x64')
            with mock.patch.object(runtime_bundle, 'SELF_TEST_TIMEOUT', 0.05):
                result = runtime_bundle.ensure_bundled_runtime(root, platform='linux-x64', self_test=True)
            self.assertEqual(result.directory, (root / 'runtime/linux-x64').resolve())
            self.assertIn('sidecar runtime ok', subprocess.run([str(result.interpreter)], capture_output=True, text=True).stdout)

    def test_timeout_during_staged_validation_raises_value_error_and_cleans_staging(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / 'client').mkdir()
            (root / 'client/sidecar_main.py').write_text('', encoding='utf8')
            write_bundle(root / 'dist/runtime/linux-x64', interpreter_body='#!/bin/sh\nsleep 2\n')
            with mock.patch.object(runtime_bundle, 'SELF_TEST_TIMEOUT', 0.05):
                with self.assertRaises(ValueError):
                    runtime_bundle.ensure_bundled_runtime(root, platform='linux-x64', self_test=True)
            self.assertFalse((root / 'runtime/linux-x64').exists())
            self.assertFalse((root / 'runtime/linux-x64.installing').exists())

    @unittest.skipIf(os.name == 'nt', 'POSIX launcher behavior')
    def test_public_linux_launcher_recovers_from_broken_canonical_runtime(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / 'project'
            root.mkdir()
            for name in ('scripts', 'Mods', 'client', 'worlds'):
                shutil.copytree(ROOT / name, root / name, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
            shutil.copy2(ROOT / 'lightyear', root / 'lightyear')
            write_bundle(root / 'runtime/linux-x64', interpreter_body='#!/bin/sh\nexit 1\n')
            python = sys.executable.replace('"', '\"')
            write_bundle(
                root / 'dist/runtime/linux-x64',
                python_version=platform.python_version(),
                interpreter_body=f'#!/bin/sh\nexec "{python}" "$@"\n',
            )
            manifest = json.loads((root / 'dist/runtime/linux-x64/manifest.json').read_text(encoding='utf8'))
            import websockets
            manifest['dependencies']['websockets'] = websockets.__version__
            (root / 'dist/runtime/linux-x64/manifest.json').write_text(json.dumps(manifest), encoding='utf8')
            binary = pathlib.Path(tmp) / 'game/FarMech/Binaries/Win64'
            mods = binary / 'ue4ss/Mods'
            mods.mkdir(parents=True)
            (binary / 'dwmapi.dll').write_bytes(b'test')
            (mods / 'mods.txt').write_text('Unrelated : 1\n', encoding='utf8')
            result = subprocess.run(
                [str(root / 'lightyear'), 'install', '--game-root', str(pathlib.Path(tmp) / 'game')],
                cwd=root, capture_output=True, text=True, timeout=120,
            )
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            manifest_line = next(line for line in result.stdout.splitlines() if line.startswith('Undo manifest: '))
            undo_manifest = manifest_line.split(': ', 1)[1]
            self.assertTrue((mods / 'LightyearAPLauncher/Scripts/main.lua').is_file())
            undo = subprocess.run(
                [str(root / 'lightyear'), 'uninstall', '--undo', undo_manifest],
                cwd=root, capture_output=True, text=True, timeout=120,
            )
            self.assertEqual(undo.returncode, 0, undo.stderr + undo.stdout)
            self.assertFalse((mods / 'LightyearAPLauncher/Scripts/main.lua').exists())

    def _copy_public_project(self, root: pathlib.Path) -> None:
        for name in ('scripts', 'Mods', 'client', 'worlds'):
            shutil.copytree(ROOT / name, root / name, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        shutil.copy2(ROOT / 'lightyear', root / 'lightyear')

    def _write_healthy_wrapper(self, bundle: pathlib.Path) -> None:
        python = sys.executable.replace('"', '\\"')
        write_bundle(
            bundle,
            python_version=platform.python_version(),
            interpreter_body=f'#!/bin/sh\nexec "{python}" "$@"\n',
        )
        manifest = json.loads((bundle / 'manifest.json').read_text(encoding='utf8'))
        import websockets
        manifest['dependencies']['websockets'] = websockets.__version__
        (bundle / 'manifest.json').write_text(json.dumps(manifest), encoding='utf8')

    @unittest.skipIf(os.name == 'nt', 'POSIX launcher behavior')
    def test_public_linux_launcher_times_out_stalled_probe_and_uses_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / 'project'
            root.mkdir()
            self._copy_public_project(root)
            write_bundle(root / 'runtime/linux-x64', interpreter_body='#!/bin/sh\nsleep 30\n')
            self._write_healthy_wrapper(root / 'dist/runtime/linux-x64')
            binary = pathlib.Path(tmp) / 'game/FarMech/Binaries/Win64'
            mods = binary / 'ue4ss/Mods'
            mods.mkdir(parents=True)
            (binary / 'dwmapi.dll').write_bytes(b'test')
            (mods / 'mods.txt').write_text('Unrelated : 1\n', encoding='utf8')
            env = os.environ.copy()
            env['LIGHTYEAR_RUNTIME_PROBE_TIMEOUT'] = '0.2'
            env['LIGHTYEAR_RUNTIME_SELF_TEST_TIMEOUT'] = '0.2'
            result = subprocess.run(
                [str(root / 'lightyear'), 'install', '--game-root', str(pathlib.Path(tmp) / 'game')],
                cwd=root, capture_output=True, text=True, timeout=30, env=env,
            )
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            self.assertIn('exec ', (root / 'runtime/linux-x64/python/bin/python3').read_text(encoding='utf8'))

    @unittest.skipIf(os.name == 'nt', 'POSIX launcher behavior')
    def test_launch_sidecar_returns_before_detached_probe_and_falls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / 'project'
            (root / 'client').mkdir(parents=True)
            (root / 'scripts').mkdir()
            shutil.copy2(ROOT / 'scripts/launch_sidecar.sh', root / 'scripts/launch_sidecar.sh')
            (root / 'client/sidecar_main.py').write_text(
                "import pathlib, sys\n"
                "if '--self-test' in sys.argv:\n    print('sidecar runtime ok')\n"
                "elif '--from-game' in sys.argv:\n    pathlib.Path(__file__).resolve().parents[1].joinpath('data/runtime/launched').write_text('ok')\n",
                encoding='utf8',
            )
            write_bundle(root / 'runtime/linux-x64', interpreter_body='#!/bin/sh\nsleep 30\n')
            self._write_healthy_wrapper(root / 'dist/runtime/linux-x64')
            env = os.environ.copy()
            env['LIGHTYEAR_RUNTIME_PROBE_TIMEOUT'] = '0.2'
            import time
            started = time.monotonic()
            result = subprocess.run(['bash', str(root / 'scripts/launch_sidecar.sh')], cwd=root, capture_output=True, text=True, timeout=2, env=env)
            self.assertEqual(result.returncode, 0)
            self.assertLess(time.monotonic() - started, 0.5)
            marker = root / 'data/runtime/launched'
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline and not marker.exists():
                time.sleep(0.05)
            self.assertTrue(marker.exists(), (root / 'data/runtime/autostart.log').read_text(encoding='utf8'))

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
