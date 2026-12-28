"""Trying other synths on a player line (no Tk): the line with another synth
or preset, built each time from the line as it was, so that nothing builds up;
the lines of one player; the order the synths come in (those of the same role
first) and the next one for Alt+Up/Down on the synth's name.

The line keeps its notes, rhythm and effects; values the new synth does not
hear go (`unheard`), a preset sets the values it names (as sounds.py)."""

from __future__ import annotations

import re
from collections.abc import Callable

from . import sounds
from .library import NOT_INSTRUMENTS, synth_search, synth_summary
from .sample_edit import last_in

Unheard = Callable[[str, list[str]], list[str]]  # (synth, names) -> those it does not hear
INDENT = "    "  # a preset under its synth in the list
NAME_W, ROLE_W = 18, 15  # columns: name, role ("Strings/winds" and a gap), the sound


def synth_span(line_text: str) -> tuple[int, int] | None:
    """Columns of the synth's name in `p1 >> pluck(…)`, None if the line has
    no player statement at its start."""
    found = re.match(r"\s*[A-Za-z_]\w*\s*>>\s*([A-Za-z_]\w*)", line_text)
    return found.span(1) if found else None


def candidate(
    code: str,
    line: int,
    synth: str,
    sound: dict[str, str] | None = None,
    unheard: Unheard | None = None,
) -> tuple[int, int, str] | None:
    """(first line, last line, their new text): the player statement over
    `line` playing `synth`, with the preset `sound` if given. None if there
    is no player statement there."""
    call = sounds.find(code, line)
    if call is None:
        return None
    first, last = call.line, call.end_line
    sound = {k: v for k, v in (sound or {}).items() if k != sounds.FIRST}
    names = [k for k in call.keywords if k not in sounds.KEEP]
    gone = set(sound) | set(unheard(synth, names) if unheard else ())
    lines = code.split("\n")
    body = lines[first - 1 : last]
    if gone & set(call.keywords):
        found = sounds.without(code, line, gone)
        if found is None:
            return None
        body = found[2].split("\n")
    if sound:
        lines[first - 1 : last] = body
        again = sounds.find("\n".join(lines), first)
        if again is None:
            return None
        words = ", ".join(f"{k}={v}" for k, v in sound.items())
        row, a, b, new = last_in(lines, again.close, words)
        lines[row - 1] = lines[row - 1][:a] + new + lines[row - 1][b:]
        body = lines[first - 1 : first - 1 + len(body)]
    span = synth_span(body[0])
    if span is None:
        return None
    body[0] = body[0][: span[0]] + synth + body[0][span[1] :]
    return first, last, "\n".join(body)


def player_lines(code: str, player: str) -> list[int]:
    """The first line of every statement of `player` (`p1 >> …`) in `code`."""
    out = []
    for number, text in enumerate(code.split("\n"), 1):
        if re.match(rf"\s*{re.escape(player)}\s*>>", text):
            call = sounds.find(code, number)
            if call is not None and call.player == player and call.line == number:
                out.append(number)
    return out


def instrument(synth: str) -> bool:
    """A synth to try others in place of: not a sample player (play, loop,
    stretch …), the audio input or MIDI out, whose arguments mean something
    else."""
    return synth not in NOT_INSTRUMENTS


def ordered(synths: list[str], infos: dict, current: str) -> list[str]:
    """The synths to try: the current one, then those of its role, then the
    rest, each by name; no sample players."""
    role = (infos.get(current) or {}).get("role")
    rest = sorted(s for s in synths if s != current and instrument(s))
    same = [s for s in rest if role and (infos.get(s) or {}).get("role") == role]
    return [current, *same, *(s for s in rest if s not in same)]


def next_synth(synths: list[str], infos: dict, current: str, direction: int) -> str | None:
    """Alt+Up/Down on the synth's name: the next (1) or the one before (-1)
    of the same role, round; of all synths if its role is not known."""
    role = (infos.get(current) or {}).get("role")
    synths = [s for s in synths if instrument(s)]
    pool = sorted(s for s in synths if role and (infos.get(s) or {}).get("role") == role)
    if len(pool) < 2:
        pool = sorted(synths)
    if not pool:
        return None
    if current not in pool:
        return pool[0 if direction > 0 else -1]
    return pool[(pool.index(current) + direction) % len(pool)]


def rows(
    synths: list[str],
    infos: dict,
    presets: dict[str, dict],
    current: str,
    query: str = "",
    open_: set[str] | None = None,
) -> list[tuple[str, tuple[str, str | None]]]:
    """The list of the sound picker: (label, (synth, preset or None)). A
    synth's presets follow it, indented, when it is open or the search
    names one of them."""
    open_ = open_ or set()
    words = query.lower().split()
    out = []
    for synth in ordered(synths, infos, current):
        info = infos.get(synth) or {}
        about = synth_search(synth, info).lower() + " " + synth.lower()
        names = list(presets.get(synth, {}))
        hits = [
            n for n in names
            if words and all(w in f"{synth}:{n}".lower() for w in words)
            and any(w in n.lower() for w in words)
        ]  # fmt: skip
        if words and not all(w in about for w in words) and not hits:
            continue
        mark = " ▸" if names and synth not in open_ and not hits else ""
        role = info.get("role") or ""
        summary = synth_summary(info)
        label = f"{synth}{mark}".ljust(NAME_W) + f"{role:<{ROLE_W}}{summary}"
        if synth == current:
            label = f"{label}   (now)"
        out.append((label, (synth, None)))
        shown = names if synth in open_ else hits
        out.extend((f"{INDENT}{synth}:{name}", (synth, name)) for name in shown)
    return out
