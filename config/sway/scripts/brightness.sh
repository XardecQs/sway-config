#!/usr/bin/env bash
set -euo pipefail

direction="${1:-}"

case "$direction" in
  up)
    exec swayosd-client --brightness raise
    ;;
  down)
    exec swayosd-client --brightness lower
    ;;
  *)
    printf 'Uso: %s [up|down]\n' "$0" >&2
    exit 2
    ;;
esac
