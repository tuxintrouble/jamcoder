#!/bin/sh
# Install JamCoder with Renardo and what they need, in one go (macOS, Linux):
#
#   curl -LsSf https://raw.githubusercontent.com/tuxintrouble/jamcoder/main/packaging/get-jamcoder.sh | sh
#
# 1. uv (https://docs.astral.sh/uv/), if it is missing: it brings Python 3.12
# 2. Renardo 0.9.13 with MIDI, unless a Renardo is there
# 3. JamCoder from the latest release (JAMCODER_VERSION=v0.2.2 for another,
#    JAMCODER_SOURCE=<folder or URL> for a checkout)
# 4. SuperCollider: on macOS with Homebrew; on Linux (apt, pacman) with
#    sudo, after asking
# 5. `jamcoder --setup`: Renardo's SuperCollider classes, the samples, MIDI,
#    sc3-plugins; then the start menu entry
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

SOURCE="${JAMCODER_SOURCE:-}"
if [ -z "$SOURCE" ]; then
    VERSION="${JAMCODER_VERSION:-}"
    if [ -z "$VERSION" ]; then
        VERSION=$(curl -fsSL "https://api.github.com/repos/$REPO/releases?per_page=1" \
            | sed -n 's/.*"tag_name": *"\([^"]*\)".*/\1/p' | head -n 1)
    fi
    if [ -z "$VERSION" ]; then
        say "no release found: installing from main"
        SOURCE="https://github.com/$REPO/archive/refs/heads/main.zip"
    else
        SOURCE="https://github.com/$REPO/archive/refs/tags/$VERSION.zip"
    fi
fi

if [ -d "$SOURCE" ]; then
    SOURCE="file://$(cd "$SOURCE" && pwd)"
fi

if command -v renardo >/dev/null 2>&1; then
    say "Renardo: $(command -v renardo)"
else
    say "installing Renardo $RENARDO"
    uv tool install --python "$PYTHON" "renardo==$RENARDO" --with "mido[ports-rtmidi]"
fi

say "installing JamCoder from $SOURCE"
uv tool install --force --python "$PYTHON" "jamcoder[$EXTRAS] @ $SOURCE"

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
