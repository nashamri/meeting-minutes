#!/usr/bin/env bash
# tests/headless.sh SCRIPT [OUT]: drives the app without a screen, with a
# throwaway home folder, so that no real settings or meetings are touched.
set -e
here=$(cd "$(dirname "$0")/.." && pwd)
script=$(realpath "$1")
out=$(realpath -m "${2:-/tmp/mm-test}")
mkdir -p "$out/home/.config" "$out/home/Documents"
cd "$here"
exec nix-shell --run "cd '$out' && HOME='$out/home' XDG_CONFIG_HOME='$out/home/.config' XDG_DOCUMENTS_DIR='$out/home/Documents' \
	MEETING_MINUTES_NO_UPDATE_CHECK=1 MEETING_MINUTES_NO_WELCOME=1 RAVEN_HEADLESS=1 RAVEN_SIZE=900x700 RAVEN_SCRIPT='$script' \
	timeout 120 '$here/.venv/bin/python' -X utf8 -W ignore::SyntaxWarning '$here/main.py'"
