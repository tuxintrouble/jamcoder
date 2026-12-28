"""The circle of fifths (no Tk): which keys lie where on the ring, which of
them a scale holds, its chords as Renardo degrees, and the code that puts a
key into Renardo (for all players or for one line).

Renardo counts in degrees of `Scale.default` from `Root.default`: a new key
leaves the degrees as they are and changes what they sound. Only "keep the
notes" writes the degrees anew."""

from __future__ import annotations

from dataclasses import dataclass

from . import piano
from . import piano_edit as pe
from .sample_edit import last_in

# the pitch classes round the ring, clockwise from C at the top
RING = tuple((i * 7) % 12 for i in range(12))
NAMES = piano.NAMES  # sharps
FLATS = ("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B")
FLAT_MAJORS = frozenset({5, 10, 3, 8, 1})  # F, Bb, Eb, Ab, Db: the keys written with flats
# the minor keys of the inner ring as they are usually written
MINOR_NAMES = ("Am", "Em", "Bm", "F#m", "C#m", "G#m", "Ebm", "Bbm", "Fm", "Cm", "Gm", "Dm")
RELATIVE_MINOR = 9  # A minor shares C major's notes

# a triad's semitones above its root -> (kind, how its numeral looks)
TRIADS = {
    (4, 7): ("", "upper"),
    (3, 7): ("m", "lower"),
    (3, 6): ("dim", "lower°"),
    (4, 8): ("aug", "upper+"),
    (2, 7): ("sus2", "upper"),
    (5, 7): ("sus4", "upper"),
}
NUMERALS = ("I", "II", "III", "IV", "V", "VI", "VII")


def pitch_classes(steps, root: float = 0) -> set[int]:
    """The pitch classes (0 = C) of a scale on `root`; a step between two
    semitones has none."""
    out = set()
    for step in piano.usable_steps(steps):
        value = step + root
        if value == int(value):
            out.add(int(value) % 12)
    return out


def ring_index(pitch_class: int) -> int:
    """Where a pitch class sits on the ring (0 = C at the top, 1 = G …)."""
    return RING.index(int(pitch_class) % 12)


def is_arc(steps, root: float = 0) -> bool:
    """True when the scale's notes lie side by side on the ring, as those
    of every major scale and its modes do."""
    held = {ring_index(p) for p in pitch_classes(steps, root)}
    if not held or len(held) == 12:
        return bool(held)
    marks = [i in held for i in range(12)]
    gaps = sum(1 for i in range(12) if marks[i] and not marks[(i + 1) % 12])
    return gaps == 1


def relative(root: float, minor: bool) -> float:
    """The relative key's root: C major -> A minor (9), A minor -> C major."""
    return (root + (-RELATIVE_MINOR if minor else RELATIVE_MINOR)) % 12


def step(root: float, fifths: int) -> float:
    """The root `fifths` steps round the ring (1: a fifth up, -1: down)."""
    return (root + 7 * fifths) % 12


def flats(steps, root: float = 0) -> bool:
    """True when the key is written with flats (F major: Bb, not A#). A
    scale with the notes of a major scale goes by that major key; any other
    by its root's major key, or with a minor third by the relative major."""
    held = pitch_classes(steps, root)
    if len(held) == 7:
        for major in range(12):
            if {(major + s) % 12 for s in piano.MAJOR} == held:
                return major in FLAT_MAJORS
    if root != int(root):
        return False
    minor = 3 in piano.usable_steps(steps)
    return (int(root) + (3 if minor else 0)) % 12 in FLAT_MAJORS


def spell(pitch_class: int, flat: bool) -> str:
    return (FLATS if flat else NAMES)[int(pitch_class) % 12]


def ring_name(pitch_class: int, steps, root: float = 0) -> str:
    """A note's name on the ring: as the key writes it when it is in the
    scale (E major: G#), else as the circle is written, sharps to the right
    of C, flats to its left (the bottom as the key goes)."""
    flat = flats(steps, root)
    if pitch_class % 12 in pitch_classes(steps, root):
        return spell(pitch_class, flat)
    index = ring_index(pitch_class)
    if index == 6:
        return spell(pitch_class, flat)
    return spell(pitch_class, index > 6)


def name(root: float, steps=piano.MAJOR) -> str:
    """The root's name as the key writes it: "Bb" in Bb major, "A#" in B major."""
    if root != int(root):
        return f"{root:g}"
    return spell(int(root), flats(steps, root))


def degree_label(pitch_class: int, steps, root: float = 0) -> str:
    """The degree a pitch class has in the scale, within one octave from the
    root: in D major F# is "2"; a note between two degrees a fraction."""
    semis = int(round((pitch_class - root) % 12))
    return pe.degree_text(pe.degree_at(semis, list(piano.usable_steps(steps))))


@dataclass(frozen=True)
class Chord:
    degrees: tuple[int, int, int]  # Renardo degrees, (0, 2, 4)
    numeral: str  # "I", "ii", "vii°"
    name: str  # "C", "Dm", "Bdim"

    def code(self) -> str:
        return f"({', '.join(str(d) for d in self.degrees)})"


def chords(steps, root: float = 0) -> list[Chord]:
    """The triads of a seven-note scale, one on each degree (stacked
    thirds: degree, +2, +4); none for other scales."""
    steps = list(piano.usable_steps(steps))
    if len(steps) != 7:
        return []
    out, flat = [], flats(steps, root)
    for d in range(7):
        base = pe.semitone(d, steps)
        third = pe.semitone(d + 2, steps) - base
        fifth = pe.semitone(d + 4, steps) - base
        kind, look = TRIADS.get((third, fifth), ("?", "upper"))
        numeral = NUMERALS[d] if look.startswith("upper") else NUMERALS[d].lower()
        numeral += look.removeprefix("upper").removeprefix("lower")
        tone = base + root
        letter = spell(int(tone), flat) if tone == int(tone) else f"{tone:g}"
        out.append(Chord((d, d + 2, d + 4), numeral, letter + kind))
    return out


def midi_notes(degrees, steps, root: float = 0, octave: int = 5) -> list[int]:
    """The MIDI notes Renardo plays for degrees (oct=5: degree 0 is C4 + root)."""
    steps = list(piano.usable_steps(steps))
    return [int(round(60 + 12 * (octave - 5) + root + pe.semitone(d, steps))) for d in degrees]


def scale_run(steps, root: float = 0) -> list[int]:
    """The scale up one octave from its root and back to it, as MIDI notes."""
    size = len(piano.usable_steps(steps))
    return midi_notes(range(size + 1), steps, root)


def shape_warning(old_steps, new_steps) -> str:
    """A note when the number of degrees changes (7 -> 5): melodies change
    their shape, not only their key."""
    a, b = len(piano.usable_steps(old_steps)), len(piano.usable_steps(new_steps))
    return "" if a == b else f"{a} → {b} degrees: melodies change shape"


# --- mood --------------------------------------------------------------------------------

# how a scale sounds, in two words; the modes ordered from bright to dark
MOODS = {
    "lydianAug": "bright, strange",
    "lydian": "bright, dreamy",
    "major": "bright, settled",
    "mixolydian": "open, bluesy",
    "dorian": "wistful, hopeful",
    "minor": "sad, serious",
    "aeolian": "sad, serious",
    "phrygian": "dark, Spanish",
    "locrian": "unstable, tense",
    "harmonicMinor": "exotic, yearning",
    "melodicMinor": "smooth, jazzy",
    "minMaj": "smooth, jazzy",
    "harmonicMajor": "bright, bittersweet",
    "lydianDom": "bright, restless",
    "majorPentatonic": "open, sunny",
    "minorPentatonic": "earthy, bluesy",
    "blues": "gritty, bluesy",
    "wholeTone": "floating, dreamlike",
    "diminished": "tense, eerie",
    "halfWhole": "tense, eerie",
    "wholeHalf": "tense, eerie",
    "hungarianMinor": "dramatic, exotic",
    "chromatic": "every note",
}
# a scale without seven notes: how bright it sounds, as the modes count (major 0)
BRIGHTNESS = {"majorPentatonic": 0, "minorPentatonic": -3, "blues": -3, "wholeTone": 1}
BRIGHTEST, DARKEST = 2, -5  # lydian augmented, locrian


def brightness(steps, scale: str = "") -> float | None:
    """How bright a scale sounds: each degree raised against major one
    brighter, each lowered one darker (lydian +1, dorian -2, locrian -5).
    Worked out for seven notes, else known for a few (None: not known)."""
    steps = piano.usable_steps(steps)
    if len(steps) == 7:
        return float(sum(steps) - sum(piano.MAJOR))
    return BRIGHTNESS.get(scale)


def mood(scale: str) -> str:
    return MOODS.get(scale, "")


# a scale's colour: warm with a major third, cool with a minor one; light
# the brighter it sounds within its kind (Sebastian, 2026-12-28)
WARM = ("#5c3a1e", "#f2a54a")  # dark brown (mixolydian) .. light orange (lydian)
COOL = ("#2f3338", "#8db6e3")  # anthracite (locrian) .. light blue (melodic minor, dorian)
WARM_RANGE = (-1.0, 1.0)  # mixolydian .. lydian
COOL_RANGE = (-5.0, -1.0)  # locrian .. melodic minor


def mood_colour(steps, scale: str = "") -> str | None:
    """The colour of how a scale sounds (None: neither third, or its
    brightness not known)."""
    from .theme import blend

    value = brightness(steps, scale)
    held = piano.usable_steps(steps)
    if value is None or (4 in held) == (3 in held):
        return None
    ends, (low, high) = (WARM, WARM_RANGE) if 4 in held else (COOL, COOL_RANGE)
    t = max(0.0, min(1.0, (value - low) / (high - low)))
    return blend(ends[0], ends[1], t)


# --- code --------------------------------------------------------------------------------


def root_code(root: float, quoted: bool, steps=piano.MAJOR) -> str:
    """`Root.default` takes a name ("D", "Bb"), a player's `root=` a number."""
    if root == int(root):
        return f'"{name(root, steps)}"' if quoted else str(int(root) % 12)
    return f"{root:g}"


def global_code(scale: str, root: float, steps=piano.MAJOR) -> str:
    """For every player: Renardo's Scale.default and Root.default (a name
    keeps the scale's name, see docs/renardo-internals.md)."""
    return f'Scale.default = "{scale}"\nRoot.default = {root_code(root, True, steps)}'


def set_keywords(text: str, call: pe.MelodyCall, values: dict[str, str]) -> tuple[int, int, str]:
    """(first line, last line, their new text): the call with `name=value`
    for each of `values`, replaced where it is, else added at the end."""
    lines = text.split("\n")
    body = lines[call.line - 1 : call.end_line]
    edits, added = [], []
    for key, value in values.items():
        arg = call.keywords.get(key)
        if arg is not None and arg.line == arg.end_line:
            edits.append((arg.line, arg.start, arg.end, value))
        elif arg is None:
            added.append(f"{key}={value}")
    if added:
        edits.append(last_in(lines, call.close, ", ".join(added)))
    for row, a, b, new in sorted(edits, reverse=True):
        k = row - call.line
        body[k] = body[k][:a] + new + body[k][b:]
    return call.line, call.end_line, "\n".join(body)


def line_code(
    text: str,
    call: pe.MelodyCall,
    scale: str,
    root: float,
    keep_notes: bool = False,
    old: tuple[list, float] | None = None,
    new_steps: list | None = None,
) -> tuple[int, int, str]:
    """The line in a new key: `scale=Scale.<scale>, root=<root>`. With
    `keep_notes`, its degrees written anew so that it sounds as before
    (`old`: the steps and root it was in; a note outside the new scale a
    degree between two). Raises pe.Unsupported for a line the piano roll
    could not read either."""
    values = {"scale": f"Scale.{scale}", "root": root_code(root, False)}
    if not keep_notes:
        return set_keywords(text, call, values)
    old_steps, old_root = old or (list(piano.MAJOR), 0.0)
    old_steps = list(piano.usable_steps(old_steps))
    new = list(piano.usable_steps(new_steps or piano.MAJOR))
    roll = pe.parse(call)
    for note in roll.notes:
        pitch = pe.semitone(note.degree, old_steps) + old_root - root
        note.degree = pe.degree_at(int(round(pitch)), new)
    roll.scale = scale
    first, last, body = pe.write(text, call, roll)
    lines = text.split("\n")
    lines[first - 1 : last] = body.split("\n")
    again = pe.find("\n".join(lines), first)
    if again is None:
        return first, last, body
    return first, last, set_keywords("\n".join(lines), again, values)[2]
