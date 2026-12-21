"""File mailbox shared by the hidden sidecar and the native in-game HUD."""
from __future__ import annotations

import pathlib
import re

from private_fs import secure_directory, write_private_text

ROOT = pathlib.Path(__file__).resolve().parents[1]
DEFAULT_UI_DIR = ROOT / 'data/runtime/ui'
REQUEST_NAME = re.compile(r'^request-[A-Za-z0-9_.-]+\.txt$')


def _safe(value) -> str:
    return str(value if value is not None else '').replace('\t', ' ').replace('\r', ' ').replace('\n', ' ')


class UIMailbox:
    def __init__(self, directory=DEFAULT_UI_DIR):
        self.directory = pathlib.Path(directory)
        self.state_path = self.directory / 'state.txt'
        self.requests_dir = self.directory / 'requests'

    def ensure(self) -> None:
        secure_directory(self.directory)
        secure_directory(self.requests_dir)

    def clear_requests(self) -> None:
        if not self.requests_dir.is_dir():
            return
        for path in self.requests_dir.iterdir():
            try:
                if path.is_file() or path.is_symlink():
                    path.unlink()
            except OSError:
                pass

    def publish(self, *, status_state: str = 'info', status_text: str = '', login: bool = False,
                default_server: str = '', default_slot: str = '',
                world_id: str = '', messages=(), message_seq: int = 0) -> None:
        self.ensure()
        lines = [
            'version\t1',
            'status_state\t' + _safe(status_state),
            'status_text\t' + _safe(status_text),
            'login\t' + ('1' if login else '0'),
            'default_server\t' + _safe(default_server),
            'default_slot\t' + _safe(default_slot),
            'world_id\t' + _safe(world_id),
            'message_seq\t' + str(int(message_seq)),
        ]
        for message in messages:
            lines.append('message\t' + _safe(message))
        temp = self.state_path.with_name(self.state_path.name + '.tmp')
        write_private_text(temp, '\n'.join(lines) + '\n')
        temp.replace(self.state_path)

    def write_request(self, lines) -> pathlib.Path:
        """Write a request file. Used by stubs and tests; the Lua mod writes its own."""
        self.ensure()
        temp = self.requests_dir / 'request-stub.tmp'
        target = self.requests_dir / 'request-stub.txt'
        write_private_text(temp, '\n'.join(_safe(line) if isinstance(line, str) else '\t'.join(_safe(x) for x in line) for line in lines) + '\n')
        temp.replace(target)
        return target

    def read_requests(self) -> list[tuple]:
        if not self.requests_dir.is_dir():
            return []
        results = []
        for path in sorted(self.requests_dir.iterdir()):
            if not path.is_file() or not REQUEST_NAME.match(path.name):
                continue
            try:
                text = path.read_text(encoding='utf8')
            except (OSError, UnicodeDecodeError, ValueError):
                continue
            finally:
                try:
                    path.unlink()
                except OSError:
                    pass
            for line in text.splitlines():
                fields = line.split('\t')
                if not fields:
                    continue
                if fields[0] == 'connect' and len(fields) >= 4:
                    results.append(('connect', fields[1], fields[2], fields[3]))
                elif fields[0] == 'say' and len(fields) >= 2:
                    results.append(('say', fields[1]))
        return results
