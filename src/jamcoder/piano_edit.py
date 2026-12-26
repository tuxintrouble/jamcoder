"""The piano roll's model (no Tk): a melodic player's line as notes with a
start, a scale degree and a length, and back.

    p1 >> pluck([0, 2, (0, 4)], dur=[1, 1/2, 3/2], sus=[1/2, 1/2, 3/2])

Renardo plays event after event: the n-th takes the n-th degree (a tuple
is a chord), the n-th `dur` (how long until the next one) and the n-th
`sus` (how long it sounds, `dur` when not given); every list repeats on
its own. `None` as a degree is an event without a sound (Renardo sends no
note without a frequency), and so is `rest(x)` as a `dur`. A tuple in `sus`
gives each note of a chord its own length (Renardo unpacks the chord note
by note, `group_modi`): `[(0, 2, 4)]` with `sus=[(4, 1, 1)]` holds the root.
The roll unrolls that to the length where all lists meet again. Written
back, notes that start together are one chord, a gap before the first note
a `None`, and `sus` only where a note is not as long as its step (a tuple
where the notes of a chord differ). A value per event (amp, pan …) is kept
per start time.

Times need not be on a grid: a played-in take without one lies on 1/48
of a beat. The grid then only helps to place and drag; such notes stay where
they are and show so.

Rows are scale degrees (0 the root, 7 the octave above in a scale of 7
steps); the code stays Renardo's own `[0, 2, 4]`. A tone between two of
the scale is a degree between them, as Renardo reads it (`midi()` in
renardo_lib/Scale.py): in major C# is 0.5, half way from 0 (C) to 1 (D).
The keys view of the roll shows all semitones so.
"""

from __future__ import annotations

import ast
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from fractions import Fraction

from .blocks import find_block
from .sample_edit import _column, last_in, no_blanks

GRIDS = (Fraction(1), Fraction(1, 2), Fraction(1, 3), Fraction(1, 4), Fraction(1, 6),
         Fraction(1, 8), Fraction(1, 12), Fraction(1, 16))  # fmt: skip
FINEST = Fraction(1, 48)  # a time the roll keeps: a take without a grid lies on it
OFF_GRID = Fraction(1, 4)  # the grid shown for times on none of GRIDS
MAX_EVENTS = 128  # where all lists meet again: more is not a roll any more
MAX_BEATS = 64
BAR = Fraction(4)  # beats: the roll grows and shrinks by bars
DEFAULT_DUR = Fraction(1)  # Renardo's, when the line has no `dur`
NOT_PARAMS = ("dur", "sus", "oct", "scale", "root", "degree", "delay")
# the parameter row's suggestions: (lowest, highest, default)
PARAMS = {
    "amp": (0.0, 1.0, 1.0),
    "pan": (-1.0, 1.0, 0.0),
    "echo": (0.0, 1.0, 0.0),
    "room": (0.0, 1.0, 0.0),
}
NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
SKIP_SYNTHS = ("play", "loop", "audioin", "stretch")  # not notes of a scale


class Unsupported(ValueError):
    """The line holds something the roll cannot show (a var, a generator …)."""


@dataclass(frozen=True)
class Rest:
    beats: Fraction


class _Silent:
    """`None` as a degree: a step that sounds no note."""

    def __repr__(self) -> str:
        return "None"


SILENT = _Silent()


@dataclass
class Note:
    start: Fraction
    degree: Fraction  # 0 the root; between two whole ones a tone between them
    length: Fraction


@dataclass
class Roll:
    notes: list[Note]
    length: Fraction  # beats, where it loops
    grid: Fraction = Fraction(1, 4)
    # a value per event for a parameter, by the event's start
    params: dict[str, dict[Fraction, float]] = field(default_factory=dict)
    locked: set[str] = field(default_factory=set)  # code, not numbers: left alone
    scale: str | None = None  # a scale chosen in the roll: `scale=Scale.<name>` in the line

    def starts(self) -> list[Fraction]:
        return sorted({n.start for n in self.notes})

    def at(self, start: Fraction, degree: int) -> Note | None:
        """The note sounding at `start` in that row, if any."""
        for note in self.notes:
            if note.degree == degree and note.start <= start < note.start + note.length:
                return note
        return None

    def add(self, start: Fraction, degree: int, length: Fraction) -> Note:
        note = Note(start, degree, max(self.grid, length))
        self.notes.append(note)
        return note

    def remove(self, note: Note) -> None:
        self.notes = [n for n in self.notes if n is not note]

    def value(self, name: str, start: Fraction) -> float:
        found = self.params.get(name, {})
        return found.get(start, param_range(name)[2])

    def set_value(self, name: str, start: Fraction, value: float) -> None:
        self.params.setdefault(name, {})[start] = value


def filled(roll: Roll, bar: Fraction = BAR) -> Fraction:
    """The roll's length from its notes: the bars they fill, at least one.
    A loop shorter than a bar stays so while its notes fit in it."""
    end = max((n.start + n.length for n in roll.notes), default=Fraction(0))
    if roll.length < bar and end <= roll.length:
        return roll.length
    return min(Fraction(MAX_BEATS), max(bar, math.ceil(end / bar) * bar))


def _towards(time: Fraction, grid: Fraction, strength: Fraction) -> Fraction:
    """`time` moved `strength` (0..1) of the way to the nearest grid line,
    kept on the finest time the roll holds."""
    target = round(time / grid) * grid
    moved = time + (target - time) * strength
    return round(moved / FINEST) * FINEST


def quantize(roll: Roll, grid: Fraction, strength: float = 1.0, lengths: bool = False,
             only: list[Note] | None = None) -> int:  # fmt: skip
    """The notes' starts (and with `lengths` their ends) moved towards the
    grid: 1.0 onto it, 0.5 half the way; `only`: just these (a selection).
    A value per event (amp …) goes with its start. Returns how many notes
    moved."""
    part = Fraction(max(0.0, min(1.0, strength))).limit_denominator(100)
    moved, keys = 0, {}
    picked = roll.notes if only is None else [n for n in roll.notes if _among(n, only)]
    for note in roll.notes:
        if not _among(note, picked):
            keys.setdefault(note.start, note.start)  # a start one stays on keeps its value
    for note in picked:
        start = min(_towards(note.start, grid, part), roll.length - FINEST)
        end = start + note.length
        if lengths:  # a note shorter than the grid stays at least as long as it was
            end = max(_towards(note.start + note.length, grid, part),
                      start + min(grid, note.length))  # fmt: skip
        if (start, end - start) != (note.start, note.length):
            moved += 1
        keys.setdefault(note.start, start)
        note.start, note.length = start, end - start
    kept: dict[tuple, Note] = {}  # two of one row landing together: the longer stays
    for note in roll.notes:
        other = kept.get((note.start, note.degree))
        if other is None or note.length > other.length:
            kept[(note.start, note.degree)] = note
    roll.notes = list(kept.values())
    for name, values in roll.params.items():  # a value goes with its start
        again: dict[Fraction, float] = {}
        for old, value in values.items():
            again.setdefault(keys.get(old, old), value)
        roll.params[name] = again
    return moved


def _among(note: Note, notes: list[Note]) -> bool:
    """`note` itself in `notes` (not an equal one)."""
    return any(n is note for n in notes)


def move(roll: Roll, picked: list[Note], beats: Fraction, degree: Callable) -> bool:
    """The picked notes `beats` later (earlier if negative), each to the
    degree `degree(note)` gives (None: no row there). Nothing moves if one
    would leave the roll (before 0, past the longest loop, off the rows).
    A note of the others where a moved one lands goes; a value per event
    moves with a start all of whose notes move. Returns whether they moved."""
    target = []
    for note in picked:
        start, row = note.start + beats, degree(note)
        if start < 0 or start + note.length > MAX_BEATS or row is None:
            return False
        target.append((note, start, row))
    others = [n for n in roll.notes if not _among(n, picked)]
    staying = {n.start for n in others}
    moving = {n.start for n in picked} - staying
    landed = {(start, row) for _, start, row in target}
    roll.notes = [n for n in others if (n.start, n.degree) not in landed] + list(picked)
    for note, start, row in target:
        note.start, note.degree = start, row
    for name, values in roll.params.items():
        again = {k: v for k, v in values.items() if k not in moving}
        for old in moving:
            if old in values:
                again[old + beats] = values[old]
        roll.params[name] = again
    return True


def clip(roll: Roll, notes: list[Note]) -> list[tuple]:
    """The notes for the clipboard: (start from the first one's, degree,
    length, {parameter: value at its start}), in time order."""
    if not notes:
        return []
    first = min(n.start for n in notes)
    return [
        (n.start - first, n.degree, n.length,
         {name: values[n.start] for name, values in roll.params.items() if n.start in values})
        for n in sorted(notes, key=lambda n: (n.start, n.degree))
    ]  # fmt: skip


def paste(roll: Roll, items: list[tuple], at: Fraction, degree: Callable | None = None
          ) -> list[Note] | None:  # fmt: skip
    """The clipboard's notes into the roll from beat `at`, each at the degree
    `degree(its degree)` gives (None: no row there; without: as they were),
    with their values. A note there of the same row and start goes. Returns
    the new notes, or None (and nothing changes) if one would leave the roll."""
    placed = []
    for start, row, length, values in items:
        new_row = degree(row) if degree is not None else row
        start = at + start
        if new_row is None or start < 0 or start + length > MAX_BEATS:
            return None
        placed.append((Note(start, new_row, length), values))
    landed = {(n.start, n.degree) for n, _ in placed}
    roll.notes = [n for n in roll.notes if (n.start, n.degree) not in landed]
    for note, values in placed:
        roll.notes.append(note)
        for name, value in values.items():
            roll.set_value(name, note.start, value)
    return [n for n, _ in placed]


def span(notes: list[Note], grid: Fraction) -> Fraction:
    """How far a duplicate goes (Ctrl+D): from the first note's start to
    the last one's end, made up to a beat, two beats or whole bars (below a
    beat to grid steps), so that the copy starts on the same beat of its
    bar as the notes (as a DAW duplicates a loop)."""
    first = min(n.start for n in notes)
    length = max(n.start + n.length for n in notes) - first
    if length < 1:
        return max(grid, math.ceil(length / grid) * grid)
    if length <= 2:
        return Fraction(1) if length == 1 else Fraction(2)
    return max(1, math.ceil(length / BAR)) * BAR


def rescale(roll: Roll, old: list, new: list) -> int:
    """The notes in another scale, each at the same pitch: its degree in
    the new one. Returns how many moved to the nearest semitone (a quarter
    tone has none)."""
    moved = 0
    for note in roll.notes:
        pitch = semitone(note.degree, old)
        if pitch != round(pitch):
            moved += 1
        note.degree = degree_at(round(pitch), new)
    return moved


def param_range(name: str) -> tuple[float, float, float]:
    return PARAMS.get(name, (0.0, 1.0, 0.0))


# --- the line ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Arg:
    value: object  # see _value; None: code that is no literal
    line: int  # 1-based; columns end exclusive
    start: int
    end: int
    end_line: int  # where `end` is


@dataclass(frozen=True)
class MelodyCall:
    """`p1 >> pluck([0, 2, 4], dur=1/2, oct=4)` in the code."""

    player: str
    synth: str
    line: int  # the statement's first and last line
    end_line: int
    degrees: Arg | None  # the first argument; None: there is none (degree 0)
    close: tuple[int, int]  # (line, column) of the closing ")"
    keywords: dict = field(default_factory=dict)  # name -> Arg
    key_at: dict = field(default_factory=dict)  # name -> (line, column) of `name=`


def _value(node: ast.AST):
    """A number (a Fraction), a tuple of them, a list (also `P[…]`) of
    those or of `rest(x)`; anything else None."""
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return Fraction(node.value).limit_denominator(48)
    if isinstance(node, ast.Constant) and node.value is None:
        return SILENT
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        inner = _value(node.operand)
        return -inner if isinstance(inner, Fraction) else None
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Div, ast.Mult, ast.Add)):
        a, b = _value(node.left), _value(node.right)
        if isinstance(a, Fraction) and isinstance(b, Fraction):
            if isinstance(node.op, ast.Div):
                return a / b if b else None
            return a * b if isinstance(node.op, ast.Mult) else a + b
        return None
    if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "rest" and node.args:
        beats = _value(node.args[0])
        return Rest(beats) if isinstance(beats, Fraction) else None
    if isinstance(node, ast.Tuple):
        items = [_value(e) for e in node.elts]
        return tuple(items) if items and all(isinstance(i, Fraction) for i in items) else None
    if isinstance(node, ast.Subscript) and getattr(node.value, "id", "") == "P":
        inner = node.slice
        elts = inner.elts if isinstance(inner, ast.Tuple) else [inner]
        return _list(elts)
    if isinstance(node, ast.List):
        return _list(node.elts)
    return None


def _list(elts: list[ast.AST]) -> list | None:
    items = [_value(e) for e in elts]
    if not items or any(i is None or isinstance(i, list) for i in items):
        return None  # nested lists alternate in Renardo: no roll
    return items


def find(text: str, line: int, skip: tuple = SKIP_SYNTHS) -> MelodyCall | None:
    """The `x >> synth(…)` statement of notes that covers `line`, or None
    (None too for the synths in `skip`)."""
    block = find_block(text, line)
    if block is None:
        return None
    lines = text.split("\n")
    try:
        tree = ast.parse(block.code)
    except SyntaxError:
        return None
    first = block.first_line - 1

    def at(node_line: int, byte_col: int) -> tuple[int, int]:
        real = node_line + first
        return real, _column(lines[real - 1], byte_col)

    def arg(node: ast.AST) -> Arg:
        row, a = at(node.lineno, node.col_offset)
        until, b = at(node.end_lineno, node.end_col_offset)
        return Arg(_value(node), row, a, b, until)

    for statement in tree.body:
        top, bottom = statement.lineno + first, statement.end_lineno + first
        if not top <= line <= bottom or not isinstance(statement, ast.Expr):
            continue
        expr = statement.value
        if not (isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.RShift)):
            continue
        call = expr.right
        if not (isinstance(expr.left, ast.Name) and isinstance(call, ast.Call)):
            continue
        synth = getattr(call.func, "id", "")
        if not synth or synth in skip:
            return None
        return MelodyCall(
            player=expr.left.id,
            synth=synth,
            line=top,
            end_line=bottom,
            degrees=arg(call.args[0]) if call.args else None,
            close=at(call.end_lineno, call.end_col_offset - 1),
            keywords={k.arg: arg(k.value) for k in call.keywords if k.arg},
            key_at={k.arg: at(k.lineno, k.col_offset) for k in call.keywords if k.arg},
        )
    return None


# --- reading ---------------------------------------------------------------------------------


def _as_list(value, name: str) -> list:
    if value is None:
        raise Unsupported(f"{name} is code, not numbers")
    return value if isinstance(value, list) else [value]


def _degrees(item) -> tuple[Fraction, ...]:
    if item is SILENT:
        return ()
    found = item if isinstance(item, tuple) else (item,)
    if not all(isinstance(d, Fraction) for d in found):
        raise Unsupported("a degree is no number")
    return tuple(found)


def grid_of(times: list[Fraction]) -> Fraction:
    """The coarsest grid every time is on; for times on none (a take played
    without a grid) a quarter beat to place by, the notes where they are."""
    if not all((t / FINEST).denominator == 1 for t in times):
        raise Unsupported("times finer than 1/48 of a beat")
    for grid in sorted(GRIDS, reverse=True):
        if all((t / grid).denominator == 1 for t in times):
            return grid
    return OFF_GRID


def _lengths(item, chord: tuple, d: Fraction) -> list[Fraction]:
    """The length of each note of `chord` from one `sus` item (a number, or
    a tuple: one each, round again where the chord has more), `d` without."""
    if item is None:
        return [d] * len(chord)
    if isinstance(item, tuple):
        if len(chord) < 2:
            raise Unsupported("a sus of several lengths for a single note")
        return [item[k % len(item)] for k in range(len(chord))]
    return [item] * len(chord)


def parse(call: MelodyCall) -> Roll:
    """The notes of the line, unrolled to where all its lists meet again."""
    degrees = _as_list(call.degrees.value, "the degree") if call.degrees else [Fraction(0)]
    kw = call.keywords
    durs = _as_list(kw["dur"].value, "dur") if "dur" in kw else [DEFAULT_DUR]
    sus = _as_list(kw["sus"].value, "sus") if "sus" in kw else None
    params: dict[str, list] = {}
    locked = set()
    for name, arg in kw.items():
        if name in NOT_PARAMS:
            continue
        value = arg.value
        items = value if isinstance(value, list) else [value]
        if value is None or not all(isinstance(i, Fraction) for i in items):
            locked.add(name)
        else:
            params[name] = items
    for d in durs:
        beats = d.beats if isinstance(d, Rest) else d
        if not isinstance(beats, Fraction) or beats <= 0:
            raise Unsupported("a dur is no positive number")
    lengths = [len(degrees), len(durs), *(len(p) for p in params.values())]
    if sus is not None:
        flat = [x for s in sus for x in (s if isinstance(s, tuple) else (s,))]
        if not all(isinstance(s, Fraction) and s > 0 for s in flat):
            raise Unsupported("a sus is no positive number")
        lengths.append(len(sus))
    events = math.lcm(*lengths)
    if events > MAX_EVENTS:
        raise Unsupported(f"{events} events till it repeats (at most {MAX_EVENTS})")
    notes, values, times = [], {name: {} for name in params}, []
    t = Fraction(0)
    for i in range(events):
        d = durs[i % len(durs)]
        if isinstance(d, Rest):
            t += d.beats
            continue
        chord = _degrees(degrees[i % len(degrees)])
        each = _lengths(sus[i % len(sus)] if sus is not None else None, chord, d)
        for degree, length in zip(chord, each, strict=True):
            if not any(n.start == t and n.degree == degree for n in notes):
                notes.append(Note(t, degree, length))
        for name, items in params.items():
            values[name][t] = float(items[i % len(items)])
        times.extend((t, *each))
        t += d
        if t > MAX_BEATS:
            raise Unsupported(f"longer than {MAX_BEATS} beats")
    times.append(t)
    return Roll(notes, t, grid_of(times), values, locked)


# --- writing ---------------------------------------------------------------------------------


def number(value: Fraction | float) -> str:
    """1 -> "1", 1/2 -> "1/2", 0.25 as a parameter -> "0.25"."""
    if isinstance(value, float):
        return str(int(value)) if value == int(value) else f"{value:g}"
    return str(value.numerator) if value.denominator == 1 else str(value)


def _listed(items: list[str]) -> str:
    return items[0] if len(set(items)) == 1 else f"[{', '.join(items)}]"


def degree_text(degree: Fraction | int) -> str:
    """2 -> "2", 5/2 -> "2.5", 4/3 -> "4/3" (Renardo takes both)."""
    degree = Fraction(degree)
    if degree.denominator == 1:
        return str(degree.numerator)
    decimal = f"{float(degree):.3f}".rstrip("0")
    return decimal if Fraction(decimal) == degree else str(degree)


def semitone(degree: Fraction | int, steps: list) -> float:
    """Semitones above the root of a degree in a scale (`steps`), as
    Renardo counts it: a degree between two goes that part of the way."""
    size = len(steps)
    low = math.floor(degree)
    index = low % size
    ladder = [float(s) for s in steps] + [12.0]
    micro = float(degree - low) * (ladder[index + 1] - ladder[index])
    return 12 * (low // size) + ladder[index] + micro


def degree_at(semitones: int, steps: list) -> Fraction:
    """The degree of a semitone above the root (the reverse of `semitone`):
    a tone of the scale is a whole degree, one between a part of the way."""
    size = len(steps)
    octave, within = divmod(semitones, 12)
    ladder = [Fraction(s).limit_denominator(48) for s in steps] + [Fraction(12)]
    index = max(k for k in range(size) if ladder[k] <= within)
    part = (within - ladder[index]) / (ladder[index + 1] - ladder[index])
    return octave * size + index + part


def merge_take(roll: Roll, notes: list[dict], offset: float, steps: list,
               root: float = 0, octave: int = 5) -> int:  # fmt: skip
    """A keyboard take played into the roll, laid over what is there (an
    overdub): each note ({"beat", "note", "velocity", "length"}, MIDI as it
    sounded) at `offset + beat` round the roll's length, as long as held
    (to 1/48 of a beat, at most to the end), with its velocity as `amp` if
    the line has amp values. A note where one of that row starts already
    goes. Returns how many were added."""
    length = roll.length
    added = 0
    for item in notes:
        start = Fraction(float(offset) + float(item["beat"])).limit_denominator(48 * 64)
        start = round(start % length / FINEST) * FINEST % length
        held = round(Fraction(float(item.get("length") or 0)).limit_denominator(48 * 64) / FINEST)
        held = min(max(FINEST, held * FINEST), length - start)
        degree = degree_of_midi(int(item["note"]), steps, root, octave)
        if any(n.start == start and n.degree == degree for n in roll.notes):
            continue
        roll.notes.append(Note(start, degree, held))
        if "amp" in roll.params:
            roll.set_value("amp", start, round(int(item.get("velocity") or 100) / 127, 2))
        added += 1
    return added


def degree_of_midi(note: int, steps: list, root: float = 0, octave: int = 5) -> Fraction:
    """The degree a MIDI note is in a scale (C5 = 60 the root of octave 5)."""
    return degree_at(int(round(note - 12 * octave - root)), steps)


def midi_of(degree: Fraction, steps: list, root: float = 0, octave: int = 5) -> int:
    """The MIDI note a degree sounds (the nearest, for a quarter tone)."""
    return int(round(12 * octave + root + semitone(degree, steps)))


def chord_text(degrees: list[Fraction]) -> str:
    """How Renardo writes these degrees at once: `2`, `(0, 2, 4)`."""
    texts_ = [degree_text(d) for d in sorted(set(degrees))]
    return texts_[0] if len(texts_) == 1 else f"({', '.join(texts_)})"


def note_name_at(semitones: float, root: float = 0, octave: int = 5) -> str:
    semis = int(round(root + semitones))
    return f"{NAMES[semis % 12]}{octave + semis // 12}"


def explain(degree: Fraction, steps: list, scale: str = "", root: float = 0,
            octave: int = 5) -> str:  # fmt: skip
    """What a degree is, in a few words: "D#5 · 1.5: between 1 (D) and 2 (E)"."""
    if not steps:
        return f"degree {degree_text(degree)}"
    size = len(steps)
    name = note_name_at(semitone(degree, steps), root, octave)
    text = f"{name} · {degree_text(degree)}"
    if Fraction(degree).denominator != 1:
        low = math.floor(degree)
        a = note_name_at(semitone(low, steps), root, octave)[:-1].rstrip("-")
        b = note_name_at(semitone(low + 1, steps), root, octave)[:-1].rstrip("-")
        out = f" not in {scale}" if scale else ""
        return f"{text}: between {low} ({a}) and {low + 1} ({b}),{out}".rstrip(",")
    whole = int(degree)
    octaves, index = divmod(whole, size)
    if octaves:
        word = "up" if octaves > 0 else "down"
        return (
            f"{text} = {index} {'+' if octaves > 0 else '−'} {abs(octaves) * size}: "
            f"{abs(octaves)} octave{'s' if abs(octaves) > 1 else ''} {word}"
        )
    return f"{text}: note {index + 1} of {scale or 'the scale'}"


def events(roll: Roll) -> list[tuple[Fraction, tuple[Fraction, ...] | None, Fraction, object]]:
    """(start, degrees or None for the rest before the first note, dur, sus):
    `sus` a length, or a tuple of one per degree where a chord's differ."""
    starts = roll.starts()
    if not starts:
        return []
    out = []
    if starts[0] > 0:
        out.append((Fraction(0), None, starts[0], starts[0]))
    for k, start in enumerate(starts):
        here = [n for n in roll.notes if n.start == start]
        step = (starts[k + 1] if k + 1 < len(starts) else roll.length) - start
        degrees = tuple(sorted({n.degree for n in here}))
        each = tuple(max(n.length for n in here if n.degree == d) for d in degrees)
        out.append((start, degrees, step, each[0] if len(set(each)) == 1 else each))
    return out


def _sus_text(sus) -> str:
    return f"({', '.join(number(s) for s in sus)})" if isinstance(sus, tuple) else number(sus)


def texts(roll: Roll) -> dict[str, str | None]:
    """The code of each part: "degrees", "dur", "sus" (None: as dur) and
    every parameter (None: all at its default)."""
    found = events(roll)
    if not found:
        empty: dict[str, str | None] = {"degrees": "[0]", "dur": number(roll.length), "sus": None}
        if roll.scale:
            empty["scale"] = f"Scale.{roll.scale}"
        return empty

    def degree(d: tuple[Fraction, ...] | None) -> str:
        if d is None:
            return "None"
        texts_ = [degree_text(x) for x in d]
        return texts_[0] if len(texts_) == 1 else f"({', '.join(texts_)})"

    out: dict[str, str | None] = {
        "degrees": f"[{', '.join(degree(d) for _, d, _, _ in found)}]",
        "dur": _listed([number(s) for _, _, s, _ in found]),
    }
    out["sus"] = (
        None
        if all(s == u for _, _, s, u in found)
        else _listed([_sus_text(u) for _, _, _, u in found])
    )
    if roll.scale:
        out["scale"] = f"Scale.{roll.scale}"
    for name in roll.params:
        if name in roll.locked:
            continue
        values = [roll.value(name, start) for start, _, _, _ in found]
        default = param_range(name)[2]
        out[name] = (
            None
            if all(v == default for v in values)
            else _listed([number(float(v)) for v in values])
        )
    return out


def _without(lines: list[str], call: MelodyCall, key: str) -> tuple[int, int, int, str]:
    """The edit that takes `key=…` out, with its comma."""
    line, start = call.key_at[key]
    end = call.keywords[key].end
    text = lines[line - 1]
    after = text[end:]
    if after.lstrip().startswith(","):
        end += len(after) - len(after.lstrip()) + 1
        end += len(text[end:]) - len(text[end:].lstrip(" "))
    else:
        before = text[:start].rstrip(" ")
        if before.endswith(","):
            start = len(before) - 1
    return line, start, end, ""


def write(text: str, call: MelodyCall, roll: Roll) -> tuple[int, int, str]:
    """(first line, last line, their new text): the line with the roll's
    degrees, dur, sus and parameters; everything else as it was."""
    lines = text.split("\n")
    body = lines[call.line - 1 : call.end_line]
    parts = texts(roll)
    edits: list[tuple[int, int, int, str]] = []
    added, gone = [], []
    degrees = parts.pop("degrees")
    if call.degrees is not None:
        a = call.degrees
        edits.append((a.line, a.start, a.end, degrees))
    elif call.keywords:  # before the first keyword
        first = min(call.key_at.values())
        edits.append((first[0], first[1], first[1], degrees + ", "))
    else:
        added.append(degrees)
    for name, value in parts.items():
        arg = call.keywords.get(name)
        if value is not None and arg is not None:
            edits.append((arg.line, arg.start, arg.end, value))
        elif value is not None and not (name == "dur" and value == number(DEFAULT_DUR)):
            added.append(f"{name}={value}")
        elif value is None and arg is not None and (name == "sus" or isinstance(arg.value, list)):
            gone.append(name)
    if gone:  # one at a time: the commas of two side by side would overlap
        edits.append(_without(lines, call, gone[0]))
    if added:
        edits.append(last_in(lines, call.close, ", ".join(added)))
    for row, a, b, new in sorted(edits, reverse=True):
        k = row - call.line
        body[k] = body[k][:a] + new + body[k][b:]
    body = no_blanks(body, lines[call.line - 1 : call.end_line])
    if len(gone) > 1:
        lines[call.line - 1 : call.end_line] = body
        again = find("\n".join(lines), call.line)
        if again is not None:
            return call.line, call.end_line, write("\n".join(lines), again, roll)[2]
    return call.line, call.end_line, "\n".join(body)


def statement(player: str, synth: str, roll: Roll) -> str:
    """A new player for the roll."""
    parts = texts(roll)
    words = [parts.pop("degrees")]
    for name, value in parts.items():
        if value is not None and not (name == "dur" and value == number(DEFAULT_DUR)):
            words.append(f"{name}={value}")
    return f"{player} >> {synth}({', '.join(words)})"


def note_name(degree: int, steps: list, root: float = 0, octave: int = 5) -> str:
    """The name of a degree in a scale (`steps`: its semitones), "E5"."""
    if not steps:
        return ""
    size = len(steps)
    semis = int(round(root + float(steps[degree % size]) + 12 * (degree // size)))
    return f"{NAMES[semis % 12]}{octave + semis // 12}"
