#!/bin/sh
# Installs JamCoder from this folder (Linux). See INSTALL.txt.
cd "$(dirname "$0")" || exit 1
if ! command -v python3 >/dev/null 2>&1; then
    echo "Python 3 was not found. Install Renardo first: https://renardo.org"
    exit 1
fi
exec python3 scripts/install.py "$@"
