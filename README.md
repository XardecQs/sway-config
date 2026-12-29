# sway

Configuración [Sway](https://swaywm.org/) autocontenida para home-manager.

## Uso

Añadir el flake como input y cargar su módulo:

```nix
{
  inputs.sway.url = "git+file:///home/xardec/Proyectos/GitHub/sway";
  inputs.sway.inputs.nixpkgs.follows = "nixpkgs-stable";

  # ...
  sharedModules = [ inputs.sway.homeManagerModules.default ];

  programs.sway-nix = {
    enable = true;
    localPath = "/home/xardec/Proyectos/GitHub/sway";
  };
}
```

## Enlace directo

`localPath` apunta al repo y el módulo crea
`~/.config/sway -> <localPath>/config/sway` con
`config.lib.file.mkOutOfStoreSymlink`. Los cambios en `config/**` se ven al
instante, sin rebuild de Nix.

## Estructura

| Ruta | Descripción |
|------|-------------|
| `flake.nix` | Flake autocontenido (`nixpkgs`, módulos, checks y formatter). |
| `justfile` | Tareas de formato, lint, validación, recarga y lock. |
| `modules/home-manager.nix` | Opción `programs.sway-nix`. |
| `modules/sway.nix` | Paquetes, overrides y enlaces de home-manager. |
| `modules/nixos.nix` | Sesión Sway, portales y paquetes del sistema. |
| `config/sway/config` | Configuración base de Sway (`include config.d/*.conf`). |
| `config/sway/config.d/` | Secciones de Sway: atajos, waybar, OSD, salón, etc. |
| `config/sway/salon/` | Listas editables del modo salón (`high-res-apps.conf`, `salon-autostart.conf`). |
| `config/sway/scripts/actions/` | Acciones puntuales: captura, brillo, portapapeles, fondo, salida. |
| `config/sway/scripts/daemons/` | Daemons y watchers de la sesión. |
| `config/sway/scripts/helpers/` | Utilidades compartidas (`osd-client.sh`, `ui-sound.sh`, watchdog). |
| `config/foot/` | Configuración de la terminal foot. |
| `config/rofi/` | Configuración y tema de rofi. |
| `config/waybar/` | Barra superior. |
| `config/swayosd/` | OSD de volumen, brillo y mensajes. |
| `config/dicons/` | Estilo de los iconos de escritorio. |
| `assets/sounds/` | Sonidos de interfaz Modern Minimal UI. |
| `patches/` | Parches downstream aplicados a paquetes. |
| `tools/` | Utilidades de diagnóstico para desarrollo. |
| `docs/PENDIENTES.md` | Tareas y notas pendientes. |

## Desarrollo

```sh
just              # lista las tareas
just ci           # formato, lint, scripts, Sway y flake
just check-scripts
just check-sway
just flake-check
just reload       # swaymsg reload
just waybar-restart
```

Para commitear, prepara primero los archivos con `git add` y usa
`just commit "tipo(scope): mensaje"`. Si el cambio toca módulos Nix, actualiza
el lock en `nixos-config` con `just update-flake` o `just bump "mensaje"`.
