#!/usr/bin/env bash
# Starts the app. The first run builds Raven and installs the Python packages.
set -e
cd "$(dirname "$0")"
exec nix-shell --run 'uv sync --quiet && exec .venv/bin/python -X utf8 -W ignore::SyntaxWarning main.py'
