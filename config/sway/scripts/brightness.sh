#!/usr/bin/env bash
set -euo pipefail

direction="${1:-}"
step=5
min_percent=5

max="$(brightnessctl max)"
min=$(( (max * min_percent + 99) / 100 ))

case "$direction" in
  up)
    brightnessctl -e4 set "${step}%+"
    ;;
  down)
    brightnessctl -e4 --min-value="$min" set "${step}%-"
    ;;
  *)
    printf 'Uso: %s [up|down]\n' "$0" >&2
    exit 2
    ;;
esac
