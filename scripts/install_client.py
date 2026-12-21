#!/usr/bin/env python3
"""One-time cross-platform installer for the Lightyear Frontier AP client.

It installs and enables the UE4SS mods, the hidden sidecar launcher, and the
in-game HUD panel. It needs no server, slot, or save arguments.
"""
from __future__ import annotations

import argparse
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from install_experimental_bridge import DEFAULT_GAME, infer_options, install, undo  # noqa: E402


def venv_python(root: pathlib.Path) -> pathlib.Path:
    if sys.platform == 'win32':
        return root / '.venv/Scripts/python.exe'
    return root / '.venv/bin/python'


def ensure_environment(root: pathlib.Path = ROOT) -> pathlib.Path:
    python = venv_python(root)
    if not python.is_file():
        print('Creating the local Python environment...', flush=True)
        subprocess.run([sys.executable, '-m', 'venv', str(root / '.venv')], check=True)
    check = subprocess.run(
        [str(python), '-c', 'import websockets'],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    if check.returncode:
        print('Installing the client dependency...', flush=True)
        subprocess.run([str(python), '-m', 'pip', 'install', '-r', str(root / 'requirements.txt')], check=True)
    return python


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game-root', type=pathlib.Path, default=DEFAULT_GAME)
    parser.add_argument('--undo', type=pathlib.Path, help='Manifest from a previous install')
    parser.add_argument('--skip-environment', action='store_true', help='Do not create the local Python environment')
    args = parser.parse_args(argv)
    try:
        if args.undo:
            undo(args.undo.resolve(), ROOT)
            print('Restored mod files and mod settings.')
            return 0
        if not args.skip_environment:
            ensure_environment(ROOT)
        options = infer_options(ROOT, lazy_gates=True)
        manifest = install(args.game_root, ROOT, options)
        print('Enabled:', ', '.join(name for name, value in options.items() if value and name != 'lazy_gates'))
        print('Installed the Lightyear Frontier AP client.')
        print('Undo manifest:', manifest)
        print('Launch Lightyear Frontier from Steam. Open the pause menu to use the in-game panel.')
        return 0
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f'Install failed: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
