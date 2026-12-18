"""The sample editor's logic, without Tk: a `loop(…)` statement read from
the code, the cut it plays (where it starts, how long, in how many slices
and in which order), and that cut written back into the statement.

Renardo's `loop(file, pos, dur=…, tempo=…)` counts `pos` (its `degree`) in
beats of the file when `tempo=` gives the file's tempo, and plays the file
at the clock's tempo (renardo-internals.md). So a cut is code only:

    l1 >> loop("rec/take1", 2, dur=4, tempo=120)             # from beat 2, 4 beats
    l1 >> loop("rec/take1", [0, 2, 1, 3], dur=1, tempo=120)  # slices, in another order
    l1 >> loop("rec/take1", [0, 1, 0, 3], dur=[1, 1, rest(1), 1], tempo=120)  # one left out
    l1 >> loop("rec/take1", dur=16, tempo=120, rate=-1)            # backwards
    l1 >> loop("rec/take1", [0, 2, 1, 3], dur=1, tempo=120, rate=[1, -1, 1, 1])  # one of them

A slice backwards plays from its end to its start (Renardo moves `pos` on
by `sus` for a negative `rate`; loop_back.py in the agent makes that right
when the clock's tempo is not the file's). The file is never changed."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field, replace
from fractions import Fraction

from .blocks import find_block

SLICES = (1, 2, 3, 4, 6, 8, 12, 16)
SYNTHS = ("loop", "stretch")  # stretch: Warp1 over the whole file, pos and tempo unused
SNAPS = {"1/16": 0.25, "1/8": 0.5, "1/4": 1.0, "1/2": 2.0, "bar": 4.0, "off": 0.0}  # in beats
TEMPO_RANGE = (60.0, 200.0)  # a guessed tempo lies in here


@dataclass(frozen=True)
class Arg:
    value: object  # a number, a list of numbers (None for `rest(…)`), or None: no literal
    line: int  # where its source stands: line (1-based), columns (end exclusive)
    start: int
    end: int


@dataclass(frozen=True)
class LoopCall:
    """`l1 >> loop("rec/take1", 2, dur=4, tempo=120)` in the code."""

    player: str
    name: str  # the file as the code names it
    line: int  # the statement's first and last line, 1-based
    end_line: int
    name_end: tuple[int, int]  # (line, column) after the file name: a `pos` goes there
    close: tuple[int, int]  # (line, column) of the closing ")"
    pos: Arg | None
    keywords: dict = field(default_factory=dict)  # dur, sus, tempo, rate -> Arg
    name_start: tuple[int, int] = (0, 0)  # (line, column) of the file name's quote
    synth: str = "loop"  # or "stretch": the whole file over `dur`, its pitch kept
    synth_at: tuple[int, int, int] = (0, 0, 0)  # (line, start, end) of the synth's name
    key_at: dict = field(default_factory=dict)  # keyword -> (line, column) of its name


@dataclass(frozen=True)
class Cut:
    """What of the file plays: from beat `start` for `length` beats (beats
    of the file, at its `tempo`), in `slices` equal slices played in
    `order` (a slice's number, or None: left out); `back`: which steps
    play backwards (one for each step; empty: none)."""

    beats: float  # the whole file
    tempo: float
    start: float = 0.0
    length: float = 0.0
    slices: int = 1
    order: tuple = (0,)
    back: tuple = ()

    @property
    def slice_beats(self) -> float:
        return self.length / self.slices if self.slices else self.length

    @property
    def backs(self) -> tuple:
        """For each step: backwards?"""
        return tuple(bool(b) for b in self.back[: len(self.order)]) + (False,) * max(
            0, len(self.order) - len(self.back)
        )

    @property
    def all_back(self) -> bool:
        """Every step that plays goes backwards."""
        played = [b for b, i in zip(self.backs, self.order, strict=True) if i is not None]
        return bool(played) and all(played)

    def turned(self) -> Cut:
        """The whole cut backwards: its steps the other way round, each one
        reversed (in one piece: `rate=-1`); twice is as it was."""
        backs = tuple(not b for b in reversed(self.backs))
        return replace(self, order=tuple(reversed(self.order)), back=backs if any(backs) else ())

    def flipped(self, k: int) -> Cut:
        """Step `k` the other way round."""
        backs = list(self.backs)
        backs[k] = not backs[k]
        return replace(self, back=tuple(backs) if any(backs) else ())

    def sliced(self, slices: int) -> Cut:
        """In `slices` slices, played in their order (a piece played backwards
        stays so: the slices from the last, each backwards)."""
        slices = max(1, int(slices))
        cut = replace(self, slices=slices, order=tuple(range(slices)), back=())
        return cut.turned() if self.all_back and self.slices <= 1 else cut

    def moved(self, start: float | None = None, end: float | None = None) -> Cut:
        """A new start and/or end (beats of the file), kept inside the file."""
        first = self.start if start is None else start
        last = self.start + self.length if end is None else end
        first = min(max(0.0, first), self.beats)
        last = min(max(first, last), self.beats)
        return replace(self, start=first, length=last - first)

    def trimmed(self) -> Cut:
        """Only its ends: the file from start to end in one piece, forwards."""
        return replace(self, slices=1, order=(0,), back=())

    def dragged(self, which: str, beat: float, grid: float = 0.0) -> Cut:
        """Its `which` end ("start" or "end") moved to `beat`, on the `grid`
        (beats; 0: anywhere). On the grid the length stays a whole number of
        its steps, so the loop keeps to the beat: the end counts from the
        start, and moving the start pulls an end that is off the grid (the
        file's end, often) back onto it."""
        if not grid:
            return self.moved(**{which: beat})
        if which == "start":
            cut = self.moved(start=snapped(beat, grid))
        else:
            cut = self.moved(end=self.start + max(grid, snapped(beat - self.start, grid)))
        return cut.fitted(grid)

    def fitted(self, grid: float) -> Cut:
        """Its length a whole number of `grid` steps (at least one, if the file has room)."""
        steps = int(self.length / grid + 1e-6)
        room = int((self.beats - self.start) / grid + 1e-6)
        steps = max(steps, min(1, room))
        return replace(self, length=steps * grid) if steps else self


# --- reading the code ------------------------------------------------------------------


def _column(line_text: str, byte_col: int) -> int:
    """ast counts columns in UTF-8 bytes."""
    return len(line_text.encode("utf-8")[:byte_col].decode("utf-8", errors="ignore"))


def _literal(node: ast.AST):
    """A number, a list of numbers and `rest(n)` (as None), else None."""
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        inner = _literal(node.operand)
        return -inner if isinstance(inner, (int, float)) else None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        a, b = _literal(node.left), _literal(node.right)
        if isinstance(a, (int, float)) and isinstance(b, (int, float)) and b:
            return a / b
    if isinstance(node, ast.List):
        items = []
        for item in node.elts:
            if isinstance(item, ast.Call) and getattr(item.func, "id", "") == "rest":
                items.append(None)
                continue
            value = _literal(item)
            if not isinstance(value, (int, float)):
                return None
            items.append(value)
        return items
    return None


def find(text: str, line: int) -> LoopCall | None:
    """The `x >> loop(…)` statement that covers `line`, or None."""
    block = find_block(text, line)
    if block is None:
        return None
    lines = text.split("\n")
    try:
        tree = ast.parse(block.code)
    except SyntaxError:
        return None
    first = block.first_line - 1  # the block's lines are counted from here

    def at(node_line: int, byte_col: int) -> tuple[int, int]:
        real = node_line + first
        return real, _column(lines[real - 1], byte_col)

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
        if getattr(call.func, "id", "") not in SYNTHS or not call.args:
            continue
        file_node = call.args[0]
        if not (isinstance(file_node, ast.Constant) and isinstance(file_node.value, str)):
            return None

        def arg(node: ast.AST) -> Arg:
            where, start = at(node.lineno, node.col_offset)
            _, end = at(node.end_lineno, node.end_col_offset)
            return Arg(_literal(node), where, start, end)

        keywords = {k.arg: arg(k.value) for k in call.keywords if k.arg}
        key_at = {k.arg: at(k.lineno, k.col_offset) for k in call.keywords if k.arg}
        if "pos" in keywords:
            pos = keywords.pop("pos")
        else:
            pos = arg(call.args[1]) if len(call.args) > 1 else None
        return LoopCall(
            player=expr.left.id,
            name=file_node.value,
            line=top,
            end_line=bottom,
            name_end=at(file_node.end_lineno, file_node.end_col_offset),
            name_start=at(file_node.lineno, file_node.col_offset),
            synth=call.func.id,
            synth_at=(
                *at(call.func.lineno, call.func.col_offset),
                at(call.func.end_lineno, call.func.end_col_offset)[1],
            ),  # fmt: skip
            close=at(call.end_lineno, call.end_col_offset - 1),
            pos=pos,
            keywords=keywords,
            key_at=key_at,
        )
    return None


# --- the cut -----------------------------------------------------------------------------


def guess_tempo(seconds: float, beats: float | None = None, bpm: float = 120.0) -> float:
    """The file's tempo: from `beats` (the code's `dur`) if that gives one
    in TEMPO_RANGE, else the whole number of beats (1, 2, 4, 8 … or bars)
    whose tempo is nearest `bpm`."""
    if seconds <= 0:
        return bpm
    low, high = TEMPO_RANGE
    if beats and low <= beats * 60.0 / seconds <= high:
        return _tidy(beats * 60.0 / seconds)
    counts = [n for n in (1, 2, 3, 4, 6, 8, 12, 16, 24, 32, 48, 64, 96, 128)]
    tempos = [n * 60.0 / seconds for n in counts]
    fitting = [t for t in tempos if low <= t <= high] or tempos
    return _tidy(min(fitting, key=lambda t: abs(t - bpm)))


def _tidy(tempo: float) -> float:
    whole = round(tempo)
    return float(whole) if abs(tempo - whole) < 0.05 else round(tempo, 2)


def cut_of(call: LoopCall | None, seconds: float, bpm: float = 120.0) -> Cut:
    """The cut a statement plays (`call` None: the whole file)."""
    words = call.keywords if call is not None else {}
    dur = words["dur"].value if "dur" in words else None
    tempo = words["tempo"].value if "tempo" in words else None
    plain_dur = dur if isinstance(dur, (int, float)) else None
    steps = [d for d in dur if d is not None] if isinstance(dur, list) else []
    step = plain_dur or (steps[0] if steps else None)
    pos = call.pos.value if call is not None and call.pos is not None else None
    if not isinstance(tempo, (int, float)) or tempo <= 0:
        hint = plain_dur if not isinstance(pos, list) else None
        tempo = guess_tempo(seconds, hint, bpm)
    beats = seconds * tempo / 60.0
    if isinstance(pos, list) and pos and step and all(isinstance(p, (int, float)) for p in pos):
        start = min(pos)
        order = [round((p - start) / step) for p in pos]
        if isinstance(dur, list) and len(dur) == len(pos):  # rest(…) leaves a slice out
            order = [None if d is None else o for o, d in zip(order, dur, strict=True)]
        slices = max([o for o in order if o is not None], default=0) + 1
        slices = max(slices, len(pos))
        cut = Cut(beats, float(tempo), float(start), slices * step, slices, tuple(order))
        return replace(cut, back=_backs(call, len(order))).moved()  # inside the file
    start = float(pos) if isinstance(pos, (int, float)) else 0.0
    length = float(plain_dur) if plain_dur else beats - start
    return Cut(beats, float(tempo), start, length, back=_backs(call, 1)).moved()


def _signs(value) -> list[bool] | bool | None:
    """A `rate` of -1/1 (True: backwards) or a list of them; None: another rate."""
    if isinstance(value, (int, float)) and abs(value) == 1:
        return value < 0
    if (
        isinstance(value, list)
        and value
        and all(isinstance(v, (int, float)) and abs(v) == 1 for v in value)
    ):
        return [v < 0 for v in value]
    return None


def rate_ours(call: LoopCall | None) -> bool:
    """Its `rate` is ours to write: none, or -1/1 for all steps or each."""
    if call is None or "rate" not in call.keywords:
        return True
    return _signs(call.keywords["rate"].value) is not None


def _backs(call: LoopCall | None, steps: int) -> tuple:
    if call is None or "rate" not in call.keywords:
        return ()
    signs = _signs(call.keywords["rate"].value)
    if isinstance(signs, bool):
        return (True,) * steps if signs else ()
    if isinstance(signs, list) and len(signs) == steps and any(signs):
        return tuple(signs)
    return ()


def number(value: float) -> str:
    """A number as code: 2, 0.5, 1/3."""
    exact = Fraction(value).limit_denominator(16)
    if abs(float(exact) - value) < 1e-6:
        if exact.denominator == 1:
            return str(exact.numerator)
        if exact.denominator in (2, 4, 8, 16):
            return f"{float(exact):g}"
        return f"{exact.numerator}/{exact.denominator}"
    return f"{round(value, 4):g}"


def args_of(cut: Cut) -> dict[str, str]:
    """The cut as code: {"pos", "dur", "tempo", "rate"} (no "pos" for the
    start of the file, no "rate" if nothing goes backwards)."""
    out = {"tempo": number(cut.tempo)}
    if cut.all_back:
        out["rate"] = "-1"
    elif any(cut.backs):
        out["rate"] = "[" + ", ".join("-1" if b else "1" for b in cut.backs) + "]"
    if cut.slices <= 1:
        if cut.start:
            out["pos"] = number(cut.start)
        out["dur"] = number(cut.length)
        return _ordered(out)
    step = cut.slice_beats
    out["pos"] = "[" + ", ".join(
        number(cut.start + (i if i is not None else 0) * step) for i in cut.order
    ) + "]"  # fmt: skip
    if any(i is None for i in cut.order):
        each = number(step)
        out["dur"] = "[" + ", ".join(
            each if i is not None else f"rest({each})" for i in cut.order
        ) + "]"  # fmt: skip
    else:
        out["dur"] = number(step)
    return _ordered(out)


def _ordered(words: dict[str, str]) -> dict[str, str]:
    return {key: words[key] for key in ("pos", "dur", "tempo", "rate") if key in words}


def last_in(lines: list[str], close: tuple[int, int], words: str) -> tuple[int, int, int, str]:
    """The edit that puts `words` (`sus=2, pan=1`) last in a call whose `)`
    is at `close`; one that stands alone: at the end of the line above it."""
    row, col = close
    before = lines[row - 1][:col].rstrip()
    while not before and row > 1:
        row -= 1
        before = re.sub(r"\s+#[^'\"]*$", "", lines[row - 1]).rstrip()
        col = len(before)
    if before.endswith("("):
        return row, col, col, words
    return row, col, col, f" {words}," if before.endswith(",") else f", {words}"


def no_blanks(body: list[str], was: list[str]) -> list[str]:
    """`body` without the lines an edit left blank: a blank line ends the block."""
    return [row for row, old in zip(body, was, strict=True) if row.strip() or not old.strip()]


def write(
    text: str, call: LoopCall, cut: Cut, name: str | None = None, synth: str | None = None
) -> tuple[int, int, str]:
    """(first line, last line, new text of those lines): the statement with
    the cut's `pos`, `dur` and `tempo` (and file `name` or `synth`, if
    another); everything else as it was. `stretch` keeps `pos` and `tempo`
    (it does not use them), so the line goes back to `loop` as it was.
    A `rate` that is not -1/1 stays as it was (rate_ours)."""
    lines = text.split("\n")
    body = lines[call.line - 1 : call.end_line]
    wanted = args_of(cut)
    edits: list[tuple[int, int, int, str]] = []  # (line, start, end, text)
    if synth is not None and synth != call.synth:
        edits.append((*call.synth_at, synth))
    if name is not None and name != call.name:
        (line, start), (_, end) = call.name_start, call.name_end
        edits.append((line, start, end, '"' + name.replace("\\", "/") + '"'))
    if call.pos is not None:
        a = call.pos
        if "pos" in wanted:
            edits.append((a.line, a.start, a.end, wanted["pos"]))
        else:
            edits.append((a.line, a.start, a.end, "0"))
    elif "pos" in wanted:
        line, col = call.name_end
        edits.append((line, col, col, f", {wanted['pos']}"))
    appended = []
    keys = ["dur", "tempo"]
    if rate_ours(call):
        keys.append("rate")
        if "rate" in call.keywords and "rate" not in wanted:
            edits.append(_without(lines, call, "rate"))
    for key in keys:
        if key not in wanted:
            continue
        if key in call.keywords:
            a = call.keywords[key]
            edits.append((a.line, a.start, a.end, wanted[key]))
        else:
            appended.append(f"{key}={wanted[key]}")
    if appended:
        edits.append(last_in(lines, call.close, ", ".join(appended)))
    for line, start, end, new in sorted(edits, reverse=True):
        row = line - call.line
        body[row] = body[row][:start] + new + body[row][end:]
    body = no_blanks(body, lines[call.line - 1 : call.end_line])
    return call.line, call.end_line, "\n".join(body)


def _without(lines: list[str], call: LoopCall, key: str) -> tuple[int, int, int, str]:
    """The edit that takes `key=…` out, with its comma (on its own line)."""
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


def snapped(beat: float, step: float) -> float:
    return round(beat / step) * step if step > 0 else beat


def statement(player: str, name: str, cut: Cut, synth: str = "loop") -> str:
    """A new player for a cut: `s1 >> loop("drums/beat", 2, dur=4, tempo=120)`."""
    words = args_of(cut)
    pos = f", {words.pop('pos')}" if "pos" in words else ""
    rest = ", ".join(f"{key}={words[key]}" for key in ("dur", "tempo", "rate") if key in words)
    return f'{player} >> {synth}("{name}"{pos}, {rest})'


def name_for(path: str, folders: list[str]) -> str:
    """How `loop()` names a file: below one of the sample `folders` without
    its extension (as Renardo searches them), else its whole path."""
    from pathlib import Path

    file = Path(path).expanduser().resolve()
    for folder in folders:
        if not folder:
            continue
        try:
            relative = file.relative_to(Path(folder).expanduser().resolve())
        except ValueError:
            continue
        return relative.with_suffix("").as_posix()
    return str(file)


def steps_of(cut: Cut) -> list[tuple[float | None, float]]:
    """What the cut plays, one step after another: (beat of the file, beats);
    None as the beat for a step left out."""
    if cut.slices <= 1:
        return [(cut.start, cut.length)]
    step = cut.slice_beats
    return [(None if i is None else cut.start + i * step, step) for i in cut.order]


def seconds_of(cut: Cut) -> list[tuple[float | None, float, bool]]:
    """The cut's steps in seconds of the file, for saving it: (from, how
    long, backwards)."""
    each = 60.0 / cut.tempo
    return [
        (None if b is None else b * each, n * each, back)
        for (b, n), back in zip(steps_of(cut), cut.backs, strict=True)
    ]


def whole(cut: Cut) -> bool:
    """The cut is all of the file, in one piece, forwards: what `stretch` can play."""
    return (
        cut.slices <= 1
        and cut.start < 1e-6
        and abs(cut.length - cut.beats) < 1e-3
        and not any(cut.backs)
    )


def order_text(order: tuple, back: tuple = ()) -> str:
    """The steps as typed: "1 3r 3 -" (slices counted from 1, "r" backwards,
    "-" left out)."""
    backs = (tuple(back) + (False,) * len(order))[: len(order)]
    steps = zip(order, backs, strict=True)
    return " ".join("-" if i is None else f"{i + 1}{'r' if b else ''}" for i, b in steps)


def parse_order(text: str, slices: int) -> tuple[tuple, tuple] | None:
    """Typed steps, "1 3r 3 -" (or "1,3r,3,-", "1 3 3 0"): one for each slice
    (so the line reads back as the same cut); (order, back), None if that is not so."""
    words = text.replace(",", " ").lower().split()
    if not words:
        return None
    order, back = [], []
    for word in words:
        if word in ("-", "–", ".", "0"):
            order.append(None)
            back.append(False)
            continue
        reverse = word.endswith("r")
        word = word.removesuffix("r")
        if not (word.isdigit() and 1 <= int(word) <= slices):
            return None
        order.append(int(word) - 1)
        back.append(reverse)
    if len(order) != slices:
        return None
    return tuple(order), tuple(back) if any(back) else ()
