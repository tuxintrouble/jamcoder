"""The bounce window's logic (no Tk): which players a line, a selection or a
block starts, the file name it suggests, how far a bounce has come.

The agent records (`bounce.py` there); the window only asks and shows."""

from __future__ import annotations

import re

from .language import PlayerLine

DESTINATIONS = ("loops", "x", "o", "-", "*")  # a folder of the pack, or a play character
BAR_CHOICES = (1, 2, 4, 8, 16)  # the length's menu, in bars


def players_in(lines: list[PlayerLine], first: int, last: int) -> list[str]:
    """The names of the players started in lines `first`..`last`, in order."""
    found: list[str] = []
    for line in lines:
        if line.line <= last and line.end_line >= first and line.name not in found:
            found.append(line.name)
    return found


def lines_of(lines: list[PlayerLine], code: str, first: int, last: int) -> dict[str, str]:
    """{player: the statement that starts it} for the players in lines
    `first`..`last` (the last of a player's there): a player that does not
    play is bounced from a hidden copy playing this."""
    rows = code.split("\n")
    found: dict[str, str] = {}
    for line in lines:
        if line.line <= last and line.end_line >= first:
            found[line.name] = "\n".join(rows[line.line - 1 : line.end_line])
    return found


def clean_name(text: str) -> str:
    """A file name as typed: no folder, no extension, only safe characters."""
    name = text.strip().replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r"\.(wav|wave|aif|aiff|flac)$", "", name, flags=re.IGNORECASE)
    return re.sub(r"[^\w\- ]", "_", name).strip()


def suggested_name(players: list[str]) -> str:
    return "-".join(players) or "bounce"


def is_character(path: str) -> bool:
    """A destination that is one play-string character (x, -, *)."""
    return len(path.strip()) == 1


def own_folder(path: str) -> bool:
    """A folder outside the pack (save as…), not one of the pack's."""
    return path.strip().startswith(("/", "~"))


def play_line(path: str, name: str, beats: float) -> str:
    """How the bounced file plays: `loop("loops/beat", dur=8)`; for a
    character, the play string with the JamCoder pack."""
    path = path.strip()
    if is_character(path):
        return f'play("{path}", spack=1)'
    if own_folder(path):  # Renardo finds a file by its whole path too
        return f'loop("{path.rstrip("/")}/{name}.wav", dur={beats:g})'
    folder = f"{path.strip('/')}/" if path else ""
    return f'loop("{folder}{name}", dur={beats:g})'


def progress(state: str, start: float, beats: float, now: float) -> tuple[float, str]:
    """(0..1, a word) for the progress bar: counting in to the bar, recording,
    writing; `now` the beat heard."""
    if state != "waiting":
        return 0.0, ""
    if now < start:
        ahead = start - now
        return 0.0, f"starts in {ahead:.0f} beat{'s' if round(ahead) != 1 else ''}"
    done = (now - start) / beats if beats > 0 else 1.0
    if done >= 1.0:
        return 1.0, "writing the file…"
    return done, f"recording {min(beats, now - start) + 1:.0f}/{beats:g} beats"


def length_text(beats: float, bar: float) -> str:
    """8 beats at 4 per bar: "2 bars"."""
    bars = beats / bar if bar else 0
    if bars and abs(bars - round(bars)) < 1e-9:
        count = round(bars)
        return f"{count} bar{'s' if count != 1 else ''}"
    return f"{beats:g} beats"
