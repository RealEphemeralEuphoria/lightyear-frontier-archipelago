#!/usr/bin/env python3
"""Download and package the standalone Python runtime for the hidden sidecar."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from runtime_bundle import MANIFEST_NAME, SCHEMA_VERSION, current_platform, validate_runtime_bundle  # noqa: E402

EXPECTED_WEBSOCKETS_VERSION = '15.0.1'
EXPECTED_WEBSOCKETS_SHA256 = 'f7a866fbc1e97b5c617ee4116daaa09b722101d4a3c170c787450ba409f9736f'

SPECS = {
    'linux-x64': {
        'python_version': '3.12.16',
        'archive': 'cpython-3.12.16+20261215-x86_64-unknown-linux-gnu-install_only.tar.gz',
        'url': 'https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.12.16%2B20261215-x86_64-unknown-linux-gnu-install_only.tar.gz',
        'sha256': 'bcf13b51a5db1de95ae4e72498c0d46f14dd79a7fee55b58cb7f4166687b9093',
        'interpreter': 'python/bin/python3',
        'windowed_interpreter': None,
        'site_packages_glob': 'python/lib/python*/site-packages',
    },
    'windows-x64': {
        'python_version': '3.12.16',
        'archive': 'cpython-3.12.16+20261215-x86_64-pc-windows-msvc-install_only.tar.gz',
        'url': 'https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.12.16%2B20261215-x86_64-pc-windows-msvc-install_only.tar.gz',
        'sha256': 'b5bd28026facbca690b9bd546d98e638a1fa9351298de0896f0d31073c4e7a81',
        'interpreter': 'python/python.exe',
        'windowed_interpreter': 'python/pythonw.exe',
        'site_packages_glob': 'python/Lib/site-packages',
    },
}


def sha256_file(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def fetch_archive(spec: dict, cache_dir: pathlib.Path) -> pathlib.Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    target = cache_dir / spec['archive']
    if target.is_file() and sha256_file(target) == spec['sha256']:
        return target
    target.unlink(missing_ok=True)
    temp = target.with_name(target.name + '.part')
    temp.unlink(missing_ok=True)
    print(f'Downloading {spec["archive"]}...', flush=True)
    with urllib.request.urlopen(spec['url'], timeout=120) as response, temp.open('wb') as output:
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            output.write(chunk)
    actual = sha256_file(temp)
    if actual != spec['sha256']:
        temp.unlink(missing_ok=True)
        raise ValueError(f'Archive checksum mismatch for {spec["archive"]}: {actual}')
    temp.replace(target)
    return target


def _safe_extract(archive: pathlib.Path, destination: pathlib.Path) -> None:
    destination = destination.resolve()
    with tarfile.open(archive, 'r:gz') as bundle:
        for member in bundle.getmembers():
            candidate = (destination / member.name).resolve()
            try:
                candidate.relative_to(destination)
            except ValueError as exc:
                raise ValueError('Runtime archive contains an unsafe path: ' + member.name) from exc
        bundle.extractall(destination)


def pip_python() -> str:
    candidates = [sys.executable]
    if os.name == 'nt':
        candidates.append(str(ROOT / '.venv/Scripts/python.exe'))
    else:
        candidates.append(str(ROOT / '.venv/bin/python'))
    for candidate in candidates:
        if not pathlib.Path(candidate).is_file():
            continue
        check = subprocess.run([candidate, '-m', 'pip', '--version'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if check.returncode == 0:
            return candidate
    raise RuntimeError('A Python interpreter with pip is required to package the runtime')


def install_dependencies(site_packages: pathlib.Path, requirements: pathlib.Path) -> str:
    command = [
        pip_python(), '-m', 'pip', 'install',
        '--disable-pip-version-check', '--no-compile', '--upgrade',
        '--only-binary=:all:', '--require-hashes',
        '--target', str(site_packages), '-r', str(requirements),
    ]
    subprocess.run(command, check=True)
    matches = sorted(site_packages.glob('websockets-*.dist-info'))
    if not matches:
        raise ValueError('websockets installation did not produce package metadata')
    metadata = matches[-1] / 'METADATA'
    version = None
    if metadata.is_file():
        for line in metadata.read_text(encoding='utf8', errors='replace').splitlines():
            if line.startswith('Version:'):
                version = line.split(':', 1)[1].strip()
                break
    if not version:
        found = re.search(r'websockets-([^-]+)\.dist-info', matches[-1].name)
        version = found.group(1) if found else 'unknown'
    if version != EXPECTED_WEBSOCKETS_VERSION:
        raise ValueError(f'Unexpected websockets version installed: {version}')
    return version


def build_platform(platform: str, *, output: pathlib.Path, cache_dir: pathlib.Path, requirements: pathlib.Path) -> pathlib.Path:
    if platform not in SPECS:
        raise ValueError('Unsupported runtime platform: ' + platform)
    spec = SPECS[platform]
    archive = fetch_archive(spec, cache_dir)
    output.mkdir(parents=True, exist_ok=True)
    temp = pathlib.Path(tempfile.mkdtemp(prefix=f'.{platform}-', dir=output))
    try:
        _safe_extract(archive, temp)
        python_root = temp / 'python'
        if not python_root.is_dir():
            raise ValueError('Runtime archive did not contain python/')
        site_candidates = sorted(temp.glob(spec['site_packages_glob']))
        if len(site_candidates) != 1:
            raise ValueError('Could not locate site-packages in runtime archive')
        site_packages = site_candidates[0]
        websockets_version = install_dependencies(site_packages, requirements)
        interpreter = temp / spec['interpreter']
        windowed = temp / spec['windowed_interpreter'] if spec['windowed_interpreter'] else None
        if not interpreter.is_file():
            raise ValueError('Runtime archive is missing its interpreter')
        if windowed is not None and not windowed.is_file():
            raise ValueError('Runtime archive is missing pythonw.exe')
        manifest = {
            'schema': SCHEMA_VERSION,
            'platform': platform,
            'python_version': spec['python_version'],
            'archive': spec['archive'],
            'archive_sha256': spec['sha256'],
            'interpreter': spec['interpreter'],
            'windowed_interpreter': spec['windowed_interpreter'],
            'site_packages': site_packages.relative_to(temp).as_posix(),
            'dependencies': {'websockets': websockets_version},
            'dependency_sha256': {'websockets': EXPECTED_WEBSOCKETS_SHA256},
        }
        (temp / MANIFEST_NAME).write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n', encoding='utf8')
        validate_runtime_bundle(temp, platform=platform, root=ROOT, self_test=(platform == current_platform()))
        target = output / platform
        if target.exists():
            shutil.rmtree(target)
        temp.replace(target)
        return target
    except Exception:
        shutil.rmtree(temp, ignore_errors=True)
        raise


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--platform', choices=[*SPECS, 'all'], default=None)
    parser.add_argument('--output', type=pathlib.Path, default=ROOT / 'dist/runtime')
    parser.add_argument('--cache-dir', type=pathlib.Path, default=ROOT / 'data/runtime/runtime-cache')
    parser.add_argument('--requirements', type=pathlib.Path, default=ROOT / 'requirements.txt')
    args = parser.parse_args(argv)
    platforms = list(SPECS) if args.platform == 'all' else [args.platform or current_platform()]
    output = args.output.resolve()
    cache_dir = args.cache_dir.resolve()
    requirements = args.requirements.resolve()
    for platform in platforms:
        result = build_platform(platform, output=output, cache_dir=cache_dir, requirements=requirements)
        print('Packaged', platform, 'at', result)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
