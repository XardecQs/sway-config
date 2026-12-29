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

  # swayosd 0.3.1 calcula el margen del texto en realize usando la anchura del
  # icono; en el primer OSD esa anchura aún es 0 y el texto queda descentrado.
  # Fijamos el margen al construir el label y forzamos el tamaño del icono.
  swayosd = pkgs.swayosd.overrideAttrs (old: {
    postPatch = (old.postPatch or "") + ''
      substituteInPlace src/server/osd_window.rs \
        --replace-fail 'icon.allocation().width()' 'ICON_SIZE' \
        --replace-fail 'let box_spacing = self.container.spacing();' 'let box_spacing = self.container.spacing(); label.set_margin_end(ICON_SIZE + box_spacing);' \
        --replace-fail '..set_pixel_size(ICON_SIZE);' '..set_pixel_size(ICON_SIZE); ..set_size_request(ICON_SIZE, ICON_SIZE);'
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

    systemd.user = {
      services = {
        swayosd-server = {
          Unit = {
            Description = "SwayOSD server";
            StartLimitIntervalSec = 0;
          };
          Service = {
            ExecStart = "${swayosd}/bin/swayosd-server";
            Restart = "on-failure";
            RestartSec = 1;
          };
        };

        swayosd-watchdog = {
          Unit.Description = "Watchdog de SwayOSD";
          Service = {
            Type = "oneshot";
            ExecStart = "${cfg.localPath}/config/sway/scripts/swayosd_watchdog.sh";
          };
        };
      };

      timers.swayosd-watchdog = {
        Unit.Description = "Comprobar la respuesta de SwayOSD";
        Timer = {
          OnBootSec = "20s";
          OnUnitActiveSec = "10s";
          AccuracySec = "2s";
          Unit = "swayosd-watchdog.service";
        };
        Install.WantedBy = [ "timers.target" ];
      };
    };
  };
}
