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

  # Fuente de Waybar (Cascadia Code parcheada con Nerd Fonts).
  fonts.packages = [ pkgs.nerd-fonts.caskaydia-cove ];
}
