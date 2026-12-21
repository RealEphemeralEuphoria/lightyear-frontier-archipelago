"""File mailbox shared by the hidden sidecar and the native in-game HUD."""
from __future__ import annotations

import os
import pathlib
import re
import stat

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

    @staticmethod
    def _secure_dir(path: pathlib.Path) -> None:
        path.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(path, stat.S_IRWXU)
        except OSError:
            pass

    @staticmethod
    def _write_private(path: pathlib.Path, text: str) -> None:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
        except OSError:
            pass
        with os.fdopen(fd, 'w', encoding='utf8') as handle:
            handle.write(text)

    def ensure(self) -> None:
        self._secure_dir(self.directory)
        self._secure_dir(self.requests_dir)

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
        self._write_private(temp, '\n'.join(lines) + '\n')
        temp.replace(self.state_path)

    def write_request(self, lines) -> pathlib.Path:
        """Write a request file. Used by stubs and tests; the Lua mod writes its own."""
        self.ensure()
        temp = self.requests_dir / 'request-stub.tmp'
        target = self.requests_dir / 'request-stub.txt'
        self._write_private(temp, '\n'.join(_safe(line) if isinstance(line, str) else '\t'.join(_safe(x) for x in line) for line in lines) + '\n')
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
