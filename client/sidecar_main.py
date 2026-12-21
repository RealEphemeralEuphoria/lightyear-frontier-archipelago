#!/usr/bin/env python3
"""Hidden sidecar process launched when Lightyear Frontier starts.

The process owns one instance lock, writes diagnostics to a local log, runs the
headless sidecar controller, and exits when the game process closes.
"""
from __future__ import annotations

import argparse
import asyncio
import datetime
import pathlib
import platform
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'client'))

from archipelago_chat import find_saves
from game_process import game_process_running
from instance_lock import InstanceLock
from private_fs import secure_directory
from sidecar import ChatEvent, SidecarController, StatusEvent, WorldSettingsStore
from ui_bridge import UIBridge
from ui_ipc import UIMailbox
from world_handshake import query_world_async

RUNTIME = ROOT / 'data/runtime'
LOG_PATH = RUNTIME / 'sidecar.log'
LOCK_PATH = RUNTIME / 'sidecar.lock'
SETTINGS_PATH = RUNTIME / 'world-connections.json'


def write_log(path, message: str) -> None:
    path = pathlib.Path(path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        with path.open('a', encoding='utf8') as handle:
            handle.write(f'{stamp} {message.rstrip()}\n')
    except OSError:
        pass


class SidecarRunner:
    """Run a controller while the game process is alive."""

    def __init__(self, controller, *, game_running=game_process_running, log_path=LOG_PATH,
                 poll_interval: float = 2.0, startup_timeout: float | None = 30.0, clock=time.monotonic,
                 ui_bridge=None):
        self.controller = controller
        self.ui_bridge = ui_bridge
        self.game_running = game_running
        self.log_path = pathlib.Path(log_path)
        self.poll_interval = poll_interval
        self.startup_timeout = startup_timeout
        self.clock = clock

    def log(self, message: str) -> None:
        write_log(self.log_path, message)

    def handle_event(self, event) -> None:
        if isinstance(event, ChatEvent):
            self.log('chat: ' + event.text)
        elif isinstance(event, StatusEvent):
            self.log(f'[{event.state}] {event.text}')
        else:
            self.log(str(event))

    async def run(self) -> int:
        self.log('sidecar started')
        unsubscribe = self.controller.subscribe(self.handle_event)
        task = asyncio.create_task(self.controller.run())
        ui_task = None
        if self.ui_bridge is not None:
            self.ui_bridge.publish()
            ui_task = asyncio.create_task(self.ui_bridge.poll_requests())
        started = self.clock()
        seen_game = False
        ui_failures = 0
        try:
            while True:
                if task.done():
                    exc = task.exception() if not task.cancelled() else None
                    if exc is not None:
                        self.log(f'controller failed: {type(exc).__name__}: {exc}')
                        return 1
                    return 0
                if ui_task is not None and ui_task.done():
                    exc = ui_task.exception() if not ui_task.cancelled() else None
                    self.log(f'ui bridge failed: {type(exc).__name__}: {exc}' if exc else 'ui bridge stopped unexpectedly')
                    ui_failures += 1
                    if ui_failures >= 3:
                        return 1
                    ui_task = asyncio.create_task(self.ui_bridge.poll_requests())
                running = bool(self.game_running())
                if running:
                    seen_game = True
                elif seen_game:
                    self.log('game process closed; stopping sidecar')
                    return 0
                elif self.startup_timeout is not None and self.clock() - started >= self.startup_timeout:
                    self.log('game process did not appear before startup timeout')
                    return 1
                await asyncio.sleep(self.poll_interval)
        finally:
            self.controller.stop()
            if ui_task is not None:
                ui_task.cancel()
                await asyncio.gather(ui_task, return_exceptions=True)
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            unsubscribe()
            self.log('sidecar stopped')


def build_controller(runtime=RUNTIME, log_path=LOG_PATH):
    return SidecarController(
        settings_store=WorldSettingsStore(pathlib.Path(runtime) / 'world-connections.json'),
        identity=lambda: query_world_async(pathlib.Path(runtime) / 'identity'),
        save_paths=find_saves,
    )


def _event_line(event) -> str:
    if isinstance(event, ChatEvent):
        return 'chat: ' + event.text
    if isinstance(event, StatusEvent):
        return f'[{event.state}] {event.text}'
    return str(event)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--from-game', action='store_true', help='Started by the game launcher mod')
    parser.add_argument('--runtime-dir', type=pathlib.Path, default=RUNTIME)
    parser.add_argument('--log', type=pathlib.Path, default=LOG_PATH)
    parser.add_argument('--poll-seconds', type=float, default=2.0)
    parser.add_argument('--self-test', action='store_true', help='Validate the bundled runtime imports and exit')
    args = parser.parse_args(argv)
    if args.self_test:
        import websockets
        import bridge_engine  # noqa: F401
        import prototype_bridge  # noqa: F401
        import resource_transport  # noqa: F401
        version = tuple(map(int, websockets.__version__.split('.')[:2]))
        if not ((12, 0) <= version < (16, 0)):
            raise RuntimeError('Unsupported websockets version: ' + websockets.__version__)
        print(f'sidecar runtime ok python={platform.python_version()} websockets={websockets.__version__}', flush=True)
        return 0
    runtime = args.runtime_dir.resolve()
    secure_directory(runtime)
    log_path = args.log.resolve()
    lock = InstanceLock(runtime / 'sidecar.lock')
    if not lock.acquire():
        write_log(log_path, 'sidecar already running; skipping duplicate start')
        return 0
    try:
        write_log(log_path, 'launch received from game' if args.from_game else 'manual sidecar start')
        controller = build_controller(runtime, log_path)
        mailbox = UIMailbox(runtime / 'ui')
        mailbox.ensure()
        mailbox.clear_requests()
        ui_bridge = UIBridge(controller, mailbox)
        runner = SidecarRunner(controller, game_running=game_process_running, log_path=log_path,
                               poll_interval=args.poll_seconds, ui_bridge=ui_bridge)
        return asyncio.run(runner.run())
    except Exception as exc:
        write_log(log_path, f'sidecar start failed: {type(exc).__name__}: {exc}')
        return 1
    finally:
        lock.release()


if __name__ == '__main__':
    sys.exit(main())
