#!/usr/bin/env bash
# Builds dist/meeting-minutes-windows.zip on Linux (needs Nix): the app, Windows
# Python and its packages, typst, and Raven cross-compiled with zig cc.
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
cd "$root"

if [ -z "${IN_SHELL:-}" ]; then
	exec nix-shell -p zig cmake ninja pkg-config git zip unzip curl uv python312 --run "IN_SHELL=1 '$root/packaging/windows/build.sh'"
fi

python_version=3.12.10
python_sha256=4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
out=$work/meeting-minutes
mkdir -p "$out/app" "$out/raven" "$out/python" "$out/site-packages" "$work/bin" "$work/hb" "$work/prefix/lib/pkgconfig" dist

# --- zig as the Windows compiler ---------------------------------------------
for tool in "cc:cc -target x86_64-windows-gnu" "cxx:c++ -target x86_64-windows-gnu" "ar:ar" "ranlib:ranlib"; do
	printf '#!/bin/sh\nexec zig %s "$@"\n' "${tool#*:}" > "$work/bin/${tool%%:*}"
	chmod +x "$work/bin/${tool%%:*}"
done

# --- Raven, with HarfBuzz inside ----------------------------------------------
echo "== raven.dll"
source=$(nix-build --no-out-link -E "with import <nixpkgs> {}; fetchFromGitHub (lib.importJSON $root/packaging/raven.json)")
cp -r "$source" "$work/raven-src"
chmod -R u+w "$work/raven-src"
for patch in patches/*.patch; do
	git -C "$work/raven-src" apply "$root/$patch" 2>/dev/null || (cd "$work/raven-src" && git init -q && git apply "$root/$patch")
done
# a patch that silently did not apply would give a library without Arabic support
test -f "$work/raven-src/src/render/shape.c" && grep -q rvn_text_fit "$work/raven-src/src/render/font.c" && grep -q Rspell_set_checker "$work/raven-src/src/platform/spell.c" || { echo "the patches did not apply"; exit 1; }
tar -xf "$(nix-build --no-out-link '<nixpkgs>' -A harfbuzz.src)" -C "$work/hb" --strip-components=1
"$work/bin/cxx" -c -O2 -std=c++17 -fno-exceptions -fno-rtti "$work/hb/src/harfbuzz.cc" -o "$work/prefix/harfbuzz.o"
"$work/bin/ar" rcs "$work/prefix/lib/libharfbuzz.a" "$work/prefix/harfbuzz.o"
cat > "$work/prefix/lib/pkgconfig/harfbuzz.pc" <<EOF
Name: harfbuzz
Description: HarfBuzz built with zig c++
Version: 14.0.0
Cflags: -I$work/hb/src
Libs: -L$work/prefix/lib -lharfbuzz -lc++
EOF
vulkan=$(nix-build --no-out-link '<nixpkgs>' -A vulkan-headers)
PKG_CONFIG_LIBDIR=$work/prefix/lib/pkgconfig cmake -S "$work/raven-src" -B "$work/build" -G Ninja \
	-DCMAKE_SYSTEM_NAME=Windows -DCMAKE_SYSTEM_PROCESSOR=AMD64 -DCMAKE_BUILD_TYPE=Release \
	-DCMAKE_C_COMPILER="$work/bin/cc" -DCMAKE_CXX_COMPILER="$work/bin/cxx" \
	-DCMAKE_AR="$work/bin/ar" -DCMAKE_RANLIB="$work/bin/ranlib" -DCMAKE_RC_COMPILER="$(command -v true)" \
	-DRAVEN_BUILD_SHARED=ON -DRAVEN_BUILD_EXAMPLES=OFF -DRAVEN_BUILD_TESTS=OFF -DRAVEN_BUILD_TOOLS=OFF \
	-DRAVEN_WITH_HARFBUZZ=ON -DRAVEN_VULKAN_INCLUDE_DIR="$vulkan/include" > "$work/configure.log" 2>&1 \
	|| { tail -30 "$work/configure.log"; exit 1; }
cmake --build "$work/build" > "$work/build.log" 2>&1 || { tail -40 "$work/build.log"; exit 1; }
# the binding looks for the library beside itself
cp "$work/build/bin/raven.dll" "$work/raven-src/bindings/python/raven.py" "$out/raven/"
cp "$work/raven-src/LICENSE" "$out/raven/LICENSE.txt"

# --- Hunspell -----------------------------------------------------------------
echo "== hunspell.dll"
hunspell_source=$(nix-build --no-out-link '<nixpkgs>' -A hunspell.src)
mkdir -p "$work/hunspell"
if [ -d "$hunspell_source" ]; then cp -r "$hunspell_source/." "$work/hunspell/"; else tar -xf "$hunspell_source" -C "$work/hunspell" --strip-components=1; fi
chmod -R u+w "$work/hunspell"
# it reads UTF-8 paths only when built by Microsoft's compiler: have it do so here too
sed -i 's/^#if defined(_WIN32) && defined(_MSC_VER)$/#if defined(_WIN32)/' "$work/hunspell/src/hunspell/csutil.cxx"
grep -q '^#if defined(_WIN32)$' "$work/hunspell/src/hunspell/csutil.cxx" || { echo "the Hunspell path patch did not apply"; exit 1; }
[ -f "$work/hunspell/src/hunspell/hunvisapi.h" ] || cp "$work/hunspell/src/hunspell/hunvisapi.h.in" "$work/hunspell/src/hunspell/hunvisapi.h"
"$work/bin/cxx" -shared -O2 -std=c++17 -DBUILDING_LIBHUNSPELL "$work"/hunspell/src/hunspell/*.cxx -o "$out/app/hunspell.dll"
cp "$work/hunspell/license.hunspell" "$out/app/LICENSE.hunspell.txt"

# --- Windows Python and the packages, at the versions of uv.lock ---------------
echo "== Python $python_version and packages"
curl -fsSL -o "$work/python.zip" "https://www.python.org/ftp/python/$python_version/python-$python_version-embed-amd64.zip"
echo "$python_sha256  $work/python.zip" | sha256sum -c --quiet
unzip -q "$work/python.zip" -d "$out/python"
printf 'python312.zip\r\n.\r\n..\\app\r\n..\\raven\r\n..\\site-packages\r\n' > "$out/python/python312._pth"
uv export --frozen --no-dev --no-hashes --no-annotate --no-header -q > "$work/requirements.txt"
UV_PYTHON_DOWNLOADS=never uv pip install -q --no-deps --python "$(command -v python3.12)" \
	--python-platform x86_64-pc-windows-msvc --python-version 3.12 \
	--target "$out/site-packages" -r "$work/requirements.txt"
rm -rf "$out/site-packages/bin" "$out/site-packages/Scripts"
find "$out/site-packages" -depth \( -name __pycache__ -o -name tests \) -type d -exec rm -rf {} +

# --- typst ------------------------------------------------------------------
echo "== typst"
scripts/fetch-typst.sh x86_64-pc-windows-msvc > /dev/null
mkdir -p "$out/app/vendor/typst/windows"
cp vendor/typst/windows/typst.exe "$out/app/vendor/typst/windows/"

# --- PDFium, for the PDF viewer (beside python.exe, where Raven looks for it) ---
echo "== pdfium"
scripts/fetch-pdfium.sh windows > /dev/null
cp vendor/pdfium/windows/pdfium.dll "$out/python/"
cp vendor/pdfium/windows/LICENSE "$out/python/LICENSE.pdfium.txt"

# --- the app ------------------------------------------------------------------
echo "== app"
cp app.py rvui.py logic.py main.py models.py typst_io.py typst_runner.py typst_tables.py spell_check.py underline.py recovery.py table_editor.py tabs.py spell_dialog.py search_dialog.py settings_dialog.py pyproject.toml \
	packaging/windows/start.py "$out/app/"
cp -r assets "$out/app/"
sed "s/$/\r/" packaging/windows/README.txt > "$out/README.txt"
chmod -R u+w "$out"
printf '1 ICON "%s"\n' "$root/assets/meeting-minutes.ico" > "$work/launcher.rc"
(cd "$work" && zig rc launcher.rc launcher.res > /dev/null)
zig cc -target x86_64-windows-gnu -O2 -municode -Wl,--subsystem,windows packaging/windows/launcher.c "$work/launcher.res" \
	-o "$out/meeting-minutes.exe" -luser32
rm -f "$out"/*.pdb "$out"/app/*.pdb "$out"/app/*.lib

rm -f dist/meeting-minutes-windows.zip
(cd "$work" && zip -qr "$root/dist/meeting-minutes-windows.zip" meeting-minutes)
rm -rf dist/windows
cp -r "$out" dist/windows
echo "== done"
du -sh dist/meeting-minutes-windows.zip dist/windows
