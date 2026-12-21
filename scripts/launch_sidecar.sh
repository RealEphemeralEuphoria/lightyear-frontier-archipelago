#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
mkdir -p data/runtime
runtime_python=""
for candidate in "$root/runtime/linux-x64/python/bin/python3" "$root/dist/runtime/linux-x64/python/bin/python3"; do
  if [[ -x "$candidate" ]] && "$candidate" -I "$root/client/sidecar_main.py" --self-test >/dev/null 2>&1; then
    runtime_python="$candidate"
    break
  fi
done
runtime_args=()
if [[ -n "$runtime_python" ]]; then
  python_bin="$runtime_python"
  runtime_args=(-I)
else
  python_bin="$root/.venv/bin/python"
  site_packages="$(ls -d "$root"/.venv/lib/python*/site-packages 2>/dev/null | head -n 1 || true)"
  if [[ -n "$site_packages" ]]; then
    export PYTHONPATH="$site_packages${PYTHONPATH:+:$PYTHONPATH}"
  fi
fi
if [[ ! -x "$python_bin" ]]; then
  printf 'Bundled Python runtime not found and no development venv is available.\n' >> "$root/data/runtime/autostart.log"
  exit 1
fi
setsid "$python_bin" "${runtime_args[@]}" "$root/client/sidecar_main.py" --from-game >> "$root/data/runtime/autostart.log" 2>&1 < /dev/null &
exit 0
