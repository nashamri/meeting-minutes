#!/usr/bin/env bash
# The tests, with a throwaway home folder: no real settings or meetings are touched.
set -e
cd "$(dirname "$0")/.."
home=$(mktemp -d)
trap 'rm -rf "$home"' EXIT
mkdir -p "$home/.config" "$home/Documents"
env="HOME='$home' XDG_CONFIG_HOME='$home/.config' MEETING_MINUTES_NO_UPDATE_CHECK=1 MEETING_MINUTES_NO_WELCOME=1 RAVEN_WINDOW_SYSTEM= RAVEN_HEADLESS=1"
nix-shell --run "uv sync --quiet && $env timeout 300 .venv/bin/python -X utf8 -W ignore::SyntaxWarning -B tests/test_app.py"
# typing at the display scales of laptops and monitors: no letter already typed may move (needs a GPU driver)
for scale in 1 1.25 1.5 1.75; do
	nix-shell --run "$env RAVEN_SCALE=$scale timeout 120 .venv/bin/python -X utf8 -W ignore::SyntaxWarning -B tests/test_jitter.py"
done
