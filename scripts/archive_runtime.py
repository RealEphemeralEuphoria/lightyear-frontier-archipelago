#!/usr/bin/env python3
"""Create a permission-preserving tar.gz archive of a packaged runtime."""
from __future__ import annotations

import argparse
import pathlib
import sys
import tarfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from runtime_bundle import validate_runtime_bundle  # noqa: E402


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--platform', required=True, choices=('linux-x64', 'windows-x64'))
    parser.add_argument('--input', required=True, type=pathlib.Path)
    parser.add_argument('--output', required=True, type=pathlib.Path)
    args = parser.parse_args(argv)
    input_dir = args.input.resolve()
    validate_runtime_bundle(input_dir, platform=args.platform, self_test=False)
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_name(output.name + '.tmp')
    temp.unlink(missing_ok=True)
    with tarfile.open(temp, 'w:gz', dereference=False) as archive:
        archive.add(str(input_dir), arcname=f'runtime/{args.platform}')
    temp.replace(output)
    print('Archived', args.platform, 'at', output)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
