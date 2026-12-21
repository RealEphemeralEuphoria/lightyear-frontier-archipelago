"""Owner-only helpers for local settings and mailbox files."""
from __future__ import annotations

import os
import pathlib
import stat
import subprocess
import sys

_WINDOWS_SECURED: set[str] = set()


def _windows_acl(path: pathlib.Path, *, directory: bool) -> None:
    user = os.environ.get('USERNAME') or os.environ.get('USER')
    if not user:
        return
    grant = f'{user}:(OI)(CI)F' if directory else f'{user}:F'
    try:
        subprocess.run(
            ['icacls', str(path), '/inheritance:r', '/grant:r', grant],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        pass


def secure_directory(path: pathlib.Path) -> pathlib.Path:
    path = pathlib.Path(path)
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform == 'win32':
        key = str(path.resolve())
        if key not in _WINDOWS_SECURED:
            _windows_acl(path, directory=True)
            _WINDOWS_SECURED.add(key)
    else:
        try:
            os.chmod(path, stat.S_IRWXU)
        except OSError:
            pass
    return path


def secure_file(path: pathlib.Path) -> pathlib.Path:
    path = pathlib.Path(path)
    if sys.platform == 'win32':
        secure_directory(path.parent)
        _windows_acl(path, directory=False)
    else:
        try:
            os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
        except OSError:
            pass
    return path


def write_private_text(path: pathlib.Path, text: str, *, encoding: str = 'utf8') -> pathlib.Path:
    """Create/replace a file with owner-only permissions before content is written."""
    path = pathlib.Path(path)
    secure_directory(path.parent)
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    fd = os.open(path, flags, 0o600)
    try:
        if sys.platform == 'win32':
            # The parent directory ACL already restricts new children; apply a
            # direct ACL before writing in case it was created elsewhere.
            _windows_acl(path, directory=False)
        with os.fdopen(fd, 'w', encoding=encoding, newline='') as handle:
            fd = -1
            handle.write(text)
    finally:
        if fd >= 0:
            os.close(fd)
    if sys.platform != 'win32':
        secure_file(path)
    return path
