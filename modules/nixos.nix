{ pkgs, ... }:

{
  # Sesión Sway en el display manager + integración de portales/sesión.
  programs.sway = {
    enable = true;
    extraPackages = with pkgs; [
      brightnessctl
      foot
      grim
      playerctl
      slurp
    ];
  };

  # Portal de screencast (compartir pantalla en OBS/videollamadas).
  xdg.portal.wlr = {
    enable = true;
    settings.screencast = {
      chooser_type = "dmenu";
      chooser_cmd = "${pkgs.rofi}/bin/rofi -dmenu -p 'Select a source to share:'";
    };
  };
}
