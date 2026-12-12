#!/usr/bin/env bash
# Builds dist/meeting-minutes-x86_64.AppImage on Linux (needs Nix): the app, a standalone Python
# and its packages, typst, and Raven and Hunspell compiled with zig cc against glibc 2.28, so
# that it runs on any distribution from 2018 on. The Vulkan, Wayland and keyboard libraries and
# the graphics drivers are the ones of the system.
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
cd "$root"

if [ -z "${IN_SHELL:-}" ]; then
	exec nix-shell -p zig cmake ninja pkg-config git curl uv python312 --run "IN_SHELL=1 '$root/packaging/linux/build.sh'"
fi

target=x86_64-linux-gnu.2.28
appimagetool_url=https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
app=$work/AppDir
mkdir -p "$app/usr/app" "$app/usr/raven" "$app/usr/site-packages" "$work/bin" "$work/hb" "$work/prefix/lib/pkgconfig" dist

for tool in "cc:cc -target $target" "cxx:c++ -target $target" "ar:ar" "ranlib:ranlib"; do
	printf '#!/bin/sh\nexec zig %s "$@"\n' "${tool#*:}" > "$work/bin/${tool%%:*}"
	chmod +x "$work/bin/${tool%%:*}"
done

# --- Raven, with HarfBuzz inside ----------------------------------------------
echo "== libraven.so"
source=$(nix-build --no-out-link -E "with import <nixpkgs> {}; fetchFromGitHub (lib.importJSON $root/packaging/raven.json)")
cp -r "$source" "$work/raven-src"
chmod -R u+w "$work/raven-src"
for patch in patches/*.patch; do
	git -C "$work/raven-src" apply "$root/$patch" 2>/dev/null || (cd "$work/raven-src" && git init -q && git apply "$root/$patch")
done
test -f "$work/raven-src/src/render/shape.c" && grep -q rvn_text_fit "$work/raven-src/src/render/font.c" && grep -q Rspell_set_checker "$work/raven-src/src/platform/spell.c" || { echo "the patches did not apply"; exit 1; }
tar -xf "$(nix-build --no-out-link '<nixpkgs>' -A harfbuzz.src)" -C "$work/hb" --strip-components=1
"$work/bin/cxx" -c -O2 -fPIC -std=c++17 -fno-exceptions -fno-rtti "$work/hb/src/harfbuzz.cc" -o "$work/prefix/harfbuzz.o"
"$work/bin/ar" rcs "$work/prefix/lib/libharfbuzz.a" "$work/prefix/harfbuzz.o"
cat > "$work/prefix/lib/pkgconfig/harfbuzz.pc" <<EOT
Name: harfbuzz
Description: HarfBuzz built with zig c++
Version: 14.0.0
Cflags: -I$work/hb/src
Libs: -L$work/prefix/lib -lharfbuzz -lc++
EOT
vulkan=$(nix-build --no-out-link '<nixpkgs>' -A vulkan-headers)
x11_lib=$(nix-build --no-out-link '<nixpkgs>' -A libx11)
x11_dev=$(nix-build --no-out-link '<nixpkgs>' -A libx11.dev)
xorgproto=$(nix-build --no-out-link '<nixpkgs>' -A xorgproto)
# libX11 is linked; the other X11 libraries are only named by it, and are found where it runs
PKG_CONFIG_LIBDIR=$work/prefix/lib/pkgconfig cmake -S "$work/raven-src" -B "$work/build" -G Ninja \
	-DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER="$work/bin/cc" -DCMAKE_CXX_COMPILER="$work/bin/cxx" \
	-DCMAKE_AR="$work/bin/ar" -DCMAKE_RANLIB="$work/bin/ranlib" \
	-DCMAKE_SHARED_LINKER_FLAGS="-Wl,--allow-shlib-undefined" \
	-DCMAKE_C_FLAGS="-I$x11_dev/include -I$xorgproto/include" \
	-DX11_X11_INCLUDE_PATH="$x11_dev/include" -DX11_X11_LIB="$x11_lib/lib/libX11.so" \
	-DRAVEN_BUILD_SHARED=ON -DRAVEN_BUILD_EXAMPLES=OFF -DRAVEN_BUILD_TESTS=OFF -DRAVEN_BUILD_TOOLS=OFF \
	-DRAVEN_WITH_HARFBUZZ=ON -DRAVEN_VULKAN_INCLUDE_DIR="$vulkan/include" > "$work/configure.log" 2>&1 \
	|| { tail -30 "$work/configure.log"; exit 1; }
cmake --build "$work/build" > "$work/build.log" 2>&1 || { tail -40 "$work/build.log"; exit 1; }
cp "$work/build/lib/libraven.so" "$work/raven-src/bindings/python/raven.py" "$app/usr/raven/" 2>/dev/null \
	|| cp "$(find "$work/build" -name 'libraven.so*' -type f | head -1)" "$app/usr/raven/libraven.so"
cp "$work/raven-src/bindings/python/raven.py" "$app/usr/raven/"
cp "$work/raven-src/LICENSE" "$app/usr/raven/LICENSE.txt"

# --- Hunspell -----------------------------------------------------------------
echo "== libhunspell.so"
hunspell_source=$(nix-build --no-out-link '<nixpkgs>' -A hunspell.src)
mkdir -p "$work/hunspell"
if [ -d "$hunspell_source" ]; then cp -r "$hunspell_source/." "$work/hunspell/"; else tar -xf "$hunspell_source" -C "$work/hunspell" --strip-components=1; fi
chmod -R u+w "$work/hunspell"
[ -f "$work/hunspell/src/hunspell/hunvisapi.h" ] || cp "$work/hunspell/src/hunspell/hunvisapi.h.in" "$work/hunspell/src/hunspell/hunvisapi.h"
"$work/bin/cxx" -shared -fPIC -O2 -std=c++17 -DBUILDING_LIBHUNSPELL "$work"/hunspell/src/hunspell/*.cxx -o "$app/usr/app/libhunspell.so"
cp "$work/hunspell/license.hunspell" "$app/usr/app/LICENSE.hunspell.txt"

# --- Python (standalone builds, glibc 2.17) and the packages of uv.lock ---------
echo "== Python and packages"
UV_PYTHON_INSTALL_DIR="$work/pythons" uv python install -q 3.12
cp -rL "$work"/pythons/cpython-3.12.*-linux-x86_64-gnu "$app/usr/python"
uv export --frozen --no-dev --no-hashes --no-annotate --no-header -q > "$work/requirements.txt"
UV_PYTHON_DOWNLOADS=never uv pip install -q --no-deps --python "$app/usr/python/bin/python3.12" \
	--target "$app/usr/site-packages" -r "$work/requirements.txt"
rm -rf "$app"/usr/python/lib/python3.12/{test,idlelib,tkinter,turtledemo,ensurepip} "$app"/usr/python/share
find "$app/usr" -depth \( -name __pycache__ -o -name tests \) -type d -exec rm -rf {} +

# --- typst (a static build) ---------------------------------------------------
echo "== typst"
scripts/fetch-typst.sh x86_64-unknown-linux-musl > /dev/null
mkdir -p "$app/usr/app/vendor/typst/linux"
cp vendor/typst/linux/typst "$app/usr/app/vendor/typst/linux/"

# --- PDFium, for the PDF viewer ----------------------------------------------
echo "== pdfium"
scripts/fetch-pdfium.sh linux > /dev/null
cp vendor/pdfium/linux/libpdfium.so "$app/usr/app/"
cp vendor/pdfium/linux/LICENSE "$app/usr/app/LICENSE.pdfium.txt"

# --- the app ------------------------------------------------------------------
echo "== app"
cp app.py rvui.py logic.py main.py models.py typst_io.py typst_runner.py typst_tables.py spell_check.py underline.py recovery.py table_editor.py tabs.py spell_dialog.py search_dialog.py settings_dialog.py pyproject.toml "$app/usr/app/"
cp -r assets "$app/usr/app/"
rm -f "$app"/usr/app/assets/*.ico "$app"/usr/app/assets/*.icns
cp packaging/linux/AppRun "$app/AppRun"
cp packaging/linux/meeting-minutes.desktop "$app/"
cp assets/meeting-minutes.png "$app/"
chmod -R u+w "$app"

# --- the image ----------------------------------------------------------------
echo "== AppImage"
curl -fsSL -o "$work/appimagetool" "$appimagetool_url"
chmod +x "$work/appimagetool"
rm -f dist/meeting-minutes-x86_64.AppImage
ARCH=x86_64 "$work/appimagetool" --appimage-extract-and-run --no-appstream "$app" dist/meeting-minutes-x86_64.AppImage > "$work/appimagetool.log" 2>&1 \
	|| { tail -20 "$work/appimagetool.log"; exit 1; }
echo "== done"
du -sh dist/meeting-minutes-x86_64.AppImage
