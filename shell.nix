{ pkgs ? import <nixpkgs> { } }:

let
  inherit (pkgs) lib;

  # Raven, pinned, with the Arabic fixes in patches/ (see README.md).
  raven = pkgs.stdenv.mkDerivation {
    pname = "raven-arabic";
    version = "0.3.1";
    # the pin is shared with packaging/windows/build.sh
    src = pkgs.fetchFromGitHub (lib.importJSON ./packaging/raven.json);
    patches = [ ./patches/raven-arabic.patch ./patches/raven-harfbuzz.patch ./patches/raven-wrap.patch ./patches/raven-zspell.patch ];
    nativeBuildInputs = [ pkgs.cmake pkgs.ninja pkgs.pkg-config ];
    buildInputs = [ pkgs.libx11 pkgs.vulkan-headers pkgs.harfbuzz ];
    cmakeFlags = [
      "-DRAVEN_BUILD_SHARED=ON"
      "-DRAVEN_WITH_HARFBUZZ=ON"
      "-DRAVEN_BUILD_EXAMPLES=OFF"
      "-DRAVEN_BUILD_TESTS=OFF"
      "-DRAVEN_BUILD_TOOLS=OFF"
    ];
    postInstall = ''
      install -Dm644 $src/bindings/python/raven.py $out/lib/python/raven.py
    '';
    # the Vulkan, Wayland and keyboard libraries are opened when the program starts
    dontPatchELF = true;
  };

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
  UV_PYTHON_DOWNLOADS = "never";
  UV_PYTHON = "${pkgs.python312}/bin/python3.12";
}
