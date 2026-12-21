import asyncio
import pathlib
import shutil
import sys
import tempfile
import unittest
from types import SimpleNamespace

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'client'))
sys.path.insert(0, str(ROOT / 'scripts'))
from instance_lock import InstanceLock
from sidecar import SidecarController, WorldSettingsStore
from sidecar_main import SidecarRunner, main as sidecar_main
import install_experimental_bridge as installer


class LockTests(unittest.TestCase):
    def test_second_instance_cannot_take_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / 'sidecar.lock'
            first = InstanceLock(path)
            second = InstanceLock(path)
            self.assertTrue(first.acquire())
            self.assertFalse(second.acquire())
            first.release()
            self.assertTrue(second.acquire())
            second.release()

    def test_sidecar_main_skips_when_lock_is_held(self):
        with tempfile.TemporaryDirectory() as tmp:
            runtime = pathlib.Path(tmp)
            holder = InstanceLock(runtime / 'sidecar.lock')
            self.assertTrue(holder.acquire())
            log = runtime / 'sidecar.log'
            code = sidecar_main(['--runtime-dir', str(runtime), '--log', str(log)])
            holder.release()
            self.assertEqual(code, 0)
            self.assertIn('already running', log.read_text(encoding='utf8'))


class LifecycleRunnerTests(unittest.IsolatedAsyncioTestCase):
    async def test_no_configuration_session_waits_for_form_then_exits_with_game(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            save = root / 'World_1.sav'
            store = WorldSettingsStore(root / 'world-connections.json')
            controller = SidecarController(
                settings_store=store,
                identity=lambda: 'world-a',
                save_paths=lambda: [save],
                read_save=lambda path: SimpleNamespace(world_id='world-a'),
                gates_ready=lambda world: True,
                make_client_args=lambda *args: SimpleNamespace(),
                bridge_runner=lambda args, chat: None,
            )
            calls = {'count': 0}

            def game_running():
                calls['count'] += 1
                return calls['count'] == 1

            log = root / 'sidecar.log'
            runner = SidecarRunner(controller, game_running=game_running, log_path=log,
                                   poll_interval=0.01, startup_timeout=None)
            code = await asyncio.wait_for(runner.run(), 2)
            text = log.read_text(encoding='utf8')
            self.assertEqual(code, 0)
            self.assertIn('sidecar started', text)
            self.assertIn('[needs_connection] Enter Archipelago connection details', text)
            self.assertIn('game process closed; stopping sidecar', text)
            self.assertIn('sidecar stopped', text)

    async def test_controller_failure_is_logged(self):
        class BrokenController:
            def subscribe(self, listener):
                return lambda: None
            async def run(self):
                raise RuntimeError('boom')
            def stop(self):
                pass

        with tempfile.TemporaryDirectory() as tmp:
            log = pathlib.Path(tmp) / 'sidecar.log'
            runner = SidecarRunner(BrokenController(), game_running=lambda: True, log_path=log,
                                   poll_interval=0.01, startup_timeout=None)
            code = await asyncio.wait_for(runner.run(), 2)
            text = log.read_text(encoding='utf8')
            self.assertEqual(code, 1)
            self.assertIn('controller failed: RuntimeError: boom', text)


class LauncherInstallTests(unittest.TestCase):
    def test_launcher_mod_is_rendered_with_hidden_sidecar_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            source = ROOT / 'Mods/LightyearAPLauncher/Scripts/main.lua'
            rendered = installer._render(source, root).decode('utf8')
            self.assertIn('launch_sidecar.sh', rendered)
            self.assertNotIn('__LAUNCH_COMMAND__', rendered)
            from unittest import mock
            with mock.patch.object(installer, '_wine_path', return_value='Z:\\path with space\\launch_sidecar.sh'):
                if sys.platform != 'win32':
                    self.assertEqual(installer._launch_command(ROOT), '"Z:\\path with space\\launch_sidecar.sh"')
            launcher = (ROOT / 'scripts/launch_sidecar.sh').read_text()
            self.assertIn('--from-game', launcher)
            self.assertIn('sidecar_main.py', launcher)
            self.assertIn('runtime/linux-x64/python/bin/python3', launcher)
            self.assertIn('runtime_args=(-I)', launcher)
            self.assertIn('PYTHONPATH', launcher)
            self.assertIn('site-packages', launcher)
            batch = (ROOT / 'install.bat').read_text(encoding='utf8')
            self.assertIn('-I', batch)
            self.assertIn('WaitForExit(5000)', batch)

    def test_windows_sidecar_python_prefers_bundled_runtime(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            bundled = root / 'runtime/windows-x64/python/pythonw.exe'
            bundled.parent.mkdir(parents=True)
            bundled.write_bytes(b'')
            with mock.patch.object(installer.sys, 'platform', 'win32'):
                self.assertEqual(installer._sidecar_python(root), bundled)
                command = installer._launch_command(root)
                self.assertTrue(command.startswith('start "" /B '))
                self.assertIn('-I', command)
                self.assertIn('pythonw.exe', command)

    def test_installer_enables_launcher_mod_and_undo_removes_it(self):
        with tempfile.TemporaryDirectory(prefix='launcher-install-', dir=ROOT / 'data/runtime') as tmp:
            tmp = pathlib.Path(tmp)
            project = tmp / 'project'
            game = tmp / 'game'
            for name in ('LightyearAPIdentity', 'LightyearAPConstructBridge', 'LightyearAPLauncher'):
                src = ROOT / 'Mods' / name / 'Scripts/main.lua'
                dst = project / 'Mods' / name / 'Scripts/main.lua'
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
            gate = project / 'data/runtime/construct-bridge/gate.tsv'
            gate.parent.mkdir(parents=True, exist_ok=True)
            gate.write_text('world\ttest-world\n')
            binary = game / 'FarMech/Binaries/Win64'
            mods = binary / 'ue4ss/Mods'
            mods.mkdir(parents=True)
            (binary / 'dwmapi.dll').write_bytes(b'test')
            cfg = mods / 'mods.txt'
            cfg.write_text('Unrelated : 1\n')
            manifest = installer.install(game, project, {'launcher': True})
            script = mods / 'LightyearAPLauncher/Scripts/main.lua'
            self.assertTrue(script.is_file())
            self.assertIn('LightyearAPLauncher : 1', cfg.read_text())
            self.assertIn('launch_sidecar.sh', script.read_text())
            installer.undo(manifest, project)
            self.assertFalse(script.exists())
            self.assertNotIn('LightyearAPLauncher', cfg.read_text())


class CliTests(unittest.TestCase):
    def test_uninstall_without_manifest_refuses_instead_of_installing(self):
        import subprocess
        result = subprocess.run([str(ROOT / 'lightyear'), 'uninstall'], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn('--undo', result.stderr)


class LazyInstallTests(unittest.TestCase):
    def test_lazy_install_needs_no_gate_files_or_network_arguments(self):
        with tempfile.TemporaryDirectory(prefix='lazy-install-', dir=ROOT / 'data/runtime') as tmp:
            tmp = pathlib.Path(tmp)
            project = tmp / 'project'
            game = tmp / 'game'
            for name in ('LightyearAPIdentity', 'LightyearAPConstructBridge',
                         'LightyearAPUpgradeBridge', 'LightyearAPRecipeBridge',
                         'LightyearAPResourceBridge', 'LightyearAPSaveTest',
                         'LightyearAPQuestObserver', 'LightyearAPResearchObserver',
                         'LightyearAPLauncher', 'LightyearAPOverlay'):
                src = ROOT / 'Mods' / name / 'Scripts/main.lua'
                dst = project / 'Mods' / name / 'Scripts/main.lua'
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
            binary = game / 'FarMech/Binaries/Win64'
            mods = binary / 'ue4ss/Mods'
            mods.mkdir(parents=True)
            (binary / 'dwmapi.dll').write_bytes(b'test')
            cfg = mods / 'mods.txt'
            cfg.write_text('Unrelated : 1\n')
            options = installer.infer_options(project, lazy_gates=True)
            self.assertTrue(all(options[name] for name in ('upgrades', 'recipes', 'resources', 'launcher', 'overlay')))
            manifest = installer.install(game, project, options)
            text = cfg.read_text()
            for name in ('LightyearAPIdentity', 'LightyearAPConstructBridge', 'LightyearAPUpgradeBridge',
                         'LightyearAPRecipeBridge', 'LightyearAPResourceBridge', 'LightyearAPLauncher',
                         'LightyearAPOverlay'):
                self.assertIn(name + ' : 1', text)
            self.assertIn('launch_sidecar.sh', (mods / 'LightyearAPLauncher/Scripts/main.lua').read_text())
            self.assertIn('requests', (mods / 'LightyearAPOverlay/Scripts/main.lua').read_text())
            installer.undo(manifest, project)
            self.assertNotIn('LightyearAPLauncher', cfg.read_text())


if __name__ == '__main__':
    unittest.main()
