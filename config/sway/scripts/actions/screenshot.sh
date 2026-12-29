#!/usr/bin/env bash
set -euo pipefail

DIR="${SCREENSHOT_DIR:-$HOME/Media/Imágenes/Capturas de pantalla}"
mkdir -p "$DIR"

stamp="$(date +%Y-%m-%d_%H-%M-%S)"

case "${1:-full}" in
  full)
    grim "$DIR/$stamp.png"
    ;;
  region)
    if ! command -v slurp >/dev/null 2>&1; then
      printf 'slurp no está instalado\n' >&2
      exit 1
    fi
    geometry="$(slurp)" || exit 0
    [[ -n "$geometry" ]] || exit 0
    grim -g "$geometry" "$DIR/$stamp.png"
    ;;
  *)
    printf 'Uso: %s [full|region]\n' "$0" >&2
    exit 2
    ;;
esac

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
"$SCRIPT_DIR/../helpers/ui-sound.sh" screen-capture.ogg >/dev/null 2>&1 &
"$SCRIPT_DIR/../helpers/osd-client.sh" --custom-message 'Captura guardada' --custom-icon camera-photo-symbolic || true
