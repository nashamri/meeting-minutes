#!/usr/bin/env bash
# The tests, with a throwaway home folder: no real settings or meetings are touched.
set -e
cd "$(dirname "$0")/.."
home=$(mktemp -d)
trap 'rm -rf "$home"' EXIT
mkdir -p "$home/.config" "$home/Documents"
nix-shell --run "uv sync --quiet && HOME='$home' XDG_CONFIG_HOME='$home/.config' MEETING_MINUTES_NO_UPDATE_CHECK=1 \
	RAVEN_WINDOW_SYSTEM= RAVEN_HEADLESS=1 timeout 300 .venv/bin/python -X utf8 -W ignore::SyntaxWarning -B tests/test_app.py"
