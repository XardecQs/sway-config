#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
direction="${1:-}"

case "$direction" in
  up)
    exec "$SCRIPT_DIR/../helpers/osd-client.sh" --brightness raise
    ;;
  down)
    exec "$SCRIPT_DIR/../helpers/osd-client.sh" --brightness lower
    ;;
  *)
    printf 'Uso: %s [up|down]\n' "$0" >&2
    exit 2
    ;;
esac
