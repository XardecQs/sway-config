{
  config,
  lib,
  pkgs,
  ...
}:

let
  cfg = config.programs.sway-nix;
in
{
  config = lib.mkIf cfg.enable {
    home.packages = [ pkgs.sway ];

    programs.foot.enable = true;

    home.file.".config/sway".source =
      config.lib.file.mkOutOfStoreSymlink "${cfg.localPath}/config/sway";
  };
}
