"""Headless Archipelago sidecar session core for Lightyear Frontier.

This module owns connection settings, loaded-world to save matching, gate
preparation, bridge lifecycle, and toolkit-free status/chat events. The hidden
sidecar and HUD bridge drive this core; it does not import a UI toolkit.
"""
from __future__ import annotations

import asyncio
import hashlib
import inspect
import json
import os
import pathlib
import types
from dataclasses import dataclass, field

from archipelago_chat import ChatRenderer, ChatSession, QueueInput, find_saves, normalize_server_address, redact_server_address
from grant_dispatch import WorldMismatch
from private_fs import secure_directory, secure_file, write_private_text
from saved_state import read_state

ROOT = pathlib.Path(__file__).resolve().parents[1]
RUNTIME = ROOT / 'data/runtime'


class SidecarError(RuntimeError):
    pass


class SaveMatchError(SidecarError):
    pass


class GateConfigurationError(SidecarError):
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
        secure_directory(self.path.parent)
        temp = self.path.with_name(self.path.name + '.new')
        write_private_text(temp, json.dumps(data, indent=2, ensure_ascii=False) + '\n')
        os.replace(temp, self.path)
        secure_file(self.path)


@dataclass(frozen=True)
class StatusEvent:
    text: str
    state: str


@dataclass(frozen=True)
class ChatEvent:
    text: str


def _gate_file_valid(path: pathlib.Path, world_id: str, slot: str | None, server: str | None) -> bool:
    try:
        raw = path.read_bytes()
        lines = raw.decode('utf8').splitlines()
    except (OSError, UnicodeDecodeError):
        return False
    if f'world\t{world_id}' not in lines:
        return False
    meta_path = path.with_name(path.name + '.meta.json')
    try:
        meta = json.loads(meta_path.read_text(encoding='utf8'))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return False
    if not isinstance(meta, dict) or meta.get('world') != world_id:
        return False
    if not isinstance(meta.get('file_sha256'), str) or meta['file_sha256'] != hashlib.sha256(raw).hexdigest():
        return False
    if slot is not None and str(meta.get('slot', '')).casefold() != str(slot).casefold():
        return False
    if server is not None:
        try:
            expected = redact_server_address(normalize_server_address(server))
        except ValueError:
            return False
        if meta.get('server') != expected:
            return False
    return True


def gates_ready_for_world(world_id: str, *, runtime_root=RUNTIME, slot: str | None = None, server: str | None = None) -> bool:
    """Return True when existing gates match the world, slot, server, and file metadata."""
    if not isinstance(world_id, str) or not world_id:
        return False
    runtime_root = pathlib.Path(runtime_root)
    construct = runtime_root / 'construct-bridge' / 'gate.tsv'
    if not _gate_file_valid(construct, world_id, slot, server):
        return False
    for name in ('upgrade-bridge', 'recipe-bridge', 'resource-bridge'):
        directory = runtime_root / name
        path = directory / 'gate.tsv'
        meta_path = path.with_name(path.name + '.meta.json')
        if path.is_file():
            if not _gate_file_valid(path, world_id, slot, server):
                return False
        elif meta_path.exists():
            return False
        # Disabled optional bridges must not leave stale gate files behind.
        if name in ('upgrade-bridge', 'recipe-bridge') and path.exists():
            if not path.is_file():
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

    def __init__(self, controller: 'SidecarController', renderer: ChatRenderer, settings: ConnectionSettings | None = None, connected_event=None):
        input_source = QueueInput()
        super().__init__(renderer=renderer, input_source=input_source)
        self.controller = controller
        self.queue_input = input_source
        self.settings = settings
        self.connected_event = connected_event

    def print(self, text: str | None) -> None:
        if text:
            self.controller._emit(ChatEvent(str(text)))

    def set_status(self, text: str) -> None:
        self.status = text
        state = _state_for_status(text)
        self.controller.connected = state == 'connected'
        if state == 'connected':
            self.controller._save_connected_settings(self.settings)
            if self.connected_event is not None:
                self.connected_event.set()
        self.controller._emit(StatusEvent(str(text), state))


async def _default_prepare_gates(settings: ConnectionSettings, save_path: pathlib.Path, world_id: str):
    from setup_gate import prepare_gates
    return await prepare_gates(settings.server, settings.slot, save_path, password=settings.password)


def _default_make_client_args(settings: ConnectionSettings, save_path: pathlib.Path, world_id: str):
    if not settings.server or not settings.slot:
        raise ValueError('Server and slot are required')
    if settings.checkpoint_seconds < 0:
        raise ValueError('Checkpoint interval must be nonnegative')
    save = pathlib.Path(save_path).resolve()
    state = read_state(save)
    runtime = ROOT / 'data/runtime'
    key = hashlib.sha256((settings.server + '\0' + settings.slot + '\0' + state.world_id).encode('utf8')).hexdigest()[:24]
    journal = (runtime / 'journals' / ('session-' + key + '.sqlite')).resolve()
    if not journal.is_relative_to(ROOT):
        raise ValueError('Journal must be inside the project')
    journal.parent.mkdir(parents=True, exist_ok=True)
    return types.SimpleNamespace(
        server=settings.server, slot=settings.slot, save=str(save), journal=str(journal),
        identity_dir=str(runtime / 'identity'), correlated_dir=str(runtime / 'construct-bridge'),
        upgrade_dir=str(runtime / 'upgrade-bridge'), recipe_dir=str(runtime / 'recipe-bridge'),
        resource_dir=str(runtime / 'resource-bridge'),
        quest_events=str(runtime / 'quest-completions.tsv'),
        research_events=str(runtime / 'research-events.tsv'),
        save_bridge_dir=str(runtime / 'save-test'),
        auto_save=not settings.manual_save, checkpoint_seconds=settings.checkpoint_seconds,
        password=settings.password,
    )


async def _default_bridge_runner(args, chat):
    from prototype_bridge import run
    return await run(args, chat=chat)


class SidecarController:
    """Toolkit-free client lifecycle core used by the hidden sidecar."""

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
        attempt_timeout: float = 15.0,
        world_poll_interval: float = 0.5,
    ):
        self.settings_store = settings_store
        self.identity = identity
        self.save_paths = save_paths if save_paths is not None else find_saves
        self.read_save = read_save
        self.gates_ready = gates_ready
        self._custom_gates_ready = gates_ready is not None
        self.prepare_gates = prepare_gates if prepare_gates is not None else _default_prepare_gates
        self.make_client_args = make_client_args if make_client_args is not None else _default_make_client_args
        self.bridge_runner = bridge_runner if bridge_runner is not None else _default_bridge_runner
        self.emit = emit
        self.sleep = sleep
        self.renderer = renderer or ChatRenderer()
        self.retry_delay = retry_delay
        self.attempt_timeout = attempt_timeout
        self.world_poll_interval = world_poll_interval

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
        previous = self.world_id
        if previous is not None and live != previous:
            self._pending_settings = None
            self._pending_announced = False
            self._require_request = False
            self.current_settings = None
            self.save_path = None
            self._request_event.clear()
            try:
                self.chat.close()
            except Exception:
                pass
            self._emit(StatusEvent('Loading game world...', 'world_changed'))
        self.world_id = live
        paths = await self._call(self.save_paths)
        matched = find_matching_save(live, paths, read_save=self.read_save)
        self.save_path = matched
        self.current_settings = self.settings_store.load(live)
        return live, matched, self.current_settings

    def _effective_password(self, server, slot, password):
        if password:
            return password
        if not self.world_id:
            return password
        try:
            saved = self.settings_store.load(self.world_id)
        except ValueError:
            return password
        if not saved or not saved.password:
            return password
        try:
            normalized = normalize_server_address(server)
        except ValueError:
            return password
        if normalized == saved.server and isinstance(slot, str) and slot.strip() == saved.slot:
            return saved.password
        return password

    def request_connection(self, server, slot, password=None, *, checkpoint_seconds=30, manual_save=False) -> bool:
        try:
            settings = ConnectionSettings.from_values(
                server, slot, self._effective_password(server, slot, password),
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
        self._emit(StatusEvent(f'Connecting to {redact_server_address(settings.server)} as {settings.slot}', 'connecting'))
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

    def _save_connected_settings(self, settings: ConnectionSettings | None = None) -> None:
        settings = settings or self.current_settings
        if not self.world_id or settings is None:
            return
        try:
            self.settings_store.save(self.world_id, settings)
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
                    server_or_settings, slot, self._effective_password(server_or_settings, slot, password),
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
        self._emit(StatusEvent(f'Connecting to {redact_server_address(settings.server)} as {settings.slot}', 'connecting'))
        outcome = await self._execute_connection(settings, already_announced=True)
        return outcome in ('finished', 'stopped', 'replaced')

    async def _gates_ready(self, settings: ConnectionSettings) -> bool:
        if self._custom_gates_ready:
            try:
                return await self._call(self.gates_ready, settings, self.world_id)
            except TypeError:
                return await self._call(self.gates_ready, self.world_id)
        return gates_ready_for_world(self.world_id, slot=settings.slot, server=settings.server)

    @staticmethod
    def _close_chat(chat) -> None:
        if chat is None:
            return
        try:
            chat.close()
        except Exception:
            pass

    async def _execute_connection(self, settings: ConnectionSettings, *, already_announced: bool, allow_regate: bool = True, force_prepare: bool = False) -> str:
        display_server = redact_server_address(settings.server)
        if not already_announced:
            self._emit(StatusEvent(f'Connecting to {display_server} as {settings.slot}', 'connecting'))
        loop = asyncio.get_running_loop()
        connected_event = asyncio.Event()
        chat_ref = {'chat': None}
        self._request_event.clear()

        async def attempt_worker() -> None:
            live = await self._call(self.identity)
            if live != self.world_id:
                raise WorldMismatch('Loaded world changed before connecting')
            ready = False if force_prepare else await self._gates_ready(settings)
            if not ready:
                self._emit(StatusEvent('Preparing game gates...', 'connecting'))
                await self._call(self.prepare_gates, settings, self.save_path, self.world_id)
                live = await self._call(self.identity)
                if live != self.world_id:
                    raise WorldMismatch('Loaded world changed during gate preparation')
            args = await self._call(self.make_client_args, settings, self.save_path, self.world_id)
            chat = _ControllerChat(self, self.renderer, settings, connected_event)
            chat_ref['chat'] = chat
            self.chat = chat
            chat.start(loop)
            result = self.bridge_runner(args, chat)
            if inspect.isawaitable(result):
                await result

        attempt_task = asyncio.ensure_future(attempt_worker())
        stop_task = asyncio.ensure_future(self._stop_event.wait())
        request_task = asyncio.ensure_future(self._request_event.wait())
        timeout_task = asyncio.ensure_future(asyncio.sleep(self.attempt_timeout))
        wait_set = {attempt_task, stop_task, request_task, timeout_task}

        async def cancel_attempt() -> None:
            for task in (timeout_task, request_task, stop_task):
                if not task.done():
                    task.cancel()
            if not attempt_task.done():
                attempt_task.cancel()
            await asyncio.gather(attempt_task, timeout_task, request_task, stop_task, return_exceptions=True)

        try:
            while True:
                done, pending = await asyncio.wait(wait_set, return_when=asyncio.FIRST_COMPLETED)
                if self._stop_event.is_set():
                    self.connected = False
                    await cancel_attempt()
                    self._close_chat(chat_ref['chat'])
                    self._emit(StatusEvent('Client stopped', 'stopped'))
                    return 'stopped'
                if request_task in done and self._pending_settings is not None:
                    self.connected = False
                    await cancel_attempt()
                    self._request_event.clear()
                    self._close_chat(chat_ref['chat'])
                    return 'replaced'
                if timeout_task in done and not connected_event.is_set():
                    self.connected = False
                    await cancel_attempt()
                    self._close_chat(chat_ref['chat'])
                    self._emit(StatusEvent('Connection failed: Timed out connecting to ' + display_server, 'error'))
                    return 'failed'
                if attempt_task in done:
                    await attempt_task
                    self.connected = False
                    self._close_chat(chat_ref['chat'])
                    return 'finished'
                if connected_event.is_set() and not timeout_task.done():
                    timeout_task.cancel()
                    await asyncio.gather(timeout_task, return_exceptions=True)
                    wait_set.discard(timeout_task)
                    continue
                if request_task in done:
                    self._request_event.clear()
                    request_task = asyncio.ensure_future(self._request_event.wait())
                    wait_set.add(request_task)
                    continue
                if timeout_task in done:
                    wait_set.discard(timeout_task)
                    continue
                # A pending task completed but was already handled; keep waiting.
                if not wait_set:
                    self.connected = False
                    self._close_chat(chat_ref['chat'])
                    return 'failed'
        except WorldMismatch:
            self.connected = False
            await cancel_attempt()
            self._close_chat(chat_ref['chat'])
            return 'rebind'
        except GateConfigurationError as exc:
            self.connected = False
            await cancel_attempt()
            self._close_chat(chat_ref['chat'])
            if allow_regate:
                return await self._execute_connection(settings, already_announced=True, allow_regate=False, force_prepare=True)
            message = str(exc).replace(settings.server, display_server)
            self._emit(StatusEvent('Connection failed: ' + message, 'error'))
            return 'failed'
        except Exception as exc:
            self.connected = False
            await cancel_attempt()
            self._close_chat(chat_ref['chat'])
            message = str(exc).replace(settings.server, display_server)
            self._emit(StatusEvent('Connection failed: ' + message, 'error'))
            return 'failed'

    async def _wait_for_request(self):
        while not self._stopped:
            request_task = asyncio.create_task(self._request_event.wait())
            stop_task = asyncio.create_task(self._stop_event.wait())
            try:
                done, pending = await asyncio.wait(
                    {request_task, stop_task}, timeout=self.world_poll_interval,
                    return_when=asyncio.FIRST_COMPLETED,
                )
            finally:
                for task in (request_task, stop_task):
                    if not task.done():
                        task.cancel()
                await asyncio.gather(request_task, stop_task, return_exceptions=True)
            if self._stop_event.is_set():
                return 'stopped'
            if request_task in done:
                self._request_event.clear()
                return 'request'
            try:
                live = await self._call(self.identity)
            except Exception:
                continue
            if live != self.world_id:
                return 'world_changed'
        return 'stopped'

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
                    wait_result = await self._wait_for_request()
                    if self._stopped:
                        return
                    if wait_result == 'world_changed':
                        break
                    continue
                if settings is None:
                    continue
                outcome = await self._execute_connection(settings, already_announced=announced)
                if self._stopped:
                    return
                if outcome == 'rebind':
                    break
                if outcome == 'replaced':
                    continue
                if outcome != 'finished':
                    self._require_request = True
                    self.current_settings = None
                    continue
                self._emit(StatusEvent('Client stopped', 'stopped'))
                return
