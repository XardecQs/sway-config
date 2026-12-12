set shell := ["bash", "-euo", "pipefail", "-c"]

flake  := justfile_directory()
config := env("NIXOS_CONFIG", env("HOME") / "Proyectos/GitHub/nixos-config")

# Lista las tareas disponibles
default:
    @just --list

# Formatea los .nix versionados
fmt:
    nixfmt $(git ls-files '*.nix')

# Verifica el formato sin escribir
fmt-check:
    nixfmt --check $(git ls-files '*.nix')

# Ejecuta statix y deadnix
lint:
    statix check .
    deadnix --fail .

# Comprueba scripts Python y shell
check-scripts:
    python3 -m py_compile config/sway/scripts/*.py
    bash -n config/sway/scripts/*.sh

# Valida la configuración de Sway
check-sway:
    sway --validate --config config/sway/config

# nix flake check completo
flake-check:
    nix flake check

# Verificación completa (equivalente a CI local)
ci: fmt-check lint check-scripts check-sway flake-check

# Recarga Sway
reload:
    swaymsg reload

# Reinicia Waybar
waybar-restart:
    #!/usr/bin/env bash
    set -euo pipefail
    pkill -f .waybar-wrapped || true
    swaymsg exec waybar

# Commitea todos los cambios con fecha y hora (solo si hay cambios)
commit:
    #!/usr/bin/env bash
    set -euo pipefail
    cd "{{flake}}"
    if [[ -z "$(git status --porcelain)" ]]; then
        echo "Sin cambios; no se commitea"
        exit 0
    fi
    git add -A
    git commit -m "chore(sway): actualizar configuración $(date +'%Y-%m-%d %H:%M')"

# Re-fija el input sway en nixos-config
update-flake:
    #!/usr/bin/env bash
    set -euo pipefail
    if [[ -n "$(git -C "{{flake}}" status --porcelain)" ]]; then
        echo "sway tiene cambios sin commitear; el lock no se escribiría. Commitea antes." >&2
        exit 1
    fi
    if [[ ! -d "{{config}}/.git" ]]; then
        echo "No existe nixos-config en {{config}} (define NIXOS_CONFIG)" >&2
        exit 1
    fi
    nix flake update sway --flake "{{config}}"

# Commit + re-fijar el flake (luego tú: `rebuild`)
bump: commit update-flake
