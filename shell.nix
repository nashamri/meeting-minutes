{ pkgs ? import <nixpkgs> { } }:

let
  inherit (pkgs) lib;
  raven = import ./raven.nix { inherit pkgs; };

  runtimeLibs = with pkgs; [
    vulkan-loader
    wayland
    libxkbcommon
    libdecor
    libx11
  ];
in
pkgs.mkShell {
  packages = [ pkgs.python312 pkgs.uv pkgs.typst pkgs.kdePackages.kdialog ];

  LD_LIBRARY_PATH = lib.makeLibraryPath runtimeLibs;
  RAVEN_LIBRARY = "${raven}/lib/libraven.so";
  PYTHONPATH = "${raven}/lib/python";
  HUNSPELL_LIBRARY = "${lib.getLib pkgs.hunspell}/lib/libhunspell-1.7.so";
  RAVEN_PDFIUM = "${pkgs.pdfium}/lib/libpdfium.so";
  UV_PYTHON_DOWNLOADS = "never";
  UV_PYTHON = "${pkgs.python312}/bin/python3.12";
}
