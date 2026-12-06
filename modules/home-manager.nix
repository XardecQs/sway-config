{ lib, ... }:

{
  imports = [ ./sway.nix ];

  options.programs.sway-nix = {
    enable = lib.mkEnableOption "Sway (configuración autocontenida)";

    localPath = lib.mkOption {
      type = lib.types.str;
      description = ''
        Ruta absoluta al repo sway-nix. La configuración se enlaza directamente
        desde ahí (sin pasar por el store) para editar y recargar al instante.
      '';
      example = "/home/usuario/Proyectos/GitHub/sway";
    };
  };
}
