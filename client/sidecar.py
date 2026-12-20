"""Headless Archipelago sidecar session core for Lightyear Frontier.

This module owns connection settings, loaded-world to save matching, gate
preparation, bridge lifecycle, and toolkit-free status/chat events. Native or
terminal adapters drive this core; it does not import Tk or read stdin by
itself.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import os
import pathlib
from dataclasses import dataclass, field

from archipelago_chat import ChatRenderer, ChatSession, QueueInput, find_saves, normalize_server_address
from saved_state import read_state

ROOT = pathlib.Path(__file__).resolve().parents[1]
RUNTIME = ROOT / 'data/runtime'


class SidecarError(RuntimeError):
    pass


class SaveMatchError(SidecarError):
    pass


@dataclass(frozen=True)
class ConnectionSettings:
    server: str
    slot: str
    password: str | None = field(default=None, repr=False)
    checkpoint_seconds: int = 30
    manual_save: bool = False

    @classmethod
    def from_values(cls, server, slot, password=None, *, checkpoint_seconds=30, manual_save=False):
        if not isinstance(server, str):
            raise ValueError('Server address is required')
        server = normalize_server_address(server)
        if not isinstance(slot, str) or not slot.strip():
            raise ValueError('Slot name is required')
        slot = slot.strip()
        if any(ch in slot for ch in '\t\r\n'):
            raise ValueError('Slot name contains invalid characters')
        if password is not None and not isinstance(password, str):
            raise ValueError('Password must be text')
        if not isinstance(checkpoint_seconds, int) or isinstance(checkpoint_seconds, bool) or checkpoint_seconds < 0:
            raise ValueError('Checkpoint interval must be nonnegative')
        return cls(server, slot, password or None, checkpoint_seconds, bool(manual_save))

    def to_dict(self) -> dict:
        return {
            'server': self.server,
            'slot': self.slot,
            'password': self.password,
            'checkpoint_seconds': self.checkpoint_seconds,
            'manual_save': self.manual_save,
        }

    @classmethod
    def from_dict(cls, row: dict) -> 'ConnectionSettings':
        if not isinstance(row, dict):
            raise ValueError('Invalid connection settings')
        return cls.from_values(
            row.get('server'), row.get('slot'), row.get('password'),
            checkpoint_seconds=row.get('checkpoint_seconds', 30),
            manual_save=row.get('manual_save', False),
        )


class WorldSettingsStore:
    """Store connection settings in a local JSON file, keyed by world ID."""

    def __init__(self, path):
        self.path = pathlib.Path(path)

    @staticmethod
    def _check_world_id(world_id):
        if not isinstance(world_id, str) or not world_id or any(ch in world_id for ch in '\t\r\n'):
            raise ValueError('Invalid world ID')

    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding='utf8'))
        except (OSError, json.JSONDecodeError):
            return {'worlds': {}}
        if not isinstance(data, dict) or not isinstance(data.get('worlds'), dict):
            return {'worlds': {}}
        return data

    def load(self, world_id: str) -> ConnectionSettings | None:
        self._check_world_id(world_id)
        row = self._read()['worlds'].get(world_id)
        if not isinstance(row, dict):
            return None
        try:
            return ConnectionSettings.from_dict(row)
        except ValueError:
            return None

    def save(self, world_id: str, settings: ConnectionSettings) -> None:
        self._check_world_id(world_id)
        if not isinstance(settings, ConnectionSettings):
            raise ValueError('Expected ConnectionSettings')
        data = self._read()
        data['worlds'][world_id] = settings.to_dict()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_name(self.path.name + '.new')
        temp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n', encoding='utf8')
        try:
            os.chmod(temp, 0o600)
        except OSError:
            pass
        os.replace(temp, self.path)


@dataclass(frozen=True)
class StatusEvent:
    text: str
    state: str


@dataclass(frozen=True)
class ChatEvent:
    text: str


def gates_ready_for_world(world_id: str, *, runtime_root=RUNTIME) -> bool:
    """Return True when existing gate files are already bound to ``world_id``."""
    if not isinstance(world_id, str) or not world_id:
        return False
    runtime_root = pathlib.Path(runtime_root)
    construct = runtime_root / 'construct-bridge' / 'gate.tsv'
    try:
        lines = construct.read_text(encoding='utf8').splitlines()
    except OSError:
        return False
    if f'world\t{world_id}' not in lines:
        return False
    for name in ('upgrade-bridge', 'recipe-bridge', 'resource-bridge'):
        path = runtime_root / name / 'gate.tsv'
        if not path.is_file():
            continue
        try:
            other = path.read_text(encoding='utf8').splitlines()
        except OSError:
            return False
        if other and f'world\t{world_id}' not in other:
            return False
    return True


def find_matching_save(world_id: str, paths, *, read_save=read_state) -> pathlib.Path:
    """Find the save file whose persisted world ID matches the live game."""
    if not isinstance(world_id, str) or not world_id or any(ch in world_id for ch in '\t\r\n'):
        raise SaveMatchError('Game returned no usable loaded world ID')
    if isinstance(paths, (str, pathlib.Path)):
        paths = [paths]
    candidates = []
    for raw in paths or []:
        path = pathlib.Path(raw)
        try:
            saved = read_save(path)
        except Exception:
            continue
        if getattr(saved, 'world_id', None) == world_id:
            candidates.append(path)
    if not candidates:
        raise SaveMatchError(f'No save file matches loaded world {world_id}')

    def sort_key(path):
        try:
            modified = path.stat().st_mtime_ns
        except OSError:
            modified = 0
        return modified, str(path)

    return max(candidates, key=sort_key)


def _state_for_status(text: str) -> str:
    lower = text.lower()
    if 'connected as' in lower:
        return 'connected'
    if any(word in lower for word in ('refused', 'failed', 'error', 'stopped')):
        return 'error'
    if any(word in lower for word in ('waiting', 'reconnect', 'starting', 'connecting', 'preparing')):
        return 'connecting'
    return 'info'


class _ControllerChat(ChatSession):
    """Connect a bridge ChatSession to controller events without a UI toolkit."""

    def __init__(self, controller: 'SidecarController', renderer: ChatRenderer):
        input_source = QueueInput()
        super().__init__(renderer=renderer, input_source=input_source)
        self.controller = controller
        self.queue_input = input_source

    def print(self, text: str | None) -> None:
        if text:
            self.controller._emit(ChatEvent(str(text)))

    def set_status(self, text: str) -> None:
        self.status = text
        state = _state_for_status(text)
        self.controller.connected = state == 'connected'
        if state == 'connected':
            self.controller._save_connected_settings()
        self.controller._emit(StatusEvent(str(text), state))


async def _default_prepare_gates(settings: ConnectionSettings, save_path: pathlib.Path, world_id: str):
    from setup_gate import prepare_gates
    return await prepare_gates(settings.server, settings.slot, save_path, password=settings.password)


def _default_make_client_args(settings: ConnectionSettings, save_path: pathlib.Path, world_id: str):
    from run_experimental import make_args
    return make_args(
        server=settings.server,
        slot=settings.slot,
        save=save_path,
        manual_save=settings.manual_save,
        checkpoint_seconds=settings.checkpoint_seconds,
        chat=False,
        password=settings.password,
    )


async def _default_bridge_runner(args, chat):
    from prototype_bridge import run
    return await run(args, chat=chat)


class SidecarController:
    """Toolkit-free client lifecycle core used by terminal and native adapters."""

    def __init__(
        self,
        *,
        settings_store: WorldSettingsStore,
        identity,
        save_paths=None,
        read_save=read_state,
        gates_ready=None,
        prepare_gates=None,
        make_client_args=None,
        bridge_runner=None,
        emit=None,
        sleep=asyncio.sleep,
        renderer=None,
        retry_delay: float = 2.0,
    ):
        self.settings_store = settings_store
        self.identity = identity
        self.save_paths = save_paths if save_paths is not None else find_saves
        self.read_save = read_save
        self.gates_ready = gates_ready if gates_ready is not None else (lambda world_id: gates_ready_for_world(world_id))
        self.prepare_gates = prepare_gates if prepare_gates is not None else _default_prepare_gates
        self.make_client_args = make_client_args if make_client_args is not None else _default_make_client_args
        self.bridge_runner = bridge_runner if bridge_runner is not None else _default_bridge_runner
        self.emit = emit
        self.sleep = sleep
        self.renderer = renderer or ChatRenderer(color=False)
        self.retry_delay = retry_delay

        self.events: list[StatusEvent | ChatEvent] = []
        self._listeners = []
        self.chat = _ControllerChat(self, self.renderer)
        self.world_id: str | None = None
        self.save_path: pathlib.Path | None = None
        self.current_settings: ConnectionSettings | None = None
        self.connected = False
        self._pending_settings: ConnectionSettings | None = None
        self._pending_announced = False
        self._require_request = False
        self._stopped = False
        self._stop_event = asyncio.Event()
        self._request_event = asyncio.Event()

    def _emit(self, event: StatusEvent | ChatEvent) -> None:
        self.events.append(event)
        if self.emit is not None:
            try:
                self.emit(event)
            except Exception:
                pass
        for listener in list(self._listeners):
            try:
                listener(event)
            except Exception:
                pass

    def subscribe(self, listener):
        self._listeners.append(listener)

        def unsubscribe():
            if listener in self._listeners:
                self._listeners.remove(listener)

        return unsubscribe

    async def _call(self, fn, *args):
        result = fn(*args)
        if inspect.isawaitable(result):
            return await result
        return result

    async def bind_world(self):
        live = await self._call(self.identity)
        paths = await self._call(self.save_paths)
        matched = find_matching_save(live, paths, read_save=self.read_save)
        self.world_id = live
        self.save_path = matched
        self.current_settings = self.settings_store.load(live)
        return live, matched, self.current_settings

    def request_connection(self, server, slot, password=None, *, checkpoint_seconds=30, manual_save=False) -> bool:
        try:
            settings = ConnectionSettings.from_values(
                server, slot, password,
                checkpoint_seconds=checkpoint_seconds,
                manual_save=manual_save,
            )
        except ValueError as exc:
            self._emit(StatusEvent(str(exc), 'validation_error'))
            return False
        if self.world_id is None:
            self._emit(StatusEvent('No loaded world is bound', 'validation_error'))
            return False
        self.current_settings = settings
        self._pending_settings = settings
        self._pending_announced = True
        self._request_event.set()
        self._emit(StatusEvent(f'Connecting to {settings.server} as {settings.slot}', 'connecting'))
        return True

    def send_chat(self, text: str) -> bool:
        if not isinstance(text, str) or not text.strip():
            return False
        self.chat.queue_input.push(text)
        return True

    def stop(self) -> None:
        self._stopped = True
        self._stop_event.set()
        self._request_event.set()
        self.chat.queue_input.push(None)

    def _save_connected_settings(self) -> None:
        if not self.world_id or self.current_settings is None:
            return
        try:
            self.settings_store.save(self.world_id, self.current_settings)
        except (OSError, ValueError) as exc:
            self._emit(StatusEvent('Could not save last connection settings: ' + str(exc), 'info'))

    async def connect(self, server_or_settings, slot=None, password=None, *, checkpoint_seconds=30, manual_save=False) -> bool:
        try:
            if isinstance(server_or_settings, ConnectionSettings):
                settings = ConnectionSettings.from_values(
                    server_or_settings.server, server_or_settings.slot, server_or_settings.password,
                    checkpoint_seconds=server_or_settings.checkpoint_seconds,
                    manual_save=server_or_settings.manual_save,
                )
            else:
                settings = ConnectionSettings.from_values(
                    server_or_settings, slot, password,
                    checkpoint_seconds=checkpoint_seconds,
                    manual_save=manual_save,
                )
        except ValueError as exc:
            self._emit(StatusEvent(str(exc), 'validation_error'))
            return False
        if self.world_id is None:
            try:
                await self.bind_world()
            except Exception as exc:
                self._emit(StatusEvent(str(exc), 'error'))
                return False
        self.current_settings = settings
        self._emit(StatusEvent(f'Connecting to {settings.server} as {settings.slot}', 'connecting'))
        return await self._execute_connection(settings, already_announced=True)

    async def _execute_connection(self, settings: ConnectionSettings, *, already_announced: bool) -> bool:
        if not already_announced:
            self._emit(StatusEvent(f'Connecting to {settings.server} as {settings.slot}', 'connecting'))
        try:
            ready = await self._call(self.gates_ready, self.world_id)
            if not ready:
                self._emit(StatusEvent('Preparing game gates...', 'connecting'))
                await self._call(self.prepare_gates, settings, self.save_path, self.world_id)
        except Exception as exc:
            self.connected = False
            self._emit(StatusEvent('Gate preparation failed: ' + str(exc), 'error'))
            return False
        try:
            args = await self._call(self.make_client_args, settings, self.save_path, self.world_id)
        except Exception as exc:
            self.connected = False
            self._emit(StatusEvent('Client setup failed: ' + str(exc), 'error'))
            return False
        self.chat = _ControllerChat(self, self.renderer)
        loop = asyncio.get_running_loop()
        self.chat.start(loop)
        try:
            result = self.bridge_runner(args, self.chat)
            if inspect.isawaitable(result):
                bridge_task = asyncio.ensure_future(result)
                stop_task = asyncio.ensure_future(self._stop_event.wait())
                done, pending = await asyncio.wait(
                    {bridge_task, stop_task}, return_when=asyncio.FIRST_COMPLETED
                )
                for task in pending:
                    task.cancel()
                if pending:
                    await asyncio.gather(*pending, return_exceptions=True)
                if self._stop_event.is_set():
                    if not bridge_task.done():
                        bridge_task.cancel()
                    await asyncio.gather(bridge_task, return_exceptions=True)
                    self.connected = False
                    self._emit(StatusEvent('Client stopped', 'stopped'))
                    return True
                await bridge_task
        except Exception as exc:
            self.connected = False
            self._emit(StatusEvent('Connection failed: ' + str(exc), 'error'))
            return False
        self.connected = False
        return True

    async def _wait_for_request(self):
        request_task = asyncio.create_task(self._request_event.wait())
        stop_task = asyncio.create_task(self._stop_event.wait())
        try:
            done, pending = await asyncio.wait(
                {request_task, stop_task}, return_when=asyncio.FIRST_COMPLETED
            )
            for task in pending:
                task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
        finally:
            self._request_event.clear()

    async def _sleep_or_stop(self, delay: float):
        try:
            await asyncio.wait_for(self._stop_event.wait(), timeout=delay)
        except asyncio.TimeoutError:
            pass

    async def run(self):
        while not self._stopped:
            try:
                await self.bind_world()
            except Exception as exc:
                self._emit(StatusEvent(str(exc), 'error'))
                await self._sleep_or_stop(self.retry_delay)
                continue
            while not self._stopped:
                settings = None
                announced = False
                if self._pending_settings is not None:
                    settings = self._pending_settings
                    announced = self._pending_announced
                    self._pending_settings = None
                    self._pending_announced = False
                    self._require_request = False
                elif self.current_settings is not None and not self._require_request:
                    settings = self.current_settings
                else:
                    self._emit(StatusEvent('Enter Archipelago connection details', 'needs_connection'))
                    await self._wait_for_request()
                    if self._stopped:
                        return
                    continue
                if settings is None:
                    continue
                ok = await self._execute_connection(settings, already_announced=announced)
                if self._stopped:
                    return
                if not ok:
                    self._require_request = True
                    self.current_settings = None
                    continue
                self._emit(StatusEvent('Client stopped', 'stopped'))
                return
