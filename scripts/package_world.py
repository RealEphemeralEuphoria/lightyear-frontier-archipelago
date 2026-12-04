#!/usr/bin/env python3
"""Build the APWorld from the checked-in runtime files."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parents[1]
source = root / 'worlds' / 'lightyear_frontier'
output = root / 'dist' / 'lightyear_frontier.apworld'
output.parent.mkdir(parents=True, exist_ok=True)
with ZipFile(output, 'w', ZIP_DEFLATED) as archive:
    for path in sorted(source.iterdir()):
        if path.is_file() and path.suffix in ('.py', '.json'):
            archive.write(path, 'lightyear_frontier/' + path.name)
print(output)
