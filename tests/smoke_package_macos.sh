#!/usr/bin/env bash
# tests/smoke_package_macos.sh dist/meeting-minutes-macos-arm64.zip
# Unzips the app and runs tests/smoke_package.py with its own Python, offscreen, with a throwaway home folder
# (the same checks as smoke_package.sh). Fails if the package lacks something the app needs.
set -euo pipefail
zip=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
ditto -x -k "$zip" .
mkdir -p home/.config home/Documents
# a PATH with the basic tools only: a typst of the system must not stand in for one missing in the package
env -i PATH="/usr/bin:/bin" HOME="$work/home" XDG_CONFIG_HOME="$work/home/.config" \
	MEETING_MINUTES_NO_UPDATE_CHECK=1 MEETING_MINUTES_NO_WELCOME=1 RAVEN_HEADLESS=1 RAVEN_BACKEND=null RAVEN_WINDOW_SYSTEM= \
	MEETING_MINUTES_ENTRY="$here/smoke_package.py" "$work"/*.app/Contents/MacOS/meeting-minutes
