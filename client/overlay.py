"""Always-on-top chat and connection overlay pinned over Lightyear Frontier.

UE4SS's Lua API does not expose ImGui rendering in this UE4SS build, so the
overlay is a small borderless, always-on-top window positioned over the game's
X11/XWayland window. It shows connection status, Archipelago chat/events, and
a single text input. Click the overlay to type; press Escape to return keyboard
focus to the game.
"""
from __future__ import annotations

import asyncio
import os
import pathlib
import queue
import re
import subprocess
import threading
import time

from archipelago_chat import ChatRenderer, ChatSession, QueueInput

WINDOW_WIDTH = 430
WINDOW_HEIGHT = 330
WINDOW_MARGIN = 20
STATUS_COLORS = {
    'info': '#9fb3c8',
    'connecting': '#f0b429',
    'connected': '#48bb78',
    'error': '#f56565',
}
LOG_LIMIT = 400


def parse_xdotool_geometry(text: str) -> tuple[int, int, int, int] | None:
    values = {}
    for line in text.splitlines():
        if '=' in line:
            key, value = line.split('=', 1)
            values[key.strip()] = value.strip()
    try:
        return (int(values['X']), int(values['Y']), int(values['WIDTH']), int(values['HEIGHT']))
    except (KeyError, ValueError):
        return None


def parse_wmctrl_window(text: str) -> tuple[str, tuple[int, int, int, int]] | None:
    """Parse one ``wmctrl -lG`` row into (title, (x, y, w, h))."""
    parts = text.split(None, 7)
    if len(parts) < 8:
        return None
    try:
        x, y, width, height = (int(parts[2]), int(parts[3]), int(parts[4]), int(parts[5]))
    except ValueError:
        return None
    return (parts[7], (x, y, width, height))


def parse_xrandr_screens(text: str) -> list[tuple[int, int, int, int]]:
    screens = []
    pattern = re.compile(r'^\S+\s+connected\s+(\d+)x(\d+)\+(-?\d+)\+(-?\d+)')
    for line in text.splitlines():
        match = pattern.search(line)
        if match:
            width, height, x, y = map(int, match.groups())
            screens.append((x, y, width, height))
    return screens


def overlay_position(screen_box: tuple[int, int, int, int], size: tuple[int, int] = (WINDOW_WIDTH, WINDOW_HEIGHT), margin: int = WINDOW_MARGIN) -> tuple[int, int]:
    """Return top-right coordinates inside ``screen_box``: (x, y, w, h)."""
    sx, sy, sw, sh = screen_box
    width = min(size[0], max(240, sw - margin * 2))
    x = sx + sw - width - margin
    y = sy + margin
    return max(sx, x), max(sy, y)


def _run(args: list[str], timeout: float = 1.0) -> str | None:
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout if result.returncode == 0 else None


def find_game_window() -> tuple[str, tuple[int, int, int, int]] | None:
    """Locate the Proton/Lightyear Frontier window on the current display."""
    if not os.environ.get('DISPLAY'):
        return None
    for pattern in ('Lightyear Frontier', 'FarMech'):
        out = _run(['xdotool', 'search', '--onlyvisible', '--name', pattern])
        if out:
            for window_id in reversed(out.split()):
                geometry = _run(['xdotool', 'getwindowgeometry', '--shell', window_id])
                if geometry:
                    parsed = parse_xdotool_geometry(geometry)
                    if parsed and parsed[2] >= 320 and parsed[3] >= 240:
                        return window_id, parsed
    out = _run(['wmctrl', '-lG'])
    if out:
        for line in out.splitlines():
            parsed = parse_wmctrl_window(line)
            if not parsed:
                continue
            title, box = parsed
            if ('lightyear frontier' in title.lower() or 'farmech' in title.lower()) and box[2] >= 320 and box[3] >= 240:
                return None, box
    return None


def primary_screen_box() -> tuple[int, int, int, int] | None:
    out = _run(['xrandr', '--current'])
    if out:
        screens = parse_xrandr_screens(out)
        if screens:
            return screens[0]
    return None


def display_available() -> bool:
    return bool(os.environ.get('DISPLAY'))


def launch_game() -> bool:
    """Ask Steam to start Lightyear Frontier (app id 1677110)."""
    try:
        subprocess.Popen(['steam', '-applaunch', '1677110'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return False
    return True


class OverlayWindow:
    """Thread-safe Tk chat/status overlay."""

    def __init__(self, *, on_send=None, on_close=None, width: int = WINDOW_WIDTH, height: int = WINDOW_HEIGHT, alpha: float = 0.90):
        import tkinter as tk

        self.tk = tk
        self.on_send = on_send
        self.on_close = on_close
        self.width = width
        self.height = height
        self.manual_position = False
        self.closed = False
        self._events: queue.Queue = queue.Queue()
        self._game_window_id: str | None = None
        self._drag_offset: tuple[int, int] | None = None

        self.root = tk.Tk()
        self.root.title('Lightyear Frontier Archipelago')
        self.root.overrideredirect(True)
        try:
            self.root.attributes('-topmost', True)
        except tk.TclError:
            pass
        try:
            self.root.attributes('-alpha', alpha)
        except tk.TclError:
            pass
        self.root.configure(bg='#0d1117')
        self.root.protocol('WM_DELETE_WINDOW', self.close)

        self.frame = tk.Frame(self.root, bg='#0d1117', highlightbackground='#2b6cb0', highlightthickness=1)
        self.frame.pack(fill='both', expand=True)

        header = tk.Frame(self.frame, bg='#161b22', cursor='fleur')
        header.pack(fill='x')
        self.status_label = tk.Label(
            header, text='Starting client...', bg='#161b22', fg=STATUS_COLORS['connecting'],
            anchor='w', padx=10, pady=6, font=('TkDefaultFont', 9, 'bold'),
        )
        self.status_label.pack(side='left', fill='x', expand=True)
        close_button = tk.Label(header, text='×', bg='#161b22', fg='#9fb3c8', padx=10, pady=4, cursor='hand2')
        close_button.pack(side='right')
        close_button.bind('<Button-1>', lambda _event: self.close())
        header.bind('<ButtonPress-1>', self._drag_start)
        header.bind('<B1-Motion>', self._drag_move)

        self.log = tk.Text(
            self.frame, bg='#0d1117', fg='#e6edf3', insertbackground='#e6edf3',
            borderwidth=0, highlightthickness=0, wrap='word', state='disabled',
            padx=10, pady=8, height=12, font=('TkFixedFont', 9), cursor='xterm',
        )
        self.log.pack(fill='both', expand=True)
        self.log.bind('<Button-1>', lambda _event: self.entry.focus_set())

        input_frame = tk.Frame(self.frame, bg='#161b22')
        input_frame.pack(fill='x', side='bottom')
        self.entry = tk.Entry(
            input_frame, bg='#0d1117', fg='#e6edf3', insertbackground='#e6edf3', relief='flat',
            highlightthickness=1, highlightbackground='#30363d', highlightcolor='#2b6cb0',
            font=('TkDefaultFont', 10),
        )
        self.entry.pack(side='left', fill='x', expand=True, padx=(8, 4), pady=6)
        self.entry.bind('<Return>', self._submit)
        self.entry.bind('<Escape>', lambda _event: self.release_focus())
        hint = tk.Label(input_frame, text='Enter to send', bg='#161b22', fg='#6e7681', padx=8)
        hint.pack(side='right')

        self._apply_geometry()
        self.root.after(50, self._drain)
        self.root.after(1000, self._reposition)

    def _apply_geometry(self) -> None:
        found = find_game_window()
        if found:
            self._game_window_id, box = found
        else:
            box = primary_screen_box()
        if box is None:
            box = (0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight())
        if not self.manual_position:
            x, y = overlay_position(box, (self.width, self.height))
            self.root.geometry(f'{self.width}x{self.height}+{x}+{y}')

    def _reposition(self) -> None:
        if self.closed:
            return
        try:
            self._apply_geometry()
        finally:
            if not self.closed:
                self.root.after(2000, self._reposition)

    def _drag_start(self, event) -> None:
        self._drag_offset = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())

    def _drag_move(self, event) -> None:
        if self._drag_offset is None:
            return
        self.manual_position = True
        x = event.x_root - self._drag_offset[0]
        y = event.y_root - self._drag_offset[1]
        self.root.geometry(f'{self.width}x{self.height}+{x}+{y}')

    def _submit(self, _event=None):
        text = self.entry.get().strip()
        if not text:
            return 'break'
        self.entry.delete(0, 'end')
        if self.on_send is not None:
            try:
                self.on_send(text)
            except Exception as exc:
                self.append_log(f'Chat error: {exc}')
        return 'break'

    def append_log(self, text: str | None) -> None:
        if text:
            self._events.put(('log', text))

    def set_status(self, text: str, state: str = 'info') -> None:
        self._events.put(('status', text, state))

    def request_close(self) -> None:
        self._events.put(('close',))

    def _drain(self) -> None:
        if self.closed:
            return
        try:
            while True:
                event = self._events.get_nowait()
                kind = event[0]
                if kind == 'log':
                    self._append_now(event[1])
                elif kind == 'status':
                    text, state = event[1], event[2]
                    self.status_label.configure(text=text, fg=STATUS_COLORS.get(state, STATUS_COLORS['info']))
                elif kind == 'close':
                    self.close()
                    return
        except queue.Empty:
            pass
        if not self.closed:
            self.root.after(50, self._drain)

    def _append_now(self, text: str) -> None:
        self.log.configure(state='normal')
        self.log.insert('end', text.rstrip('\n') + '\n')
        line_count = int(self.log.index('end-1c').split('.')[0])
        if line_count > LOG_LIMIT:
            self.log.delete('1.0', f'{line_count - LOG_LIMIT}.0')
        self.log.see('end')
        self.log.configure(state='disabled')

    def release_focus(self) -> None:
        """Return keyboard focus to the game window when Escape is pressed."""
        if self._game_window_id:
            _run(['xdotool', 'windowfocus', self._game_window_id])
        else:
            self.root.focus_set()

    def start(self) -> None:
        self.root.mainloop()

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        try:
            self.root.destroy()
        except Exception:
            pass
        if self.on_close is not None:
            try:
                self.on_close()
            except Exception:
                pass


class OverlayChatSession(ChatSession):
    """ChatSession adapter that renders into an OverlayWindow."""

    def __init__(self, overlay: OverlayWindow):
        input_source = QueueInput()
        super().__init__(renderer=ChatRenderer(color=False), input_source=input_source)
        self.overlay = overlay
        self.queue_input = input_source
        overlay.on_send = self.queue_input.push
        overlay.on_close = self._on_overlay_close
        self._closed_by_user = False

    def _on_overlay_close(self) -> None:
        self._closed_by_user = True
        self.quit_requested = True
        self.queue_input.push(None)

    def start(self, loop) -> 'OverlayChatSession':
        super().start(loop)
        self.overlay.set_status('Waiting for game...', 'connecting')
        return self

    def close(self) -> None:
        super().close()
        if not self._closed_by_user:
            self.overlay.set_status('Client stopped', 'error')

    def print(self, text: str | None) -> None:
        self.overlay.append_log(text)

    def set_status(self, text: str) -> None:
        self.status = text
        state = 'info'
        lower = text.lower()
        if 'connected as' in lower:
            state = 'connected'
        elif 'refused' in lower or 'error' in lower or 'stopped' in lower:
            state = 'error'
        elif 'waiting' in lower or 'reconnect' in lower or 'starting' in lower or 'connecting' in lower:
            state = 'connecting'
        self.overlay.set_status(text, state)

    async def send_loop(self, send, close_connection):
        await super().send_loop(send, close_connection)
        if self.quit_requested:
            self.overlay.request_close()


def run_with_overlay(client, run_coroutine) -> None:
    """Run the bridge in a daemon thread with the Tk overlay on the main thread."""
    overlay = OverlayWindow()
    session = OverlayChatSession(overlay)

    def worker():
        try:
            asyncio.run(run_coroutine(client, chat=session))
        except Exception as exc:
            session.set_status('Client error: ' + str(exc))
            session.print('Client stopped: ' + str(exc))

    threading.Thread(target=worker, name='lightyear-bridge', daemon=True).start()
    overlay.start()
