# AGENTS.md

Directrices para agentes que trabajen en este repositorio.

## Objetivo

Este repo es una **configuración Sway autocontenida** para NixOS + home-manager.
Expone módulos y configuración que consume el repo principal
`/home/xardec/Proyectos/GitHub/nixos-config` como input de flake.

No es un repo de dotfiles general ni una configuración NixOS completa: aquí vive
solo lo necesario para el entorno Sway y sus piezas directamente relacionadas.

## Alcance

Incluye:

- Compositor Sway (`config/sway/`).
- Terminal foot (`config/foot/`).
- Lanzador rofi (`config/rofi/`).
- Waybar (`config/waybar/`).
- Wallpapers con awww (sucesor de swww).
- Historial de portapapeles con cliphist + wl-clipboard.
- Sincronización de identidad/dispositivos KDE Connect ↔ GSConnect.
- Daemon de ventanas nuevas en workspace vacío.
- Scripts de apoyo y módulos Nix (`modules/`).

No incluye:

- Apps de escritorio, temas globales, GNOME ni servicios del sistema que no
  sean necesarios para la sesión Sway.
- Listas grandes de paquetes de usuario.
- Secretos, claves privadas ni datos personales de emparejamiento.

La config principal (`nixos-config`) decide qué activar y cómo; este repo debe
seguir siendo útil por sí solo (`nix flake check`).

## Principios de diseño

1. **Flake autocontenido**
   - Input propio de `nixpkgs` (`nixos-26.05`).
   - Debe evaluar y pasar `nix flake check` sin depender de `nixos-config`.
   - Los paquetes/overrides se declaran aquí; la config principal solo importa
     los módulos y activa opciones.

2. **Módulos como interfaz**
   - `homeManagerModules.default`: configuración de usuario.
   - `nixosModules.default`: sesión en display manager, portales, XWayland.
   - La config principal añade el input, importa el módulo y activa opciones.

3. **Configuración enlazada directamente**
   - La config vive en `config/` y se enlaza con
     `config.lib.file.mkOutOfStoreSymlink`, usando `localPath`.
   - Editar `config/**` no requiere rebuild ni actualizar el lock.
   - No generar configuración equivalente en el store.

4. **Cambios pequeños e incrementales**
   - Un cambio lógico por commit.
   - No absorber responsabilidades de otros repos.
   - No romper el flujo de trabajo existente del usuario.

## Estructura

```text
.
├── flake.nix                  # outputs: HM, NixOS, checks, formatter, devShell
├── justfile                   # tareas de validación, recarga y lock
├── modules/
│   ├── home-manager.nix       # opciones programs.sway-nix
│   ├── sway.nix               # paquetes, enlaces, activación HM
│   └── nixos.nix              # programs.sway.enable (sesión/portales)
├── config/
│   ├── sway/
│   │   ├── config             # config base + include config.d/*.conf
│   │   ├── config.d/          # secciones: keybindings, waybar, awww, etc.
│   │   ├── salon/             # datos editables del modo salón
│   │   └── scripts/
│   │       ├── actions/       # acciones puntuales (captura, brillo, etc.)
│   │       ├── daemons/       # daemons y watchers de la sesión
│   │       └── helpers/       # utilidades compartidas
│   ├── foot/foot.ini
│   ├── rofi/{config.rasi,theme.rasi}
│   ├── waybar/{config.jsonc,style.css}
│   ├── swayosd/{config.toml,style.css}
│   └── dicons/style.css
├── assets/sounds/             # sonidos de interfaz
├── patches/                   # parches downstream
├── tools/                     # diagnóstico de desarrollo
├── docs/PENDIENTES.md
├── AGENTS.md
└── README.md
```

## Integración con `nixos-config`

- Input: `sway = { url = "git+file:///home/xardec/Proyectos/GitHub/sway"; inputs.nixpkgs.follows = "nixpkgs-stable"; }`.
- HM: el módulo va en `sharedModules`; se activa con
  `programs.sway-nix = { enable = true; localPath = "/home/xardec/Proyectos/GitHub/sway"; };`.
- NixOS: `inputs.sway.nixosModules.default` aporta `programs.sway.enable`,
  la sesión en GDM, portales y XWayland.
- **Cambios en módulos Nix** → commit aquí, luego `nix flake update sway` en
  `nixos-config` y commit del lock.
- **Cambios solo en `config/**`** → no requieren actualizar el lock.

## Convenciones de configuración

### Sway

- `config/sway/config` es mínimo; el resto vive en `config.d/*.conf`.
- El `include config.d/*.conf` está **antes** de que `keybindings.conf` defina
  `$mod`, `$term`, etc. Por eso los archivos nuevos deben usar `Mod4` literal
  (o mover las variables a un archivo que ordene antes). No añadir binds con
  `$mod` sin resolver ese orden.
- Los atajos de teclado viven en `config/sway/config.d/keybindings.conf`.
- Aplicar con `swaymsg reload`.
- `exec` solo se ejecuta al iniciar Sway; si se añade un daemon, hay que
  arrancarlo manualmente en la sesión actual o reiniciar la sesión.
- No usar `wayland.windowManager.sway` de home-manager: generaría su propio
  `~/.config/sway/config` y chocaría con el enlace al repo.

### Waybar

- Config enlazada a `~/.config/waybar`.
- Cambios de `style.css` se recargan solos (`reload_style_on_change`).
- Cambios de `config.jsonc` requieren reiniciar Waybar.
- El proceso real es `.waybar-wrapped`; para reiniciar:
  ```sh
  pkill -f .waybar-wrapped; swaymsg exec waybar
  ```

### Scripts

- Python 3 con stdlib cuando sea posible.
- Shell con `set -euo pipefail`.
- Comentarios y mensajes en español; términos técnicos en inglés si aplica.
- Scripts ejecutables (`chmod +x`).
- Organización bajo `config/sway/scripts/`:
  - `actions/`: ejecuciones puntuales desde atajos o Waybar.
  - `daemons/`: procesos persistentes o watchers.
  - `helpers/`: scripts compartidos (`osd-client.sh`, `ui-sound.sh`, watchdog).
- Al mover scripts, actualizar `config/sway/config.d/`, `config/waybar/`,
  rutas relativas entre scripts y `modules/sway.nix` si corresponde.
- Daemons idempotentes y con lock (`flock`) para evitar duplicados.
- Los daemons que reaccionan a ventanas deben ignorar flotantes, diálogos,
  scratchpad y fullscreen.

### Paquetes

- Paquetes de usuario en `modules/sway.nix` (`home.packages`).
- Integración de sistema en `modules/nixos.nix`.
- Overrides justificados en el módulo (p. ej. awww con AVIF + dav1d).
- No hardcodear rutas de `/nix/store` en configuración.

## Flujo de trabajo y commits

- Revisar siempre `git status` antes de tocar nada.
- **Preservar cambios locales del usuario**: no commitear archivos ajenos.
  Usar staging parcial (`git add -p` o parche manual) si hace falta.
- Commits con Conventional Commits en español:
  - `feat(sway): ...`
  - `fix(waybar): ...`
  - `refactor(kdeconnect): ...`
  - `docs: ...`
  - `chore: ...`
  - `style: ...`
- Un commit por cambio lógico.
- No commitear secretos, claves privadas ni `~/.config/{gsconnect,kdeconnect}`.
- `__pycache__/`, `*.pyc` y `*.bk` están ignorados.

### Actualizar el lock en `nixos-config`

1. Commit del cambio en `sway`.
2. Si el árbol de `sway` tiene cambios locales, hacer `git stash push` temporal.
3. En `nixos-config`: `nix flake update sway`.
4. Restaurar el stash de `sway`.
5. Commitear **solo** el hunk de `sway` en `flake.lock`, sin mezclar cambios
   pendientes del usuario.

## Verificación

Antes de commitear:

```sh
nix flake check
find config/sway/scripts -name '*.py' -type f -print0 | xargs -0 python3 -m py_compile
find config/sway/scripts -name '*.sh' -type f -print0 | xargs -0 bash -n
sh -n tools/detectar-apps.sh
sway --validate --config config/sway/config
```

En `nixos-config` (si se tocaron módulos):

```sh
nix flake check --no-build --no-write-lock-file --offline
```

Pruebas manuales cuando aplique:

- `swaymsg reload` y probar atajos.
- Reiniciar Waybar si cambió `config.jsonc`.
- Probar el daemon de ventanas nuevas con una terminal temporal y limpiar.
- Para KDE Connect, revisar `~/.local/state/kdeconnect-sync/last.log`.

## Quirks conocidos

- **awww**: es el sucesor de swww. El paquete se compila con `avif` + `dav1d`;
  el script acepta `.avif` y `.svg`.
- **Zenity**: `zenity --file-selection` abre la ventana del portal
  `xdg-desktop-portal-gtk`, no una ventana con app_id `zenity`. Las reglas de
  flotado cubren ambos.
- **Portales**: `config.d/env.conf` exporta el entorno Wayland a D-Bus/systemd
  al iniciar Sway. Sin eso, los portales fallan con `cannot open display`.
- **Ventanas nuevas**: el daemon espera 0.2 s para que Sway marque flotantes y
  no las mueve. Mueve solo ventanas tiling nuevas y enfoca el workspace destino.
- **KDE Connect**: GSConnect sigue siendo exclusivo de GNOME. La identidad TLS y
  los dispositivos se comparten add-only; GSConnect es la fuente de verdad de
  las claves. GSConnect carga dispositivos al iniciar GNOME, así que la
  sincronización se hace en activación y al iniciar Sway.
- **Maximize**: Sway no implementa maximize; se usa fullscreen (`Mod+F`).
- **Modo salón**: los datos editables viven en `config/sway/salon/` y los lee
  `config/sway/scripts/daemons/salon_mode.py`.

## No hacer

- No añadir `wayland.windowManager.sway` ni generar `~/.config/sway/config`.
- No copiar configuración al store ni romper el enlace directo al repo.
- No commitear cambios locales del usuario ni claves.
- No añadir paquetes o servicios fuera del alcance de Sway sin justificarlo.
- No cambiar el orden de `config.d` ni usar variables de Sway en archivos que
  se cargan antes de `keybindings.conf` sin ajustar el orden.

## Checklist para agentes

1. Leer este archivo y los archivos relevantes de `config/` o `modules/`.
2. Revisar `git status` y preservar cambios locales.
3. Hacer el cambio mínimo necesario.
4. Validar con los comandos de la sección **Verificación**.
5. Commitear solo los archivos previstos.
6. Si se tocaron módulos Nix, actualizar el lock de `nixos-config` y commitearlo
   por separado.
