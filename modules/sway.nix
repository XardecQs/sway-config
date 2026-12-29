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

  # swayosd 0.3.1 descentra el bloque icono+texto al calcular el margen en
  # realize; el parche centra el contenido completo en custom_message.
  swayosd = pkgs.swayosd.overrideAttrs (old: {
    patches = (old.patches or [ ]) ++ [ ../patches/swayosd-custom-message-center.patch ];
  });

  dicons = pkgs.stdenv.mkDerivation {
    pname = "dicons";
    version = "unstable-2026-11-24";

    src = pkgs.fetchFromGitHub {
      owner = "maydayv7";
      repo = "dicons";
      rev = "7d1c222355722cbefb207d93c94584af4d8bc2be";
      hash = "sha256-sBn340H9ze6Z8jeVrWFCbjZiqD6USTdziQnMnOu0YuU=";
    };

    strictDeps = true;
    doCheck = true;

    nativeBuildInputs = with pkgs; [
      cmake
      ninja
      pkg-config
      wrapGAppsHook4
    ];

    buildInputs = with pkgs; [
      glib
      gtk4
      gtk4-layer-shell
    ];

    preFixup = ''
      gappsWrapperArgs+=(--suffix PATH : "${pkgs.xdg-terminal-exec}/bin")
    '';

    meta.mainProgram = "dicons";
  };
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
        dicons
        pkgs.waybar
        pkgs.wl-clipboard
        pkgs.zenity

        (pkgs.writeShellScriptBin "kdeconnect-sync" ''
          exec ${pkgs.python3}/bin/python3 "$HOME/.config/sway/scripts/daemons/kdeconnect_sync.py" "$@"
        '')
      ];

      file = {
        ".config/sway".source = config.lib.file.mkOutOfStoreSymlink "${cfg.localPath}/config/sway";

        ".config/foot".source = config.lib.file.mkOutOfStoreSymlink "${cfg.localPath}/config/foot";

        ".config/rofi".source = config.lib.file.mkOutOfStoreSymlink "${cfg.localPath}/config/rofi";

        ".config/swayosd".source = config.lib.file.mkOutOfStoreSymlink "${cfg.localPath}/config/swayosd";

        ".config/waybar".source = config.lib.file.mkOutOfStoreSymlink "${cfg.localPath}/config/waybar";

        ".config/dicons/style.css".source =
          config.lib.file.mkOutOfStoreSymlink "${cfg.localPath}/config/dicons/style.css";

        ".local/share/sounds/modern-minimal-ui-sounds".source =
          config.lib.file.mkOutOfStoreSymlink "${cfg.localPath}/assets/sounds/modern-minimal-ui-sounds";

        ".local/share/icons/hicolor/index.theme".source =
          "${pkgs.hicolor-icon-theme}/share/icons/hicolor/index.theme";
      };

      activation.kdeconnectSync = lib.hm.dag.entryAfter [ "writeBoundary" ] ''
        ${pkgs.python3}/bin/python3 "${cfg.localPath}/config/sway/scripts/daemons/kdeconnect_sync.py" --quiet || true
      '';
    };

    gtk.gtk4.extraConfig = {
      "gtk-theme-name" = "adw-gtk3-dark";
      "gtk-application-prefer-dark-theme" = 1;
      "gtk-icon-theme-name" = "definitivo";
    };

    dconf.settings = {
      "org/gnome/desktop/sound" = {
        event-sounds = true;
        theme-name = "modern-minimal-ui-sounds";
      };

      "dev/maydayv7/dicons" = {
        directory = "";
        folders-first = true;
        grid-density = "normal";
        icon-size = 48;
        show-thumbnails = true;
        show-trash = true;
        sort-direction = "ascending";
        sort-field = "name";
      };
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
            ExecStart = "${cfg.localPath}/config/sway/scripts/helpers/swayosd_watchdog.sh";
          };
        };

        dicons = {
          Unit = {
            Description = "Wayland Desktop Icons";
            StartLimitIntervalSec = 0;
            ConditionEnvironment = "WAYLAND_DISPLAY";
          };
          Service = {
            Type = "exec";
            ExecStart = "${dicons}/bin/dicons";
            KillMode = "process";
            Restart = "on-failure";
            RestartSec = 2;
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
