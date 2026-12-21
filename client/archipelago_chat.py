"""Archipelago chat helpers used by the Lightyear Frontier client.

The Archipelago server sends human-readable chat, item, hint, and goal
announcements as ``PrintJSON`` packets.  This module turns those packets into
terminal text, tracks the slot/item/location names needed to make them legible,
and provides a small non-blocking stdin reader for typing chat messages while
the game bridge is running.
"""
from __future__ import annotations

import asyncio
import json
import os
import pathlib
import re
import sys
import threading
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORLD_DATA = ROOT / 'worlds/lightyear_frontier'
GAME = 'Lightyear Frontier Prototype'
SAVE_DIR_ENV = 'LIGHTYEAR_SAVE_DIR'


def default_save_folder() -> pathlib.Path:
    """Return the player's save directory, honoring an explicit override."""
    override = os.environ.get(SAVE_DIR_ENV)
    if override:
        return pathlib.Path(override).expanduser()
    if sys.platform == 'win32':
        local = os.environ.get('LOCALAPPDATA')
        base = pathlib.Path(local).expanduser() if local else pathlib.Path.home() / 'AppData/Local'
        return base / 'FarMech' / 'Saved' / 'SaveGames'
    return (
        pathlib.Path.home()
        / '.steam/steam/steamapps/compatdata/1677110/pfx/drive_c/users/steamuser'
        / 'AppData/Local/FarMech/Saved/SaveGames'
    )


DEFAULT_SAVE_FOLDER = default_save_folder()
ANSI = {
    'reset': '\033[0m',
    'bold': '\033[1m',
    'underline': '\033[4m',
    'black': '\033[30m',
    'red': '\033[31m',
    'green': '\033[32m',
    'yellow': '\033[33m',
    'blue': '\033[34m',
    'magenta': '\033[35m',
    'cyan': '\033[36m',
    'white': '\033[37m',
    'slateblue': '\033[34m',
    'plum': '\033[35m',
    'salmon': '\033[31m',
    'orange': '\033[33m',
}
HINT_STATUS_COLORS = {
    0: 'red',
    10: 'cyan',
    20: 'salmon',
    30: 'green',
    40: 'plum',
}


def normalize_server_address(address: str) -> str:
    """Accept ``host``, ``host:38281``, or a full websocket URL."""
    value = (address or '').strip()
    if not value:
        raise ValueError('Server address is required')
    if '://' not in value:
        value = 'ws://' + value
    parts = urlsplit(value)
    scheme = parts.scheme.lower()
    if scheme in ('http', 'https'):
        scheme = 'ws' if scheme == 'http' else 'wss'
    if scheme not in ('ws', 'wss'):
        raise ValueError('Server address must use ws:// or wss://')
    hostname = parts.hostname
    if not hostname:
        raise ValueError('Server address is missing a host name')
    try:
        port = parts.port or 38281
    except ValueError as exc:
        raise ValueError('Server address has an invalid port') from exc
    if ':' in hostname and not hostname.startswith('['):
        hostname = f'[{hostname}]'
    netloc = f'{hostname}:{port}'
    if parts.username:
        credentials = parts.username
        if parts.password is not None:
            credentials += ':' + parts.password
        netloc = credentials + '@' + netloc
    return urlunsplit((scheme, netloc, parts.path, parts.query, ''))


def redact_server_address(address: str) -> str:
    """Return a display form with any embedded credentials removed."""
    value = str(address or '')
    try:
        normalized = normalize_server_address(value)
    except ValueError:
        return re.sub(r'(?<=//)[^/@\s]+@', '***@', value)
    parts = urlsplit(normalized)
    if parts.username is None and parts.password is None:
        return normalized
    hostname = parts.hostname or ''
    if ':' in hostname and not hostname.startswith('['):
        hostname = f'[{hostname}]'
    try:
        port = parts.port
    except ValueError:
        port = 38281
    netloc = f'***@{hostname}:{port or 38281}'
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, ''))


def load_game_names(game: str = GAME) -> tuple[dict[int, str], dict[int, str]]:
    """Load item and location names from this repository's world data."""
    item_names: dict[int, str] = {}
    location_names: dict[int, str] = {}
    for filename in ('constructs.json', 'upgrades.json', 'recipes.json', 'resources.json'):
        rows = json.loads((WORLD_DATA / filename).read_text(encoding='utf8'))
        for row in rows:
            item_names[int(row['item_id'])] = row['item_name']
    for filename in (
        'discoveries.json', 'deliveries.json', 'artifacts.json', 'quest_events.json',
        'regions.json', 'completed_quest_checks.json', 'research.json',
    ):
        rows = json.loads((WORLD_DATA / filename).read_text(encoding='utf8'))
        for row in rows:
            location_names[int(row['location_id'])] = row['location_name']
    return item_names, location_names


@dataclass
class ChatRenderer:
    """Render ``PrintJSON`` packets using the names advertised by the server."""

    color: bool = False
    own_slot: int | None = None
    own_team: int | None = None
    slot_names: dict[int, str] | None = None
    player_games: dict[int, str] | None = None
    item_names_by_game: dict[str, dict[int, str]] | None = None
    location_names_by_game: dict[str, dict[int, str]] | None = None

    def __post_init__(self):
        self.slot_names = dict(self.slot_names or {})
        self.slot_names.setdefault(0, 'Archipelago')
        self.player_games = dict(self.player_games or {})
        self.item_names_by_game = dict(self.item_names_by_game or {})
        self.location_names_by_game = dict(self.location_names_by_game or {})
        local_items, local_locations = load_game_names()
        self.item_names_by_game.setdefault(GAME, local_items)
        self.location_names_by_game.setdefault(GAME, local_locations)

    def _consume_players(self, package) -> None:
        for player in package or []:
            if isinstance(player, dict):
                team = player.get('team', self.own_team)
                slot = player.get('slot')
                name = player.get('alias') or player.get('name')
            elif isinstance(player, (list, tuple)):
                team = player[0] if len(player) > 0 else self.own_team
                slot = player[1] if len(player) > 1 else None
                name = player[2] if len(player) > 2 else None
            else:
                continue
            if slot is None or (self.own_team is not None and team != self.own_team):
                continue
            slot = int(slot)
            self.slot_names[slot] = str(name or f'Player {slot}')

    def update_connected(self, packet: dict) -> None:
        self.own_slot = packet.get('slot')
        self.own_team = packet.get('team')
        self.slot_names = {0: 'Archipelago'}
        self.player_games = {0: 'Archipelago'}
        self._consume_players(packet.get('players'))
        slot_info = packet.get('slot_info') or {}
        for raw_slot, info in slot_info.items():
            try:
                slot = int(raw_slot)
            except (TypeError, ValueError):
                continue
            if isinstance(info, dict):
                game = info.get('game')
                name = info.get('name')
            elif isinstance(info, (list, tuple)):
                game = info[1] if len(info) > 1 else None
                name = info[0] if len(info) > 0 else None
            else:
                game, name = None, None
            if game:
                self.player_games[slot] = str(game)
            if name and slot not in self.slot_names:
                self.slot_names[slot] = str(name)

    def update_room_update(self, packet: dict) -> None:
        if packet.get('players') is not None:
            self._consume_players(packet.get('players'))

    def update_data_package(self, data_package: dict) -> None:
        games = (data_package or {}).get('games') or {}
        for game, data in games.items():
            if not isinstance(data, dict):
                continue
            items = data.get('item_name_to_id') or {}
            locations = data.get('location_name_to_id') or {}
            self.item_names_by_game[str(game)] = {int(value): name for name, value in items.items()}
            self.location_names_by_game[str(game)] = {int(value): name for name, value in locations.items()}

    def player_name(self, slot: int) -> str:
        return self.slot_names.get(slot, f'Player {slot}')

    def item_name(self, item_id: int, player: int | None) -> str:
        game = self.player_games.get(player, GAME) if player is not None else GAME
        names = self.item_names_by_game.get(game) or {}
        if item_id in names:
            return names[item_id]
        names = self.item_names_by_game.get(GAME) or {}
        return names.get(item_id, f'Item {item_id}')

    def location_name(self, location_id: int, player: int | None) -> str:
        game = self.player_games.get(player, GAME) if player is not None else GAME
        names = self.location_names_by_game.get(game) or {}
        if location_id in names:
            return names[location_id]
        names = self.location_names_by_game.get(GAME) or {}
        return names.get(location_id, f'Location {location_id}')

    def _paint(self, text: str, color: str | None) -> str:
        if not self.color or not color:
            return text
        parts = [name for name in str(color).split(';') if name in ANSI]
        if not parts:
            return text
        return ''.join(ANSI[name] for name in parts) + text + ANSI['reset']

    def _render_part(self, part: dict) -> str:
        kind = part.get('type') or 'text'
        text = str(part.get('text', ''))
        color = None
        if kind == 'player_id':
            try:
                slot = int(text)
            except ValueError:
                return self._paint(text, 'yellow')
            color = 'magenta' if self.own_slot is not None and slot == self.own_slot else 'yellow'
            text = self.player_name(slot)
        elif kind == 'player_name':
            text = str(part.get('text') or part.get('name') or '')
            color = 'yellow'
        elif kind == 'item_id':
            try:
                item_id = int(text)
            except ValueError:
                item_id = None
            player = part.get('player')
            if item_id is not None:
                text = self.item_name(item_id, int(player) if player is not None else None)
            flags = int(part.get('flags') or 0)
            if flags & 0b001:
                color = 'plum'
            elif flags & 0b010:
                color = 'slateblue'
            elif flags & 0b100:
                color = 'salmon'
            else:
                color = 'cyan'
        elif kind == 'item_name':
            flags = int(part.get('flags') or 0)
            color = 'salmon' if flags & 0b100 else 'cyan'
        elif kind == 'location_id':
            try:
                location_id = int(text)
            except ValueError:
                location_id = None
            player = part.get('player')
            if location_id is not None:
                text = self.location_name(location_id, int(player) if player is not None else None)
            color = 'green'
        elif kind == 'location_name':
            color = 'green'
        elif kind == 'entrance_name':
            color = 'blue'
        elif kind == 'hint_status':
            status = part.get('hint_status')
            color = HINT_STATUS_COLORS.get(int(status), 'red') if isinstance(status, (int, str)) and str(status).isdigit() else 'red'
            text = str(part.get('text', ''))
        if part.get('color') and kind == 'color':
            color = str(part['color'])
        return self._paint(text, color)

    def render_packet(self, packet: dict) -> str | None:
        if packet.get('cmd') != 'PrintJSON':
            return None
        parts = packet.get('data')
        if isinstance(parts, list):
            text = ''.join(self._render_part(part) if isinstance(part, dict) else str(part) for part in parts)
        elif packet.get('text') is not None:
            text = str(packet['text'])
        else:
            return None
        return text if text != '' else None

    def players(self) -> list[str]:
        return [f'{slot}: {name}' for slot, name in sorted(self.slot_names.items()) if slot]

    def help_text(self) -> str:
        return '\n'.join((
            'Chat: type a message and press Enter. Server commands start with ! (for example !hint).',
            'Local commands: /help, /players, /status, /quit or /exit.',
        ))


class ChatInput:
    """Read terminal lines on a daemon thread and expose them to asyncio."""

    def __init__(self, *, stream=None):
        self.stream = stream if stream is not None else sys.stdin
        self.loop: asyncio.AbstractEventLoop | None = None
        self.queue: asyncio.Queue[str | None] | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self, loop: asyncio.AbstractEventLoop) -> 'ChatInput':
        self.loop = loop
        self.queue = asyncio.Queue()

        def reader():
            try:
                while not self._stop.is_set():
                    line = self.stream.readline()
                    if line == '' or line is None:
                        break
                    if self.loop is not None and self.queue is not None:
                        self.loop.call_soon_threadsafe(self.queue.put_nowait, line.rstrip('\r\n'))
            except (OSError, ValueError):
                pass
            finally:
                if self.loop is not None and self.queue is not None:
                    try:
                        self.loop.call_soon_threadsafe(self.queue.put_nowait, None)
                    except RuntimeError:
                        pass

        self._thread = threading.Thread(target=reader, name='lightyear-chat-input', daemon=True)
        self._thread.start()
        return self

    async def next_line(self) -> str | None:
        if self.queue is None:
            raise RuntimeError('Chat input is not started')
        return await self.queue.get()

    def close(self) -> None:
        self._stop.set()


class QueueInput:
    """Line input backed by a queue, used by the windowed overlay.

    ``push`` is safe to call from Tk callbacks or any other thread.
    """

    def __init__(self):
        self.loop: asyncio.AbstractEventLoop | None = None
        self.queue: asyncio.Queue[str | None] | None = None
        self._pending: list[str | None] = []
        self._closed = False

    def start(self, loop: asyncio.AbstractEventLoop) -> 'QueueInput':
        self.loop = loop
        self.queue = asyncio.Queue()
        for line in self._pending:
            self.queue.put_nowait(line)
        self._pending.clear()
        return self

    def push(self, line: str | None) -> None:
        if self._closed:
            return
        if self.queue is None or self.loop is None:
            self._pending.append(line)
            return
        try:
            self.loop.call_soon_threadsafe(self.queue.put_nowait, line)
        except RuntimeError:
            self._closed = True

    async def next_line(self) -> str | None:
        if self.queue is None:
            raise RuntimeError('Queue input is not started')
        return await self.queue.get()

    def close(self) -> None:
        self._closed = True
        if self.queue is not None and self.loop is not None:
            try:
                self.loop.call_soon_threadsafe(self.queue.put_nowait, None)
            except RuntimeError:
                pass


class ChatSession:
    """Bridge-facing state for terminal or overlay chat clients."""

    def __init__(self, *, color: bool | None = None, renderer: ChatRenderer | None = None, input_stream=None, input_source=None):
        if renderer is None:
            renderer = ChatRenderer(color=bool(color) if color is not None else sys.stdout.isatty())
        self.renderer = renderer
        self.input = input_source if input_source is not None else ChatInput(stream=input_stream)
        self.quit_requested = False
        self.connected = False
        self.status = 'starting'
        self.started = False

    def start(self, loop: asyncio.AbstractEventLoop) -> 'ChatSession':
        if not self.started:
            self.input.start(loop)
            self.started = True
        return self

    def close(self) -> None:
        self.input.close()

    def print(self, text: str | None) -> None:
        if text:
            print(text, flush=True)

    def set_status(self, text: str) -> None:
        self.status = text

    def handle_packet(self, packet: dict) -> None:
        command = packet.get('cmd')
        if command == 'Connected':
            self.renderer.update_connected(packet)
            self.connected = True
            own = self.renderer.own_slot
            name = self.renderer.player_name(own) if own is not None else 'player'
            self.set_status(f'Connected as {name}')
        elif command == 'RoomUpdate':
            self.renderer.update_room_update(packet)
        elif command == 'DataPackage':
            self.renderer.update_data_package(packet.get('data') or {})
        elif command == 'PrintJSON':
            self.print(self.renderer.render_packet(packet))
        elif command == 'ConnectionRefused':
            self.connected = False
            self.set_status('Connection refused')
        elif command == 'InvalidPacket':
            self.print(f"Server rejected packet: {packet.get('text') or packet.get('type')}")

    async def send_loop(self, send, close_connection):
        while True:
            line = await self.input.next_line()
            if line is None:
                return
            line = line.strip()
            if not line:
                continue
            if line in ('/quit', '/exit'):
                self.quit_requested = True
                self.print('Leaving Archipelago chat and client.')
                await close_connection()
                return
            if line == '/help':
                self.print(self.renderer.help_text())
                continue
            if line == '/players':
                players = self.renderer.players()
                self.print('Players:\n' + ('\n'.join(players) if players else 'No connected players yet.'))
                continue
            if line == '/status':
                self.print(f'Client status: {self.status}')
                continue
            if line.startswith('/'):
                self.print("Unknown local command. Type /help for a list. Server commands start with !.")
                continue
            await send({'cmd': 'Say', 'text': line})


def read_profile(path: pathlib.Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding='utf8'))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def write_profile(path: pathlib.Path, profile: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    safe = {key: profile[key] for key in ('server', 'slot', 'save', 'checkpoint_seconds', 'manual_save') if key in profile}
    temp = path.with_name(path.name + '.new')
    temp.write_text(json.dumps(safe, indent=2, ensure_ascii=False) + '\n', encoding='utf8')
    temp.replace(path)


def find_saves(folder: pathlib.Path | None = None) -> list[pathlib.Path]:
    folder = folder or default_save_folder()
    try:
        saves = [path for path in folder.glob('World_*.sav') if path.is_file()]
    except OSError:
        return []
    return sorted(saves, key=lambda path: path.stat().st_mtime, reverse=True)
