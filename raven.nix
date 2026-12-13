# Raven, pinned, with the Arabic fixes of patches/ (see README.md); used by shell.nix and flake.nix.
{ pkgs }:

pkgs.stdenv.mkDerivation {
  pname = "raven-arabic";
  version = "0.3.1";
  # the pin is shared with packaging/windows/build.sh
  src = pkgs.fetchFromGitHub (pkgs.lib.importJSON ./packaging/raven.json);
  patches = [ ./patches/raven-arabic.patch ./patches/raven-harfbuzz.patch ./patches/raven-wrap.patch ./patches/raven-zspell.patch ./patches/raven-datepick.patch ./patches/raven-dragtip.patch ./patches/raven-pdflinks.patch ./patches/raven-scrollbars.patch ./patches/raven-menu.patch ];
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
}
