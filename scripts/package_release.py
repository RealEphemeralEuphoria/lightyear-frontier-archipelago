#!/usr/bin/env python3
"""Create a release bundle with the source files and packaged runtime."""
from __future__ import annotations

import argparse
import pathlib
import shutil
import sys
import tarfile
import tempfile
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from runtime_bundle import validate_runtime_bundle  # noqa: E402

SOURCE_PATHS = (
    'client', 'scripts', 'Mods', 'worlds', 'examples', 'data/ap-candidates',
    'lightyear', 'install.bat', 'README.md', 'AI_SETUP.md', 'requirements.txt',
)


def _copy_sources(destination: pathlib.Path) -> None:
    for name in SOURCE_PATHS:
        source = ROOT / name
        target = destination / name
        if source.is_dir():
            shutil.copytree(source, target, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--platform', required=True, choices=('linux-x64', 'windows-x64'))
    parser.add_argument('--runtime', required=True, type=pathlib.Path)
    parser.add_argument('--output', required=True, type=pathlib.Path)
    args = parser.parse_args(argv)
    runtime = args.runtime.resolve()
    validate_runtime_bundle(runtime, platform=args.platform, self_test=False)
    output = args.output.resolve()
    if output.name.endswith('.tar.gz'):
        kind = 'tar'
    elif output.name.endswith('.zip'):
        kind = 'zip'
    else:
        parser.error('Output must end in .tar.gz or .zip')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        bundle = pathlib.Path(tmp) / 'bundle'
        bundle.mkdir()
        _copy_sources(bundle)
        target_runtime = bundle / 'runtime' / args.platform
        target_runtime.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(runtime, target_runtime, symlinks=True)
        temp = output.with_name(output.name + '.tmp')
        temp.unlink(missing_ok=True)
        if kind == 'tar':
            with tarfile.open(temp, 'w:gz', dereference=False) as archive:
                for child in sorted(bundle.iterdir()):
                    archive.add(str(child), arcname=child.name)
        else:
            with zipfile.ZipFile(temp, 'w', zipfile.ZIP_DEFLATED) as archive:
                for path in sorted(bundle.rglob('*')):
                    if path.is_file() or path.is_symlink():
                        archive.write(path, path.relative_to(bundle).as_posix())
        temp.replace(output)
    print('Packaged release', args.platform, 'at', output)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
