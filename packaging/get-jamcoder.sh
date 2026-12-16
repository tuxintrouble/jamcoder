#!/bin/sh
# Install JamCoder with Renardo and what they need, in one go (macOS, Linux):
#
#   curl -LsSf https://raw.githubusercontent.com/tuxintrouble/jamcoder/main/packaging/get-jamcoder.sh | sh
#
# 1. uv (https://docs.astral.sh/uv/), if it is missing: it brings Python 3.12
# 2. Renardo 0.9.13 with MIDI, unless a Renardo is there
# 3. JamCoder from PyPI, the newest (JAMCODER_VERSION=0.2.4 for another,
#    JAMCODER_SOURCE=<folder or URL> for a checkout); GitHub if PyPI fails
# 4. SuperCollider: on macOS with Homebrew; on Linux (apt, pacman) with
#    sudo, after asking
# 5. `jamcoder --setup`: Renardo's SuperCollider classes, the samples, MIDI,
#    sc3-plugins, the DX7 sounds from hexter (its license notice shown);
#    then the start menu entry
# Run it again to update; only SuperCollider on Linux needs root.
set -eu

REPO="tuxintrouble/jamcoder"
RENARDO="0.9.13"
PYTHON="3.12"
EXTRAS="collab,images,banners"

say() { printf '%s\n' "$*"; }

if ! command -v uv >/dev/null 2>&1; then
    if [ ! -x "$HOME/.local/bin/uv" ]; then
        say "installing uv"
        curl -LsSf https://astral.sh/uv/install.sh | sh
    fi
    PATH="$HOME/.local/bin:$PATH"
fi
BIN=$(uv tool dir --bin)
PATH="$BIN:$PATH"

# GitHub's newest release as a source zip: the way when PyPI cannot be reached
github_source() {
    TAG=$(curl -fsSL "https://api.github.com/repos/$REPO/releases?per_page=1" \
        | sed -n 's/.*"tag_name": *"\([^"]*\)".*/\1/p' | head -n 1)
    if [ -n "$TAG" ]; then
        printf '%s' "https://github.com/$REPO/archive/refs/tags/$TAG.zip"
    else
        printf '%s' "https://github.com/$REPO/archive/refs/heads/main.zip"
    fi
}

SOURCE="${JAMCODER_SOURCE:-}"
VERSION="${JAMCODER_VERSION:-}"
VERSION="${VERSION#v}"
if [ -d "$SOURCE" ]; then
    SOURCE="file://$(cd "$SOURCE" && pwd)"
fi

if command -v renardo >/dev/null 2>&1; then
    say "Renardo: $(command -v renardo)"
else
    say "installing Renardo $RENARDO"
    uv tool install --python "$PYTHON" "renardo==$RENARDO" --with "mido[ports-rtmidi]"
fi

if [ -n "$SOURCE" ]; then
    say "installing JamCoder from $SOURCE"
    uv tool install --force --python "$PYTHON" "jamcoder[$EXTRAS] @ $SOURCE"
else
    WANTED="jamcoder[$EXTRAS]${VERSION:+==$VERSION}"
    say "installing JamCoder ${VERSION:-(newest)} from PyPI"
    if ! uv tool install --force --upgrade-package jamcoder --python "$PYTHON" "$WANTED"; then
        SOURCE=$(github_source)
        say "PyPI did not answer: installing JamCoder from $SOURCE"
        uv tool install --force --python "$PYTHON" "jamcoder[$EXTRAS] @ $SOURCE"
    fi
fi

# Linux: SuperCollider comes from the system's packages, which need sudo:
# asked first (the answer comes from the terminal, also under curl | sh)
linux_supercollider() {
    if command -v apt-get >/dev/null 2>&1; then
        set -- sh -c "sudo apt-get update && sudo apt-get install -y supercollider sc3-plugins-server"
        WHAT="sudo apt install supercollider sc3-plugins-server"
    elif command -v pacman >/dev/null 2>&1; then
        set -- sudo pacman -S --needed supercollider sc3-plugins
        WHAT="sudo pacman -S supercollider sc3-plugins"
    else
        say "SuperCollider: install it with your package manager (https://supercollider.github.io/downloads)"
        return 0
    fi
    if ! (: </dev/tty) 2>/dev/null; then
        say "SuperCollider: $WHAT"
        return 0
    fi
    printf 'SuperCollider is missing. Install it now (%s)? [Y/n] ' "$WHAT"
    read -r ANSWER </dev/tty || ANSWER=n
    case "$ANSWER" in
        [nN]*) say "SuperCollider: $WHAT" ;;
        *) "$@" || say "SuperCollider did not install: $WHAT" ;;
    esac
}

if ! command -v sclang >/dev/null 2>&1 \
    && [ ! -x /Applications/SuperCollider.app/Contents/MacOS/sclang ]; then
    if [ "$(uname)" = "Darwin" ]; then
        if command -v brew >/dev/null 2>&1; then
            say "installing SuperCollider"
            brew install --cask supercollider || say "SuperCollider: see https://supercollider.github.io/downloads"
        else
            say "SuperCollider: see https://supercollider.github.io/downloads"
        fi
    else
        linux_supercollider
    fi
fi

say ""
"$BIN/jamcoder" --setup || true
"$BIN/jamcoder" --install-starter || true
say ""
say "done: JamCoder is in the start menu, or type  jamcoder"
case ":$PATH:" in
    *":$BIN:"*) ;;
    *) say "(open a new terminal first, or run  uv tool update-shell)" ;;
esac
