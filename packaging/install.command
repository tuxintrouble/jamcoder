#!/bin/sh
# Installs JamCoder from this folder (macOS, double-click). See INSTALL.txt.
cd "$(dirname "$0")" || exit 1
if command -v python3 >/dev/null 2>&1; then
    python3 scripts/install.py "$@"
else
    echo "Python 3 was not found. Install Renardo first: https://renardo.org"
fi
echo
printf "Press Return to close this window. "
read -r _
