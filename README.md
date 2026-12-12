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
`config.lib.file.mkOutOfStoreSymlink`. Los cambios en `config/sway/**` se ven
al instante, sin rebuild de Nix.

## Estructura

| Ruta | Descripción |
|------|-------------|
| `justfile` | Tareas de formato, lint, validación y recarga. |
| `flake.nix` | Flake autocontenido (input `nixpkgs`, checks y formatter). |
| `modules/home-manager.nix` | Opción `programs.sway-nix`. |
| `modules/sway.nix` | Paquete, foot y enlace de la configuración. |
| `config/sway/config` | Configuración por defecto de Sway. |
