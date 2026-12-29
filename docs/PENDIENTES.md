# Pendientes

## Agente polkit para Sway

- **Estado:** pendiente (creado 2026-12-26).
- **Motivo:** en Sway no hay agente de autenticación polkit, así que cualquier
  `pkexec` que requiera autorización interactiva falla con
  `Error executing command as another user: Not authorized`. GameMode ya no
  depende de esto porque sus acciones (`com.feralinteractive.GameMode.*`) se
  autorizan con una regla de polkit en `nixos-config`
  (`modules/nixos/desktop/steam.nix`), pero otros programas que usen polkit sí
  lo necesitarán.

### Cómo aplicarlo

1. Añadir un agente a `home.packages` en `modules/sway.nix`. Opciones:
   - `pkgs.polkit_gnome` (binario `polkit-gnome-authentication-agent-1`).
   - `pkgs.lxqt.lxqt-policykit` (binario `lxqt-policykit-agent`).
   - `pkgs.hyprpolkitagent` (Wayland nativo).
2. Arrancarlo al iniciar Sway con un `exec` en un
   `config/sway/config.d/*.conf` nuevo (por ejemplo `polkit.conf`), sin usar
   variables de Sway (`$mod`, etc.) porque `config.d` se incluye antes de
   `keybindings.conf`.
3. Validar con `sway --validate --config config/sway/config` y `nix flake check`.
4. Recargar la sesión (el `exec` solo corre al iniciar Sway) y probar con un
   `pkexec` cualquiera.

### Notas

- No es necesario para `gamemode`/`jugar.sh`: la regla de polkit del admin en
  `nixos-config` ya permite `cpugovctl`, `gpuclockctl`, `cpucorectl` y
  `procsysctl` sin prompt ni agente.
- Si se añade el agente, conviene revisar que no pida contraseña al iniciar el
  juego (la regla de GameMode devuelve `YES` y no debería llegar al agente).
