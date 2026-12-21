"""Locate, validate, and copy the bundled Python runtime for the sidecar."""
from __future__ import annotations

import json
import os
import pathlib
import platform
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass

ROOT = pathlib.Path(__file__).resolve().parents[1]
MANIFEST_NAME = 'manifest.json'
SCHEMA_VERSION = 1
SELF_TEST_TIMEOUT = float(os.environ.get('LIGHTYEAR_RUNTIME_SELF_TEST_TIMEOUT', '5'))


@dataclass(frozen=True)
class RuntimeBundle:
    directory: pathlib.Path
    platform: str
    interpreter: pathlib.Path
    windowed_interpreter: pathlib.Path | None
    site_packages: pathlib.Path
    manifest: dict


def current_platform() -> str:
    machine = platform.machine().lower()
    arch = 'x64' if machine in ('x86_64', 'amd64') else machine
    if sys.platform.startswith('linux'):
        key = f'linux-{arch}'
    elif sys.platform == 'win32':
        key = f'windows-{arch}'
    else:
        raise ValueError(f'Unsupported platform for the bundled runtime: {sys.platform}/{machine}')
    if key not in ('linux-x64', 'windows-x64'):
        raise ValueError(f'Unsupported architecture for the bundled runtime: {key}')
    return key


def _safe_relative(bundle: pathlib.Path, value) -> pathlib.Path:
    if not isinstance(value, str) or not value or pathlib.PurePosixPath(value).is_absolute():
        raise ValueError('Invalid runtime manifest path')
    path = (bundle / pathlib.PurePosixPath(value)).resolve()
    try:
        path.relative_to(bundle.resolve())
    except ValueError as exc:
        raise ValueError('Runtime manifest path escapes bundle') from exc
    return path


def load_manifest(bundle_dir) -> dict:
    bundle_dir = pathlib.Path(bundle_dir)
    manifest = json.loads((bundle_dir / MANIFEST_NAME).read_text(encoding='utf8'))
    if not isinstance(manifest, dict) or manifest.get('schema') != SCHEMA_VERSION:
        raise ValueError('Unsupported runtime manifest')
    if manifest.get('platform') not in ('linux-x64', 'windows-x64'):
        raise ValueError('Invalid runtime platform')
    if not isinstance(manifest.get('interpreter'), str):
        raise ValueError('Runtime manifest is missing its interpreter')
    return manifest


def _self_test_env() -> dict:
    env = os.environ.copy()
    for name in ('PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV', 'PYTHONSTARTUP'):
        env.pop(name, None)
    return env


def validate_runtime_bundle(bundle_dir, *, platform: str | None = None, root=None, self_test: bool = True) -> RuntimeBundle:
    bundle_dir = pathlib.Path(bundle_dir).resolve()
    manifest = load_manifest(bundle_dir)
    bundle_platform = manifest['platform']
    if platform is not None and bundle_platform != platform:
        raise ValueError(f'Runtime bundle is for {bundle_platform}, expected {platform}')
    interpreter = _safe_relative(bundle_dir, manifest['interpreter'])
    if not interpreter.is_file():
        raise ValueError('Bundled runtime interpreter is missing')
    windowed = None
    if manifest.get('windowed_interpreter'):
        windowed = _safe_relative(bundle_dir, manifest['windowed_interpreter'])
        if not windowed.is_file():
            raise ValueError('Bundled windowed runtime interpreter is missing')
    if bundle_platform == 'windows-x64' and windowed is None:
        raise ValueError('Windows runtime is missing pythonw.exe')
    site_packages = _safe_relative(bundle_dir, manifest.get('site_packages'))
    if not site_packages.is_dir():
        raise ValueError('Bundled runtime site-packages is missing')
    if not any(site_packages.glob('websockets')) and not any(site_packages.glob('websockets*.dist-info')):
        raise ValueError('Bundled runtime is missing the websockets dependency')
    dependencies = manifest.get('dependencies')
    hashes = manifest.get('dependency_sha256')
    if not isinstance(dependencies, dict) or not isinstance(dependencies.get('websockets'), str):
        raise ValueError('Runtime manifest is missing dependency versions')
    if not isinstance(hashes, dict) or not re.fullmatch(r'[0-9a-f]{64}', str(hashes.get('websockets', ''))):
        raise ValueError('Runtime manifest is missing dependency hashes')
    if self_test and bundle_platform == current_platform():
        project_root = pathlib.Path(root or ROOT).resolve()
        script = project_root / 'client/sidecar_main.py'
        if not script.is_file():
            raise ValueError('Could not find client/sidecar_main.py for runtime self-test')
        flags = 0
        kwargs = {}
        if os.name == 'nt':
            flags |= getattr(subprocess, 'CREATE_NO_WINDOW', 0x08000000)
            kwargs['creationflags'] = flags
        try:
            result = subprocess.run(
                [str(interpreter), '-I', str(script), '--self-test'],
                cwd=project_root, env=_self_test_env(), capture_output=True, text=True,
                timeout=SELF_TEST_TIMEOUT, **kwargs,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError('Bundled runtime self-test failed: ' + str(exc)) from exc
        if result.returncode != 0 or 'sidecar runtime ok' not in result.stdout:
            detail = (result.stderr or result.stdout).strip()
            raise ValueError('Bundled runtime self-test failed: ' + detail[-400:])
        version_match = re.search(r'sidecar runtime ok python=(\S+) websockets=(\S+)', result.stdout)
        if not version_match:
            raise ValueError('Bundled runtime self-test did not report versions')
        if manifest.get('python_version') != version_match.group(1):
            raise ValueError('Runtime manifest Python version does not match the bundled interpreter')
        if dependencies.get('websockets') != version_match.group(2):
            raise ValueError('Runtime manifest websockets version does not match the bundled package')
    return RuntimeBundle(bundle_dir, bundle_platform, interpreter, windowed, site_packages, manifest)


def find_runtime_bundle(root, platform: str | None = None) -> pathlib.Path | None:
    root = pathlib.Path(root).resolve()
    platform = platform or current_platform()
    for candidate in (root / 'runtime' / platform, root / 'dist/runtime' / platform):
        if (candidate / MANIFEST_NAME).is_file():
            return candidate
    return None


def _runtime_candidates(root: pathlib.Path, platform: str) -> list[pathlib.Path]:
    return [root / 'runtime' / platform, root / 'dist/runtime' / platform]


def ensure_bundled_runtime(root=ROOT, *, platform: str | None = None, self_test: bool = True) -> RuntimeBundle:
    root = pathlib.Path(root).resolve()
    platform = platform or current_platform()
    canonical = root / 'runtime' / platform
    errors = []
    for candidate in _runtime_candidates(root, platform):
        if not (candidate / MANIFEST_NAME).is_file():
            continue
        try:
            validated = validate_runtime_bundle(candidate, platform=platform, root=root, self_test=self_test)
        except (OSError, ValueError) as exc:
            errors.append(f'{candidate}: {exc}')
            continue
        if candidate == canonical:
            return validated
        # Validate a staged copy before replacing any broken canonical runtime.
        temp = canonical.with_name(canonical.name + '.installing')
        promoted = False
        try:
            if temp.exists():
                shutil.rmtree(temp)
            temp.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(candidate, temp, symlinks=True)
            validate_runtime_bundle(temp, platform=platform, root=root, self_test=self_test)
            if canonical.exists():
                shutil.rmtree(canonical)
            temp.replace(canonical)
            promoted = True
        finally:
            if not promoted and temp.exists():
                shutil.rmtree(temp, ignore_errors=True)
        return validate_runtime_bundle(canonical, platform=platform, root=root, self_test=False)
    if errors:
        raise ValueError('No valid bundled Python runtime was found: ' + '; '.join(errors))
    raise ValueError(
        f'Bundled Python runtime for {platform} was not found. '
        f'Run scripts/package_runtime.py --platform {platform} before installing.'
    )
