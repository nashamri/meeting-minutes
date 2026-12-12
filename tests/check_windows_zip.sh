#!/usr/bin/env bash
# tests/check_windows_zip.sh dist/meeting-minutes-windows.zip
# The Windows package cannot be started on Linux, so this checks what it holds: every module of the app, the
# libraries and programs it loads, the fonts and the dictionary. A list that went stale in a build script, or a
# download that did not arrive, shows here.
set -euo pipefail
zip=$(realpath "$1")
root=$(cd "$(dirname "$0")/.." && pwd)
listing=$(unzip -Z1 "$zip")
missing=0
need() {
	if ! grep -qxF "meeting-minutes/$1" <<< "$listing"; then
		echo "MISSING  $1"
		missing=$((missing + 1))
	fi
}
for module in "$root"/*.py; do need "app/$(basename "$module")"; done
need app/start.py
need app/pyproject.toml
need meeting-minutes.exe
need raven/raven.dll
need python/python.exe
need python/pdfium.dll
need app/hunspell.dll
need app/vendor/typst/windows/typst.exe
need app/assets/dictionaries/ar.dic
need app/assets/dictionaries/ar.aff
need app/assets/typst_fonts/Calibri_Regular.ttf
need app/assets/ui_fonts/IBMPlexSansArabic-Regular.ttf
need app/assets/meeting_template/lib/setup.typ
if [ "$missing" -gt 0 ]; then
	echo "$missing file(s) missing from $(basename "$zip")"
	exit 1
fi
echo "the Windows package has all its files ($(grep -c . <<< "$listing") entries)"
