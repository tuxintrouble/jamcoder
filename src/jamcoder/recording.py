"""A keyboard recording as a line of Renardo code (no Tk).

The runtime returns the notes relative to the start, in beats, and the
number of whole bars. Here they are put on a grid, notes that start together
become a chord (a tuple), a gap at the start a silent `None`, and the
durations add up to exactly the bars recorded, so the player loops in time:

    k1 >> pluck([None, 2, (0, 4)], dur=[1, 1, 1/2, 3/2], scale=Scale.major)

`None` rather than a `rest(…)` in dur: Renardo sends no note without a
frequency (Players.py), and it stays silent when the lists are changed by
hand to lengths that no longer meet.

Pitches are scale degrees with `oct=5` (MIDI 60 is degree 0): steps of
C major when every note is in it, else of the chromatic scale. How long a
key was held becomes `sus` where it clearly differs from the step (staccato,
or a note held over the next one), a tuple where the notes of a chord were
held clearly differently (`sus=[(4, 1, 1), …]`: the root held over the next
chords); `amp` follows the velocity.
"""

from __future__ import annotations

import math
import re
from fractions import Fraction

from .sounds import keywords

MAJOR = (0, 2, 4, 5, 7, 9, 11)
# coarse to fine, as the keyboard window lists them; "off" is the default there
GRIDS = {"1/1": 1.0, "1/2": 0.5, "1/3": 1 / 3, "1/4": 0.25, "1/8": 0.125, "off": 0.0}
EXACT = Fraction(1, 48)  # "off": as played, to about 10 ms
LINE = 100  # a longer statement is laid out over several lines
SUS_SLACK = 0.25  # beats a held note may differ from its step before `sus` is written


def number(value: float) -> str:
    """1 -> "1", 0.5 -> "1/2", 1.5 -> "3/2", 1/3 -> "1/3"."""
    fraction = Fraction(value).limit_denominator(48)
    return str(fraction.numerator) if fraction.denominator == 1 else str(fraction)


def degree(note: int, major: bool) -> int:
    """The scale degree of a MIDI note, from C4 = 60 = 0."""
    steps = note - 60
    if not major:
        return steps
    octave, semitone = divmod(steps, 12)
    return 7 * octave + MAJOR.index(semitone)


def step_of(grid: float) -> Fraction:
    """The grid as an exact fraction; "off" is the finest step, 1/48 of a beat
    (about 10 ms at 120 BPM): fine enough to keep the feel, and exact, so the
    durations add up to the bars and the loop never drifts."""
    return Fraction(grid).limit_denominator(48) if grid > 0 else EXACT


def events(take: dict, grid: float) -> list[tuple[Fraction, list[int], float, list[Fraction]]]:
    """(start, notes, velocity 0..1, how long each note was held) per point
    in time, on the grid; a length 0: not known."""
    step = step_of(grid)
    total = Fraction(take["bars"]) * Fraction(take["beats_per_bar"]).limit_denominator(48)
    found: dict[Fraction, list[tuple[int, int, float]]] = {}
    for note in take["notes"]:
        at = round(Fraction(float(note["beat"])) / step) * step
        at = min(max(at, Fraction(0)), total - step)  # stays inside the loop
        held = float(note.get("length") or 0.0)
        found.setdefault(at, []).append((int(note["note"]), int(note["velocity"]), held))
    out = []
    for at in sorted(found):
        notes = sorted({n for n, _, _ in found[at]})
        velocity = sum(v for _, v, _ in found[at]) / len(found[at]) / 127
        lengths = []
        for note in notes:  # a key struck twice on one grid point: the longer
            held = max(h for n, _, h in found[at] if n == note)
            lengths.append(max(step, round(Fraction(held) / step) * step) if held > 0
                           else Fraction(0))  # fmt: skip
        out.append((at, notes, velocity, lengths))
    return out


def held_text(lengths: list[Fraction], slack: Fraction) -> str:
    """The `sus` of one point in time: a length, or one per note of a chord
    where they differ by `slack` or more (the shorter ones as played)."""
    known = [h for h in lengths if h > 0]
    if not known:
        return "0"
    if len(lengths) < 2 or max(known) - min(known) < slack:
        return number(max(known))
    longest = max(known)
    return f"({', '.join(number(h if h > 0 else longest) for h in lengths)})"


def trim(take: dict) -> dict:
    """Without the empty whole bars at the start and the end: a first note a
    bar late, a stop pressed a bar late, make no bar of rest. A note a little
    before a bar line (an eager one) belongs to that bar; a held note keeps
    the bars it sounds in."""
    notes = take.get("notes") or []
    if not notes:
        return take
    bar = float(take["beats_per_bar"])
    first = min(float(n["beat"]) for n in notes)
    cut = max(0, math.floor((first + bar / 16) / bar)) * bar
    moved = [{**n, "beat": max(0.0, float(n["beat"]) - cut)} for n in notes]
    end = max(n["beat"] + max(float(n.get("length") or 0.0), 1e-6) for n in moved)
    bars = max(1, min(int(take["bars"]) - int(cut / bar), math.ceil(end / bar - 1e-6)))
    return {**take, "notes": moved, "bars": bars, "cut": float(take.get("cut") or 0.0) + cut}


def to_code(take: dict, player: str = "k1", synth: str = "pluck", grid: float = 0.25) -> str:
    """The recording as one statement; "" when nothing was played."""
    timeline = events(take, grid)
    if not timeline:
        return ""
    total = Fraction(take["bars"]) * Fraction(take["beats_per_bar"]).limit_denominator(48)
    slack = max(step_of(grid), Fraction(SUS_SLACK))
    major = all(n % 12 in MAJOR for _, notes, _, _ in timeline for n in notes)

    def pitch(notes: list[int]) -> str:
        steps = [str(degree(n, major)) for n in notes]
        return steps[0] if len(steps) == 1 else f"({', '.join(steps)})"

    pitches, durs, amps, sus = [], [], [], []
    differs = False  # a note held clearly shorter or longer than its step
    if timeline[0][0] > 0:  # a gap before the first note: a silent step
        pitches.append("None")
        durs.append(number(timeline[0][0]))
        amps.append(timeline[0][2])
        sus.append(number(timeline[0][0]))
    for i, (at, notes, velocity, held) in enumerate(timeline):
        step = (timeline[i + 1][0] if i + 1 < len(timeline) else total) - at
        pitches.append(pitch(notes))
        durs.append(number(step))
        amps.append(velocity)
        sus.append(held_text(held, slack))
        differs = differs or any(h > 0 and abs(h - step) >= slack for h in held)
    dur = durs[0] if len(set(durs)) == 1 else f"[{', '.join(durs)}]"
    parts = [f"[{', '.join(pitches)}]", f"dur={dur}"]
    if differs:  # else Renardo's own rule (sus = dur) sounds the same
        parts.append(f"sus={sus[0]}" if len(set(sus)) == 1 else f"sus=[{', '.join(sus)}]")
    levels = [round(a, 2) for a in amps]
    if len(set(levels)) > 1:
        parts.append(f"amp=[{', '.join(f'{a:g}' for a in levels)}]")
    elif levels[0] < 0.99:
        parts.append(f"amp={levels[0]:g}")
    parts.append(f"scale=Scale.{'major' if major else 'chromatic'}")
    return layout(f"{player} >> {synth_code(synth)}", parts)


_PLAYER_NAME = re.compile(r"[a-z][a-z0-9]\Z")


def is_player_name(name: str) -> bool:
    """Renardo makes every name of a letter and a letter or digit a player
    (`instantiate_player_objects`): `fm` the synth is out of reach so."""
    return bool(_PLAYER_NAME.match(name))


def synth_code(synth: str) -> str:
    """How code names `synth`: `pluck`, or `SynthDefs["fm"]` for two letters."""
    return f'SynthDefs["{synth}"]' if is_player_name(synth) else synth


def with_fx(code: str, fx: str) -> str:
    """A player's statement with the live effects (`lpf=800, room=0.4`) added
    to its call: at the end of its line, or as a line of their own."""
    fx = fx.strip().strip(",")
    if not fx or not code.endswith(")"):
        return code
    found = keywords(fx)
    if found:  # what the code sets itself (the arpeggio's sus, amp) is not set twice
        have = set(re.findall(r"\b(\w+)=", code))
        fx = ", ".join(f"{k}={v}" for k, v in found.items() if k not in have)
        if not fx:
            return code
    if "\n" not in code:
        return f"{code[:-1]}, {fx})"
    head, _, _last = code.rpartition("\n")
    return f"{head}\n    {fx},\n)"


def layout(head: str, parts: list[str]) -> str:
    """One line if it is short; else one argument a line, long lists wrapped,
    so that a played-in take stays readable (it is one block all the same)."""
    line = f"{head}({', '.join(parts)})"
    if len(line) <= LINE:
        return line
    out = [f"{head}("]
    for part in parts:
        out.extend(_wrap(part, "    "))
    out.append(")")
    return "\n".join(out)


def _wrap(part: str, indent: str) -> list[str]:
    """`name=[a, b, …],` (or `P[a, …].arp([b, …]),`) over lines of at most
    LINE characters."""
    if len(indent) + len(part) + 1 <= LINE or "[" not in part:
        return [f"{indent}{part},"]
    lines, current = [], indent
    for i, piece in enumerate(_split(part)):
        if i > 1 and len(current) + len(piece.rstrip()) + 1 > LINE:
            lines.append(current.rstrip())
            current = indent + "    "
        current += piece
    lines.append(f"{current},")
    return lines


def _split(part: str) -> list[str]:
    """`part` cut after the commas of its lists, tuples and rest(…) whole."""
    out, open_, start = [], [], 0
    for i, char in enumerate(part):
        if char in "([":
            open_.append(char)
        elif char in ")]" and open_:
            open_.pop()
        elif char == "," and open_ and open_[-1] == "[":
            out.append(part[start : i + 1] + " ")
            start = i + 1 + (part[i + 1 : i + 2] == " ")
    out.append(part[start:])
    return out


def free_player(used: set[str], prefix: str = "k") -> str:
    """k1, k2, … whichever is not taken yet."""
    n = 1
    while f"{prefix}{n}" in used:
        n += 1
    return f"{prefix}{n}"


def loop_code(
    player: str, sample: str, beats: float, end: float = 0.0, bar: float = 4.0,
    tempo: float | None = None, steps_only: bool = False, fx: str = "",
) -> str:  # fmt: skip
    """A take of the audio input as a player that begins on beat `end`:
    `l1 >> loop("rec/take3", dur=16)`. Renardo starts a player on a beat its
    whole `dur` divides (counted from 0); a take whose length does not
    divide `end` plays a bar at a time, from where it is on that beat:
    `l1 >> loop("rec/take2", [4, 8, 0], dur=4)` (12 beats, ending on 20:
    event 5 since beat 0, step 5 % 3 = 2 plays from 0).
    `steps_only`: a bar at a time anyway (it joins at the next bar, not on a
    beat its whole length divides). `fx`: effects at the end, "lpf=800"."""
    tail = (f", tempo={tempo:g}" if tempo else "") + (f", {fx.strip()}" if fx.strip() else "")
    steps = round(beats / bar) if bar else 0
    whole = abs(end / beats - round(end / beats)) < 1e-6
    if not steps or abs(steps * bar - beats) > 1e-6 or steps == 1 or (whole and not steps_only):
        return f'{player} >> loop("{sample}", dur={beats:g}{tail})'
    first = round(end / bar) % steps  # the step of the pattern that plays on `end`
    pos = [((i - first) % steps) * bar for i in range(steps)]
    return f'{player} >> loop("{sample}", [{", ".join(f"{p:g}" for p in pos)}], dur={bar:g}{tail})'
