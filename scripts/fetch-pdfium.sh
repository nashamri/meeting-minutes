#!/usr/bin/env bash
# Downloads the pinned PDFium build of bblanchon/pdfium-binaries (the library of the PDF viewer
# of Raven) and puts it, with its license, in vendor/pdfium/<plat>/.
#
# Usage: scripts/fetch-pdfium.sh linux|windows|macos
set -euo pipefail

tag=chromium/8206
case "${1:-}" in
	linux)   archive=pdfium-linux-x64.tgz; library=lib/libpdfium.so; sha256=d9a0530e58ba813240eb699ad47c1c699e4dd6f967941b4a76ca1e9e61f38d89 ;;
	windows) archive=pdfium-win-x64.tgz;   library=bin/pdfium.dll;   sha256=6b24b1d1247e2471ef90042546ec8500bffc3d6948b03c367bc148e87dd45489 ;;
	macos)   archive=pdfium-mac-arm64.tgz; library=lib/libpdfium.dylib; sha256=ff8b91a67548f723170700a4b6ca68d4facf40c12996b503f33b7a8b440fbc45 ;;
	*) echo "usage: $0 linux|windows|macos" >&2; exit 1 ;;
esac

root=$(cd "$(dirname "$0")/.." && pwd)
dest=$root/vendor/pdfium/$1
mkdir -p "$dest"
if [ -f "$dest/$(basename "$library")" ] && [ -f "$dest/LICENSE" ]; then
	echo "$dest/$(basename "$library")"
	exit 0
fi
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
curl -fsSL -o "$tmp/$archive" "https://github.com/bblanchon/pdfium-binaries/releases/download/$tag/$archive"
if command -v sha256sum >/dev/null; then echo "$sha256  $tmp/$archive" | sha256sum -c --quiet; else echo "$sha256  $tmp/$archive" | shasum -a 256 -c --quiet; fi
tar -xzf "$tmp/$archive" -C "$tmp" "$library" LICENSE
cp "$tmp/$library" "$tmp/LICENSE" "$dest/"
echo "$dest/$(basename "$library")"
