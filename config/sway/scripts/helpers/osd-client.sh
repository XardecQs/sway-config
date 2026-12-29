#!/usr/bin/env bash
set -euo pipefail

if ! command -v swayosd-client >/dev/null 2>&1; then
  exit 0
fi

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
volume_sound=false
for arg in "$@"; do
  case "$arg" in
    --output-volume|--input-volume)
      volume_sound=true
      ;;
  esac
done

status=0
timeout --kill-after=0.5s 2s swayosd-client "$@" || status=$?

if [[ "$volume_sound" == true && "$status" -eq 0 && -x "$SCRIPT_DIR/ui-sound.sh" ]]; then
  "$SCRIPT_DIR/ui-sound.sh" --debounce volume audio-volume-change.oga >/dev/null 2>&1 &
fi

exit "$status"
