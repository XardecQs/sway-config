#!/usr/bin/env bash
set -euo pipefail

if ! command -v swayosd-client >/dev/null 2>&1; then
  exit 0
fi

exec timeout --kill-after=0.5s 2s swayosd-client "$@"
