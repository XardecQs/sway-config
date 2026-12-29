{
  config,
  lib,
  pkgs,
  ...
}:

let
  cfg = config.programs.sway-nix;

  # awww no habilita AVIF por defecto; image/avif-native usa dav1d.
  awww = pkgs.awww.overrideAttrs (old: {
    cargoBuildFeatures = (old.cargoBuildFeatures or [ ]) ++ [ "avif" ];
    buildInputs = (old.buildInputs or [ ]) ++ [ pkgs.dav1d ];
  });

  # swayosd 0.3.1 calcula el margen del texto con la anchura del icono en
  # realize; en el primer OSD esa anchura aún es 0 y el texto queda descentrado.
  swayosd = pkgs.swayosd.overrideAttrs (old: {
    postPatch = (old.postPatch or "") + ''
      substituteInPlace src/server/osd_window.rs \
        --replace-fail 'icon.allocation().width()' 'ICON_SIZE'
    '';
  });
in
{
  config = lib.mkIf cfg.enable {
    programs.foot.enable = true;

    home = {
      packages = [
        awww
        pkgs.cliphist
        pkgs.kdePackages.kdeconnect-kde
        pkgs.pavucontrol
        pkgs.python3
        pkgs.rofi
        pkgs.sway
        swayosd
        pkgs.waybar
        pkgs.wl-clipboard
        pkgs.zenity

        (pkgs.writeShellScriptBin "kdeconnect-sync" ''
          exec ${pkgs.python3}/bin/python3 "$HOME/.config/sway/scripts/kdeconnect_sync.py" "$@"
        '')
      ];

      file = {
        ".config/sway".source = config.lib.file.mkOutOfStoreSymlink "${cfg.localPath}/config/sway";

        ".config/foot".source = config.lib.file.mkOutOfStoreSymlink "${cfg.localPath}/config/foot";

        ".config/rofi".source = config.lib.file.mkOutOfStoreSymlink "${cfg.localPath}/config/rofi";

        ".config/swayosd".source = config.lib.file.mkOutOfStoreSymlink "${cfg.localPath}/config/swayosd";

        ".config/waybar".source = config.lib.file.mkOutOfStoreSymlink "${cfg.localPath}/config/waybar";
      };

      activation.kdeconnectSync = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
        ${pkgs.python3}/bin/python3 "${cfg.localPath}/config/sway/scripts/kdeconnect_sync.py" --quiet || true
      '';
    };
  };
}
