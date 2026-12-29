#!/usr/bin/env bash
set -euo pipefail

SERVICE="swayosd-server.service"

if ! systemctl --user is-active --quiet "$SERVICE"; then
  systemctl --user reset-failed "$SERVICE" >/dev/null 2>&1 || true
  systemctl --user restart "$SERVICE" >/dev/null 2>&1 || true
  exit 0
fi

if timeout --kill-after=0.5s 2s busctl --user call \
  org.erikreider.swayosd-server \
  /org/erikreider/swayosd \
  org.erikreider.swayosd \
  HandleAction \
  ss MONITOR-NAME "" >/dev/null 2>&1; then
  exit 0
fi

printf 'swayosd-server no responde; reiniciando\n' >&2
systemctl --user reset-failed "$SERVICE" >/dev/null 2>&1 || true
systemctl --user restart "$SERVICE"
