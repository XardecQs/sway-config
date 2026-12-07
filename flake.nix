{
  description = "Configuración Sway autocontenida (home-manager)";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.05";

  outputs =
    { self, nixpkgs }:
    let
      inherit (nixpkgs) lib;

      supportedSystems = [ "x86_64-linux" ];
      forAllSystems = f: lib.genAttrs supportedSystems (system: f nixpkgs.legacyPackages.${system});
    in
    {
      homeManagerModules = {
        default = ./modules/home-manager.nix;
        sway-nix = ./modules/home-manager.nix;
      };

      nixosModules = {
        default = ./modules/nixos.nix;
        sway-nix = ./modules/nixos.nix;
      };

      formatter = forAllSystems (pkgs: pkgs.nixfmt);

      checks = forAllSystems (pkgs: {
        formatting =
          pkgs.runCommand "sway-nix-formatting"
            {
              nativeBuildInputs = [ pkgs.nixfmt ];
            }
            ''
              cd ${self}
              nixfmt --check $(find . -name '*.nix' -type f)
              touch $out
            '';

        statix =
          pkgs.runCommand "sway-nix-statix"
            {
              nativeBuildInputs = [ pkgs.statix ];
            }
            ''
              cd ${self}
              statix check .
              touch $out
            '';

        deadnix =
          pkgs.runCommand "sway-nix-deadnix"
            {
              nativeBuildInputs = [ pkgs.deadnix ];
            }
            ''
              cd ${self}
              deadnix --fail .
              touch $out
            '';
      });

      devShells = forAllSystems (pkgs: {
        default = pkgs.mkShell {
          packages = with pkgs; [
            deadnix
            nixfmt
            statix
          ];
        };
      });
    };
}
