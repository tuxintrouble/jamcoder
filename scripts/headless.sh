#!/bin/bash
# Run a command on a virtual display (GUI checks without touching the desktop).
# Uses xvfb-run if installed, otherwise a virtual kwin_wayland session.
#   scripts/headless.sh .venv/bin/python -m jamcoder --offline --quit-after 3000 --screenshot /tmp/x.png
#   scripts/headless.sh .venv/bin/python -m pytest -m gui
if command -v xvfb-run >/dev/null; then
    exec xvfb-run -a -s "-screen 0 1600x1000x24" "$@"
elif command -v kwin_wayland >/dev/null; then
    # kwin swallows the command's output and exit code, so pass both through files.
    tmp=$(mktemp -d)
    {
        echo '#!/bin/bash'
        printf 'cd %q\n' "$PWD"
        printf '%q ' "$@"
        printf '>%q 2>&1\necho $? >%q\n' "$tmp/out" "$tmp/rc"
    } >"$tmp/run"
    chmod +x "$tmp/run"
    env -u DISPLAY -u WAYLAND_DISPLAY kwin_wayland --virtual --width 1600 --height 1000 \
        --xwayland --no-lockscreen --socket "wl-headless-$$" --exit-with-session "$tmp/run" \
        >/dev/null 2>&1
    cat "$tmp/out" 2>/dev/null
    rc=$(cat "$tmp/rc" 2>/dev/null || echo 1)
    rm -rf "$tmp"
    exit "$rc"
else
    echo "no virtual display: sudo apt install xvfb" >&2
    exit 1
fi
