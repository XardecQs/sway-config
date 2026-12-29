#!/usr/bin/env bash
set -euo pipefail

entry="$(cliphist list | rofi -dmenu -i -p 'Portapapeles')" || exit 0
[[ -n "$entry" ]] || exit 0

printf '%s' "$entry" | cliphist decode | wl-copy
