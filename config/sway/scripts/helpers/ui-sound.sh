#!/usr/bin/env bash
set -euo pipefail

debounce=""
if [[ "${1:-}" == "--debounce" ]]; then
  if [[ $# -lt 3 ]]; then
    exit 2
  fi
  debounce="$2"
  shift 2
fi

if [[ $# -ne 1 ]]; then
  printf 'Uso: %s [--debounce clave] <sonido>\n' "$0" >&2
  exit 2
fi

sound="$1"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
candidates=(
  "$DATA_HOME/sounds/modern-minimal-ui-sounds/stereo/$sound"
  "$SCRIPT_DIR/../../../../assets/sounds/modern-minimal-ui-sounds/stereo/$sound"
)

for dir in ${XDG_DATA_DIRS:-/usr/local/share:/usr/share}; do
  candidates+=("$dir/sounds/modern-minimal-ui-sounds/stereo/$sound")
  candidates+=("$dir/sounds/freedesktop/stereo/$sound")
done
candidates+=("/run/current-system/sw/share/sounds/freedesktop/stereo/$sound")

file=""
for candidate in "${candidates[@]}"; do
  if [[ -f "$candidate" ]]; then
    file="$candidate"
    break
  fi
done

if [[ -z "$file" ]]; then
  exit 1
fi

if [[ -n "$debounce" ]]; then
  runtime_dir="${XDG_RUNTIME_DIR:-/tmp}"
  lock_file="$runtime_dir/ui-sound-${debounce//[^A-Za-z0-9_.-]/_}.lock"
  if command -v flock >/dev/null 2>&1; then
    exec 9>"$lock_file"
    if ! flock -n 9; then
      exit 0
    fi
  fi
fi

status=0
if command -v pw-play >/dev/null 2>&1; then
  timeout --kill-after=0.5s 5s pw-play --media-role=event --volume=0.6 "$file" \
    </dev/null >/dev/null 2>&1 || status=$?
elif command -v paplay >/dev/null 2>&1; then
  timeout --kill-after=0.5s 5s paplay "$file" \
    </dev/null >/dev/null 2>&1 || status=$?
elif command -v ffplay >/dev/null 2>&1; then
  timeout --kill-after=0.5s 5s ffplay -nodisp -autoexit -volume 60 -loglevel quiet "$file" \
    </dev/null >/dev/null 2>&1 || status=$?
else
  status=1
fi

exit "$status"
