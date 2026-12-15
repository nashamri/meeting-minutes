#!/usr/bin/env bash
# Builds dist/meeting-minutes-macos-arm64.zip (with "Meeting Minutes.app") on a Mac with Apple Silicon (macOS 12 or later;
# Xcode's command line tools, and Homebrew's cmake, ninja and pkg-config): the app, a standalone Python and its packages,
# typst, PDFium, and Raven (Cocoa and Metal) and Hunspell built here. The app is signed ad hoc, not by an Apple developer.
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
cd "$root"

[ "$(uname -s)" = Darwin ] && [ "$(uname -m)" = arm64 ] || { echo "this builds on a Mac with Apple Silicon"; exit 1; }
export MACOSX_DEPLOYMENT_TARGET=12.0

harfbuzz_version=14.5.1  # the one of flake.lock's nixpkgs
harfbuzz_sha256=7e2fa4e8c7c98e8d8140671f5772542afaaa6acccfbd746506886b6d85f7f8d6
hunspell_version=1.7.5  # the one of nixpkgs (Linux and Windows)
hunspell_sha256=833ee0cb129f7b933def265ea907f9ba4d0cfc5b52d838678eafceeec1adaa53

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
bundle=$work/"Meeting Minutes.app"
res=$bundle/Contents/Resources
mkdir -p "$bundle/Contents/MacOS" "$res/app" "$res/raven" "$res/site-packages" "$work/hb" "$work/prefix/lib/pkgconfig" dist

# --- Raven, with HarfBuzz inside ----------------------------------------------
echo "== libraven.dylib"
rev=$(python3 -c 'import json,sys; print(json.load(open("packaging/raven.json"))["rev"])')
mkdir "$work/raven-src"
curl -fsSL "https://github.com/oscar-soirey/Raven/archive/$rev.tar.gz" | tar -xz -C "$work/raven-src" --strip-components=1
for patch in patches/*.patch; do
	(cd "$work/raven-src" && git init -q 2>/dev/null; git apply "$root/$patch")
done
test -f "$work/raven-src/src/render/shape.c" && grep -q rvn_text_fit "$work/raven-src/src/render/font.c" && grep -q Rspell_set_checker "$work/raven-src/src/platform/spell.c" || { echo "the patches did not apply"; exit 1; }
curl -fsSL -o "$work/harfbuzz.tar.xz" "https://github.com/harfbuzz/harfbuzz/releases/download/$harfbuzz_version/harfbuzz-$harfbuzz_version.tar.xz"
echo "$harfbuzz_sha256  $work/harfbuzz.tar.xz" | shasum -a 256 -c --quiet
tar -xf "$work/harfbuzz.tar.xz" -C "$work/hb" --strip-components=1
c++ -c -O2 -fPIC -std=c++17 -fno-exceptions -fno-rtti "$work/hb/src/harfbuzz.cc" -o "$work/prefix/harfbuzz.o"
ar rcs "$work/prefix/lib/libharfbuzz.a" "$work/prefix/harfbuzz.o"
cat > "$work/prefix/lib/pkgconfig/harfbuzz.pc" <<EOT
Name: harfbuzz
Description: HarfBuzz built here
Version: $harfbuzz_version
Cflags: -I$work/hb/src
Libs: -L$work/prefix/lib -lharfbuzz -lc++
EOT
PKG_CONFIG_LIBDIR=$work/prefix/lib/pkgconfig cmake -S "$work/raven-src" -B "$work/build" -G Ninja \
	-DCMAKE_BUILD_TYPE=Release -DCMAKE_OSX_ARCHITECTURES=arm64 -DCMAKE_OSX_DEPLOYMENT_TARGET=12.0 \
	-DRAVEN_BUILD_SHARED=ON -DRAVEN_BUILD_EXAMPLES=OFF -DRAVEN_BUILD_TESTS=OFF -DRAVEN_BUILD_TOOLS=OFF \
	-DRAVEN_BUILD_WEB=OFF -DRAVEN_BACKEND_VULKAN=OFF -DRAVEN_WITH_HARFBUZZ=ON > "$work/configure.log" 2>&1 \
	|| { tail -40 "$work/configure.log"; exit 1; }
cmake --build "$work/build" > "$work/build.log" 2>&1 || { tail -60 "$work/build.log"; exit 1; }
cp "$(find "$work/build" -name 'libraven*.dylib' -type f | head -1)" "$res/raven/libraven.dylib"
# the library is found by the path the launcher gives, not by where it was built
install_name_tool -id @rpath/libraven.dylib "$res/raven/libraven.dylib"
cp "$work/raven-src/bindings/python/raven.py" "$res/raven/"
cp "$work/raven-src/LICENSE" "$res/raven/LICENSE.txt"

# --- Hunspell -----------------------------------------------------------------
echo "== libhunspell.dylib"
curl -fsSL -o "$work/hunspell.tar.gz" "https://github.com/hunspell/hunspell/archive/v$hunspell_version.tar.gz"
echo "$hunspell_sha256  $work/hunspell.tar.gz" | shasum -a 256 -c --quiet
mkdir "$work/hunspell"
tar -xzf "$work/hunspell.tar.gz" -C "$work/hunspell" --strip-components=1
[ -f "$work/hunspell/src/hunspell/hunvisapi.h" ] || cp "$work/hunspell/src/hunspell/hunvisapi.h.in" "$work/hunspell/src/hunspell/hunvisapi.h"
c++ -dynamiclib -fPIC -O2 -std=c++17 -DBUILDING_LIBHUNSPELL -install_name @rpath/libhunspell.dylib \
	"$work"/hunspell/src/hunspell/*.cxx -o "$res/app/libhunspell.dylib"
cp "$work/hunspell/license.hunspell" "$res/app/LICENSE.hunspell.txt"

# --- Python (a standalone build) and the packages of uv.lock --------------------
echo "== Python and packages"
UV_PYTHON_INSTALL_DIR="$work/pythons" uv python install -q 3.12
cp -rL "$work"/pythons/cpython-3.12.*-macos-aarch64-none "$res/python"
uv export --frozen --no-dev --no-hashes --no-annotate --no-header -q > "$work/requirements.txt"
UV_PYTHON_DOWNLOADS=never uv pip install -q --no-deps --python "$res/python/bin/python3.12" \
	--target "$res/site-packages" -r "$work/requirements.txt"
rm -rf "$res"/python/lib/python3.12/{test,idlelib,tkinter,turtledemo,ensurepip} "$res"/python/share "$res"/python/lib/itcl* "$res"/python/lib/tcl* "$res"/python/lib/tk*
find "$res" -depth \( -name __pycache__ -o -name tests \) -type d -exec rm -rf {} +

# --- typst, PDFium ------------------------------------------------------------
echo "== typst and pdfium"
scripts/fetch-typst.sh aarch64-apple-darwin > /dev/null
mkdir -p "$res/app/vendor/typst/macos"
cp vendor/typst/macos/typst "$res/app/vendor/typst/macos/"
scripts/fetch-pdfium.sh macos > /dev/null
cp vendor/pdfium/macos/libpdfium.dylib "$res/app/"
cp vendor/pdfium/macos/LICENSE "$res/app/LICENSE.pdfium.txt"

# --- the app ------------------------------------------------------------------
echo "== app"
cp *.py pyproject.toml "$res/app/"  # every module of the app: a list here would go stale
cp -r assets "$res/app/"
rm -f "$res"/app/assets/*.ico "$res"/app/assets/*.icns
cp assets/meeting-minutes.icns "$res/meeting-minutes.icns"
version=$(grep -m1 '^version' pyproject.toml | sed 's/.*"\(.*\)".*/\1/')
cat > "$bundle/Contents/Info.plist" <<EOT
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
	<key>CFBundleName</key><string>محاضر الاجتماعات</string>
	<key>CFBundleDisplayName</key><string>محاضر الاجتماعات</string>
	<key>CFBundleIdentifier</key><string>io.github.nashamri.meeting-minutes</string>
	<key>CFBundleExecutable</key><string>meeting-minutes</string>
	<key>CFBundleIconFile</key><string>meeting-minutes</string>
	<key>CFBundlePackageType</key><string>APPL</string>
	<key>CFBundleVersion</key><string>$version</string>
	<key>CFBundleShortVersionString</key><string>$version</string>
	<key>CFBundleDevelopmentRegion</key><string>ar</string>
	<key>CFBundleLocalizations</key><array><string>ar</string><string>en</string></array>
	<key>LSMinimumSystemVersion</key><string>12.0</string>
	<key>NSHighResolutionCapable</key><true/>
	<key>NSPrincipalClass</key><string>NSApplication</string>
</dict>
</plist>
EOT
printf 'APPL????' > "$bundle/Contents/PkgInfo"
cc -O2 -arch arm64 -mmacosx-version-min=12.0 packaging/macos/launcher.c -o "$bundle/Contents/MacOS/meeting-minutes"

# --- signing: ad hoc (an arm64 Mac runs no code without a signature) -------------
echo "== codesign"
find "$bundle" -type f | while read -r file; do
	if file "$file" | grep -q 'Mach-O'; then codesign --force --sign - "$file" > /dev/null 2>&1 || { echo "cannot sign $file"; exit 1; }; fi
done
codesign --force --sign - "$bundle" > /dev/null
codesign --verify --strict "$bundle"

rm -f dist/meeting-minutes-macos-arm64.zip
ditto -c -k --keepParent "$bundle" dist/meeting-minutes-macos-arm64.zip
rm -rf dist/macos && mkdir -p dist/macos && cp -R "$bundle" dist/macos/
echo "== done"
du -sh dist/meeting-minutes-macos-arm64.zip
