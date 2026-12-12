# The app: nix build, nix run.
{ pkgs }:

let
  inherit (pkgs) lib;
  raven = import ./raven.nix { inherit pkgs; };
  python = pkgs.python312.withPackages (ps: [ ps.certifi ps.platformdirs ]);
  runtimeLibs = with pkgs; [ vulkan-loader wayland libxkbcommon libdecor libx11 ];
  version = (builtins.fromTOML (builtins.readFile ./pyproject.toml)).project.version;
in
pkgs.stdenv.mkDerivation {
  pname = "meeting-minutes";
  inherit version;

  src = lib.fileset.toSource {
    root = ./.;
    fileset = lib.fileset.unions [
      (lib.fileset.fileFilter (f: f.hasExt "py" && f.name != "start.py") ./.)
      ./pyproject.toml
      ./assets
    ];
  };

  nativeBuildInputs = [ pkgs.makeWrapper ];
  dontBuild = true;

  installPhase = ''
    runHook preInstall
    app=$out/share/meeting-minutes
    mkdir -p $app $out/bin
    cp -r . $app
    rm -rf $app/tests $app/packaging $app/assets/meeting-minutes.icns $app/assets/meeting-minutes.ico
    makeWrapper ${python}/bin/python3.12 $out/bin/meeting-minutes \
      --add-flags "-X utf8 -W ignore::SyntaxWarning -B $app/main.py" \
      --set RAVEN_LIBRARY ${raven}/lib/libraven.so \
      --prefix PYTHONPATH : ${raven}/lib/python \
      --set HUNSPELL_LIBRARY ${lib.getLib pkgs.hunspell}/lib/libhunspell-1.7.so \
      --set RAVEN_PDFIUM ${pkgs.pdfium}/lib/libpdfium.so \
      --prefix LD_LIBRARY_PATH : ${lib.makeLibraryPath runtimeLibs} \
      --prefix PATH : ${lib.makeBinPath [ pkgs.typst pkgs.kdePackages.kdialog ]}
    install -Dm644 assets/meeting-minutes.png $out/share/icons/hicolor/512x512/apps/meeting-minutes.png
    runHook postInstall
  '';

  postInstall = ''
    install -Dm644 ${pkgs.writeText "meeting-minutes.desktop" ''
      [Desktop Entry]
      Type=Application
      Name=Meeting Minutes
      Exec=meeting-minutes
      Icon=meeting-minutes
      Categories=Office;
    ''} $out/share/applications/meeting-minutes.desktop
  '';

  meta = {
    description = "Capture and summarize meeting minutes, in Arabic";
    mainProgram = "meeting-minutes";
    platforms = [ "x86_64-linux" "aarch64-linux" ];
  };
}
