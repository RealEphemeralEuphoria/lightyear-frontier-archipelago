"""Owner-only helpers for local settings and mailbox files."""
from __future__ import annotations

import os
import pathlib
import stat
import subprocess
import sys
import tempfile

_WINDOWS_SECURED: set[str] = set()


def _windows_acl(path: pathlib.Path, *, directory: bool) -> bool:
    user = os.environ.get('USERNAME') or os.environ.get('USER')
    if not user:
        return False
    grant = f'{user}:(OI)(CI)F' if directory else f'{user}:F'
    commands = (
        ['icacls', str(path), '/reset'],
        ['icacls', str(path), '/inheritance:r', '/grant:r', grant],
    )
    no_window = getattr(subprocess, 'CREATE_NO_WINDOW', 0x08000000)
    for command in commands:
        try:
            result = subprocess.run(
                command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=5, check=False, creationflags=no_window,
            )
        except (OSError, subprocess.SubprocessError):
            return False
        if result is None or result.returncode != 0:
            return False
    return True


def secure_directory(path: pathlib.Path) -> pathlib.Path:
    path = pathlib.Path(path)
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform == 'win32':
        key = str(path.resolve())
        if key not in _WINDOWS_SECURED:
            if not _windows_acl(path, directory=True):
                raise PermissionError('Could not establish a private ACL for ' + str(path))
            _WINDOWS_SECURED.add(key)
    else:
        try:
            os.chmod(path, stat.S_IRWXU)
        except OSError as exc:
            raise PermissionError('Could not restrict permissions for ' + str(path)) from exc
    return path


def secure_file(path: pathlib.Path) -> pathlib.Path:
    path = pathlib.Path(path)
    if sys.platform == 'win32':
        # Files in a verified private directory inherit its ACL. Do not spawn
        # icacls per file; callers replace files atomically inside that directory.
        secure_directory(path.parent)
    else:
        try:
            os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
        except OSError as exc:
            raise PermissionError('Could not restrict permissions for ' + str(path)) from exc
    return path


def write_private_text(path: pathlib.Path, text: str, *, encoding: str = 'utf8') -> pathlib.Path:
    """Create/replace a file with owner-only permissions before content is written."""
    path = pathlib.Path(path)
    secure_directory(path.parent)
    if sys.platform == 'win32':
        # Create a fresh temp file inside the already-verified private directory
        # so it inherits the protected ACL, then atomically replace the target.
        fd, temporary = tempfile.mkstemp(prefix=path.name + '.', dir=path.parent)
        temp_path = pathlib.Path(temporary)
        try:
            with os.fdopen(fd, 'w', encoding=encoding, newline='') as handle:
                handle.write(text)
            os.replace(temp_path, path)
        except Exception:
            temp_path.unlink(missing_ok=True)
            raise
        return path
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
    fd = os.open(path, flags, 0o600)
    try:
        with os.fdopen(fd, 'w', encoding=encoding, newline='') as handle:
            fd = -1
            handle.write(text)
    finally:
        if fd >= 0:
            os.close(fd)
    secure_file(path)
    return path
