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
    #!/usr/bin/env bash
    set -euo pipefail
    mapfile -t py < <(find config/sway/scripts -name '*.py' -type f | sort)
    mapfile -t sh < <(find config/sway/scripts -name '*.sh' -type f | sort)
    python3 -m py_compile "${py[@]}"
    bash -n "${sh[@]}"
    sh -n tools/detectar-apps.sh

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

# Commitea los cambios ya preparados con el mensaje indicado
commit message:
    #!/usr/bin/env bash
    set -euo pipefail
    cd "{{flake}}"
    if git diff --cached --quiet; then
        echo "No hay cambios preparados; usa git add antes de commit" >&2
        exit 1
    fi
    git commit -m "{{message}}"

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

# Commit de lo preparado + re-fijar el flake (luego tú: `rebuild`)
bump message: (commit message) update-flake
