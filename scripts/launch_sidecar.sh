#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
mkdir -p data/runtime
setsid "$root/.venv/bin/python" "$root/client/sidecar_main.py" --from-game >> "$root/data/runtime/autostart.log" 2>&1 < /dev/null &
exit 0
