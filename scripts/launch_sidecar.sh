#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
mkdir -p data/runtime

# UE4SS calls this script synchronously from the game thread. Return immediately
# and do all runtime probing/launching inside a detached session.
if [[ "${1:-}" != "--detached" ]]; then
  setsid bash "$root/scripts/launch_sidecar.sh" --detached >> "$root/data/runtime/autostart.log" 2>&1 < /dev/null &
  exit 0
fi

PROBE_TIMEOUT="${LIGHTYEAR_RUNTIME_PROBE_TIMEOUT:-5}"
run_bounded() {
  local seconds="$1"
  shift
  if command -v timeout >/dev/null 2>&1; then
    timeout -k 1 "$seconds" "$@"
    return $?
  fi
  "$@" &
  local pid=$!
  (
    sleep "$seconds"
    kill -TERM "$pid" 2>/dev/null || true
    sleep 1
    kill -KILL "$pid" 2>/dev/null || true
  ) &
  local killer=$!
  local status=0
  wait "$pid" || status=$?
  kill "$killer" 2>/dev/null || true
  wait "$killer" 2>/dev/null || true
  return "$status"
}

runtime_python=""
for candidate in "$root/runtime/linux-x64/python/bin/python3" "$root/dist/runtime/linux-x64/python/bin/python3"; do
  if [[ -x "$candidate" ]] && run_bounded "$PROBE_TIMEOUT" "$candidate" -I "$root/client/sidecar_main.py" --self-test >/dev/null 2>&1; then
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
  printf 'Bundled Python runtime not found and no development venv is available.\n' >&2
  exit 1
fi
exec "$python_bin" "${runtime_args[@]}" "$root/client/sidecar_main.py" --from-game
