#!/usr/bin/env bash
# tests/smoke_package.sh dist/meeting-minutes-x86_64.AppImage
# Unpacks the AppImage and runs tests/smoke_package.py with its own Python, offscreen and without a GPU, with a
# throwaway home folder. Fails if the package lacks something the app needs.
set -euo pipefail
image=$(realpath "$1")
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
"$image" --appimage-extract > /dev/null
mkdir -p home/.config home/Documents
# a PATH with the basic tools only: a typst of the system must not stand in for one missing in the package
tools=$(dirname "$(command -v timeout)")
env -i PATH="$tools" HOME="$work/home" XDG_CONFIG_HOME="$work/home/.config" XDG_DOCUMENTS_DIR="$work/home/Documents" \
	MEETING_MINUTES_NO_UPDATE_CHECK=1 MEETING_MINUTES_NO_WELCOME=1 RAVEN_HEADLESS=1 RAVEN_BACKEND=null RAVEN_WINDOW_SYSTEM= \
	MEETING_MINUTES_ENTRY="$here/smoke_package.py" timeout 300 "$work/squashfs-root/AppRun"
