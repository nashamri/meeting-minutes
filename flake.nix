{
  description = "Meeting minutes, a native Raven app with Arabic support";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs =
    { self, nixpkgs }:
    let
      # macOS is not supported yet
      systems = [ "x86_64-linux" "aarch64-linux" ];
      forEach = f: nixpkgs.lib.genAttrs systems (system: f nixpkgs.legacyPackages.${system});
    in
    {
      # nix build / nix run: the app
      packages = forEach (pkgs: rec {
        meeting-minutes = import ./package.nix { inherit pkgs; };
        default = meeting-minutes;
      });

      # nix develop: the same shell as shell.nix (Raven with the patches of patches/, Python, uv, typst)
      devShells = forEach (pkgs: {
        default = import ./shell.nix { inherit pkgs; };
      });
    };
}
