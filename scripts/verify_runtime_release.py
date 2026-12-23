#!/usr/bin/env python3
"""Verify a runtime release archive can install and uninstall offline."""
from __future__ import annotations

import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from runtime_bundle import validate_runtime_bundle  # noqa: E402


def _copy_release_sources(destination: pathlib.Path) -> None:
    for name in ('scripts', 'Mods', 'client', 'worlds'):
        shutil.copytree(
            ROOT / name, destination / name,
            ignore=shutil.ignore_patterns('__pycache__', '*.pyc'),
        )


def _extract_archive(path: pathlib.Path, destination: pathlib.Path) -> None:
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            archive.extractall(destination)
    else:
        with tarfile.open(path, 'r:gz') as archive:
            archive.extractall(destination)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--platform', required=True, choices=('linux-x64', 'windows-x64'))
    parser.add_argument('--archive', required=True, type=pathlib.Path)
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory() as tmp:
        temp = pathlib.Path(tmp)
        release = temp / 'release'
        release.mkdir()
        _extract_archive(args.archive.resolve(), release)
        if not (release / 'client').is_dir():
            _copy_release_sources(release)
        runtime_dir = release / 'runtime' / args.platform
        bundle = validate_runtime_bundle(runtime_dir, platform=args.platform, root=release, self_test=True)
        if os.name != 'nt' and not os.access(bundle.interpreter, os.X_OK):
            raise AssertionError('Extracted bundled interpreter is not executable')
        binary = temp / 'game/FarMech/Binaries/Win64'
        mods = binary / 'ue4ss/Mods'
        mods.mkdir(parents=True)
        (binary / 'dwmapi.dll').write_bytes(b'test')
        (mods / 'mods.txt').write_text('Unrelated : 1\n', encoding='utf8')
        installer = release / 'scripts/install_client.py'
        install = subprocess.run(
            [str(bundle.interpreter), '-I', str(installer), '--game-root', str(temp / 'game')],
            cwd=release, capture_output=True, text=True, timeout=120,
        )
        if install.returncode != 0:
            raise AssertionError('Installer failed from extracted runtime: ' + (install.stderr or install.stdout))
        manifest = None
        for line in install.stdout.splitlines():
            if line.startswith('Undo manifest: '):
                manifest = pathlib.Path(line.split(': ', 1)[1].strip())
        if manifest is None or not manifest.is_file():
            raise AssertionError('Installer did not report a valid undo manifest: ' + install.stdout)
        launcher = mods / 'LightyearAPLauncher/Scripts/main.lua'
        if not launcher.is_file() or 'LightyearAPLauncher : 1' not in (mods / 'mods.txt').read_text(encoding='utf8'):
            raise AssertionError('Launcher mod was not installed')
        undo = subprocess.run(
            [str(bundle.interpreter), '-I', str(installer), '--undo', str(manifest)],
            cwd=release, capture_output=True, text=True, timeout=120,
        )
        if undo.returncode != 0:
            raise AssertionError('Uninstall failed from extracted runtime: ' + (undo.stderr or undo.stdout))
        if launcher.exists() or 'LightyearAPLauncher' in (mods / 'mods.txt').read_text(encoding='utf8'):
            raise AssertionError('Launcher mod was not removed by uninstall')
    print('release runtime install/undo ok:', args.platform)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
