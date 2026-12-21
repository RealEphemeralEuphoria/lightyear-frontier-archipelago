#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
mkdir -p data/runtime
site_packages="$(ls -d "$root"/.venv/lib/python*/site-packages 2>/dev/null | head -n 1 || true)"
if [[ -n "$site_packages" ]]; then
  export PYTHONPATH="$site_packages${PYTHONPATH:+:$PYTHONPATH}"
fi
setsid "$root/.venv/bin/python" "$root/client/sidecar_main.py" --from-game >> "$root/data/runtime/autostart.log" 2>&1 < /dev/null &
exit 0
