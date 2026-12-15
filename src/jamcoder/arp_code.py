"""The keyboard's arpeggio as Renardo code (no Tk).

`player_code` turns the running arpeggio (the `arp` of a `keyboard` event)
into a Player that plays the same notes on the same steps:

    a1 >> pluck([4, 0, 2], dur=1/4, sus=1/8, scale=Scale.major)

The list starts where the beat lies: a Player counts its notes from beat 0,
so the one the arpeggio plays on a step is the one the Player has there,
and it can take over without a seam.

`compact_code` writes a recorded arpeggio short: where the steps repeat,
`P[0, 2, 4].duplicate(4)`, joined with `|` where the chord changed.
(Renardo's `.loop(n)` is not used: it repeats 2**(n-1) times.)
"""

from __future__ import annotations

from fractions import Fraction

from jamcoder_agent.controllers.arpeggio import RATES

from .recording import MAJOR, degree, layout, number, synth_code

LONGEST_CYCLE = 16  # the longest run of steps looked for as a repeat
FULL = 0.99  # an amp this high is left out


def _major(notes) -> bool:
    return all(n % 12 in MAJOR for n in notes)


def _pitch(notes, major: bool) -> str:
    steps = [str(degree(int(n), major)) for n in notes]
    return steps[0] if len(steps) == 1 else f"({', '.join(steps)})"


def _amp(velocities) -> float:
    return round(sum(velocities) / len(velocities) / 127, 2) if velocities else 1.0


def _items(values: list[str]) -> str:
    return f"[{', '.join(values)}]"


def player_code(arp: dict, player: str = "a1", synth: str = "pluck") -> str:
    """The arpeggio held now as one statement; "" without keys."""
    steps = [(list(n), list(v)) for n, v in arp.get("steps") or [] if n]
    if not steps:
        return ""
    rate = Fraction(_rate(arp.get("rate"))).limit_denominator(48)
    major = _major(n for notes, _ in steps for n in notes)
    random = arp.get("pattern") == "random"
    if not random:  # step i of the arpeggio sounds on grid step i - phase
        phase = int(arp.get("phase") or 0) % len(steps)
        steps = steps[phase:] + steps[:phase]
    pitches = [_pitch(notes, major) for notes, _ in steps]
    amps = [_amp(v) for _, v in steps]
    head = f"PRand({_items(pitches)})" if random else _items(pitches)
    if len(pitches) == 1 and not random:
        head = pitches[0]
    parts = [head, f"dur={number(rate)}"]
    gate = float(arp.get("gate") or 1.0)
    if gate < FULL:
        parts.append(f"sus={number(rate * Fraction(gate).limit_denominator(100))}")
    swing = float(arp.get("swing") or 0.0)
    if swing > 0:
        parts.append(f"delay=[0, {number(rate * Fraction(swing).limit_denominator(100) / 2)}]")
    if arp.get("velocity", "played") == "played" and not random and len(set(amps)) > 1:
        parts.append(f"amp={_items([f'{a:g}' for a in amps])}")
    elif min(amps) < FULL and (len(set(amps)) == 1 or random):
        parts.append(f"amp={sum(amps) / len(amps):.2g}")
    parts.append(f"scale=Scale.{'major' if major else 'chromatic'}")
    return layout(f"{player} >> {synth_code(synth)}", parts)


def _rate(rate) -> float:
    if isinstance(rate, (int, float)):
        return float(rate)
    return RATES.get(str(rate), 0.25)


# --- a recording, short ---------------------------------------------------------


def events(take: dict) -> tuple[list[tuple[str, str, float, str]], bool]:
    """(pitch, dur, amp, sus) per step that sounds, a gap as one rest; and
    whether the steps have no gaps (then every event is one step)."""
    arp = take.get("arp") or {}
    rate = Fraction(_rate(arp.get("rate", 0.25))).limit_denominator(48)
    total = Fraction(take["bars"]) * Fraction(take["beats_per_bar"]).limit_denominator(48)
    count = int(total / rate)
    slots: dict[int, list[tuple[int, int, float]]] = {}
    for note in take["notes"]:
        at = min(max(round(Fraction(float(note["beat"])) / rate), 0), count - 1)
        held = float(note.get("length") or 0.0)
        slots.setdefault(at, []).append((int(note["note"]), int(note["velocity"]), held))
    if not slots:
        return [], True
    major = _major(n for found in slots.values() for n, _, _ in found)
    out: list[tuple[str, str, float, str]] = []
    first = min(slots)
    gapless = True
    if first > 0:  # a rest before the first step, as in recording.to_code
        gapless = False
        notes = sorted({n for n, _, _ in slots[first]})
        out.append((_pitch(notes[:1], major), f"rest({number(rate * first)})", 1.0, ""))
    step = first
    while step < count:
        found = slots.get(step)
        nxt = step + 1
        while nxt < count and nxt not in slots:
            nxt += 1
        notes = sorted({n for n, _, _ in found})
        held = max(h for _, _, h in found)
        sus = number(Fraction(held).limit_denominator(96)) if held > 0 else ""
        out.append((_pitch(notes, major), number(rate), _amp([v for _, v, _ in found]), sus))
        if nxt > step + 1:  # silence until the next step: a rest
            gapless = False
            out.append((_pitch(notes[:1], major), f"rest({number(rate * (nxt - step - 1))})",
                        1.0, ""))  # fmt: skip
        step = nxt
    return out, gapless


def runs(items: list) -> list[tuple[list, int]]:
    """`items` as (cycle, times) pieces: the longest repeats first, the rest
    as single pieces (times 1)."""
    out: list[tuple[list, int]] = []
    loose: list = []
    i = 0
    while i < len(items):
        best_len, best_times = 0, 1
        for length in range(1, min(LONGEST_CYCLE, (len(items) - i) // 2) + 1):
            cycle = items[i : i + length]
            times = 1
            while items[i + times * length : i + (times + 1) * length] == cycle:
                times += 1
            if times >= 2 and length * times > best_len * best_times:
                best_len, best_times = length, times
        if best_times >= 2:
            if loose:
                out.append((loose, 1))
                loose = []
            out.append((items[i : i + best_len], best_times))
            i += best_len * best_times
        else:
            loose.append(items[i])
            i += 1
    if loose:
        out.append((loose, 1))
    return out


def _pattern(values: list[str], pieces: list[tuple[int, int, int]]) -> str:
    """One column written with the pieces' shape: a single value, a list, or
    `P[…].duplicate(n) | P[…]`."""
    if len(set(values)) == 1:
        return values[0]
    if len(pieces) == 1 and pieces[0][2] == 1:
        return _items(values)
    out = []
    for start, length, times in pieces:
        cycle = values[start : start + length]
        inner = ", ".join(cycle) + ("," if len(cycle) == 1 else "")
        out.append(f"P[{inner}]" + (f".duplicate({times})" if times > 1 else ""))
    return " | ".join(out)


def compact_code(take: dict, player: str = "k1", synth: str = "pluck") -> str:
    """A recorded arpeggio as one statement, its repeats written once."""
    found, gapless = events(take)
    if not found:
        return ""
    pieces, at = [], 0
    for cycle, times in runs(found):
        pieces.append((at, len(cycle), times))
        at += len(cycle) * times
    offsets = pieces
    pitches = [e[0] for e in found]
    durs = [e[1] for e in found]
    amps = [f"{e[2]:g}" for e in found]
    parts = [_pattern(pitches, offsets), f"dur={_pattern(durs, offsets)}"]
    rate = Fraction(_rate((take.get("arp") or {}).get("rate", 0.25))).limit_denominator(48)
    sus = {e[3] for e in found if e[3]}
    if len(sus) == 1 and next(iter(sus)) != number(rate):
        parts.append(f"sus={next(iter(sus))}")
    swing = float((take.get("arp") or {}).get("swing") or 0.0)
    if swing > 0 and gapless:  # every event a step: the second ones later
        parts.append(f"delay=[0, {number(rate * Fraction(swing).limit_denominator(100) / 2)}]")
    if len(set(amps)) > 1:
        parts.append(f"amp={_pattern(amps, offsets)}")
    elif float(amps[0]) < FULL:
        parts.append(f"amp={amps[0]}")
    notes = [int(n["note"]) for n in take["notes"]]
    parts.append(f"scale=Scale.{'major' if _major(notes) else 'chromatic'}")
    head = parts.pop(0)
    head = head if head.startswith(("P[", "[")) or " | " in head else f"[{head}]"
    return layout(f"{player} >> {synth_code(synth)}", [head, *parts])
