#!/usr/bin/env bash
set -euo pipefail

IMAGE_DIR="${WALLPAPER_DIR:-$HOME/Media/Imágenes/Fondos de pantalla}"

ensure_daemon() {
  if awww query >/dev/null 2>&1; then
    return 0
  fi

  awww-daemon >/dev/null 2>&1 &

  for _ in $(seq 1 50); do
    if awww query >/dev/null 2>&1; then
      return 0
    fi
    sleep 0.1
  done

  printf 'No se pudo iniciar awww-daemon\n' >&2
  return 1
}

select_image() {
  zenity --file-selection \
    --title="Selecciona una imagen de fondo" \
    --file-filter="Imágenes | *.jpeg *.jpg *.png *.gif *.pnm *.tga *.tiff *.webp *.bmp *.farbfeld *.avif *.svg" \
    --filename="$IMAGE_DIR/"
}

select_random_image() {
  local image
  image="$(find "$IMAGE_DIR" -type f \( \
    -iname '*.jpeg' -o -iname '*.jpg' -o -iname '*.png' -o -iname '*.gif' \
    -o -iname '*.pnm' -o -iname '*.tga' -o -iname '*.tiff' -o -iname '*.webp' \
    -o -iname '*.bmp' -o -iname '*.farbfeld' \
    -o -iname '*.avif' -o -iname '*.svg' \
    \) -print | shuf -n1)"
  [[ -n "$image" ]] || return 1
  printf '%s\n' "$image"
}

apply_image() {
  local image="$1"
  [[ -n "$image" ]] || return 1
  ensure_daemon
  awww img "$image" \
    --transition-type random \
    --transition-duration 1.5 \
    --transition-fps 60
}

pick() {
  local image
  image="$(select_image)" || return 0
  apply_image "$image"
}

random() {
  local image
  if ! image="$(select_random_image)"; then
    zenity --error --title="Error" \
      --text="No se encontraron imágenes en:\n$IMAGE_DIR"
    return 1
  fi
  apply_image "$image"
}

menu() {
  local choice
  choice="$(zenity --list --title="Seleccionar fondo" --text="Elige una opción:" \
    --column="Opción" "Imagen manual" "Imagen aleatoria" \
    --height=300 --width=400)" || return 0

  case "$choice" in
    "Imagen manual") pick ;;
    "Imagen aleatoria") random ;;
  esac
}

case "${1:-menu}" in
  menu | "") menu ;;
  pick) pick ;;
  random) random ;;
  *)
    printf 'Uso: %s [menu|pick|random]\n' "$0" >&2
    exit 2
    ;;
esac
