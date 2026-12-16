"""The beat editor's logic, without Tk: a `play("…")` statement read from
the code, its play string as a grid of tracks and steps, and that grid
written back into the statement.

Renardo reads a play string (Patterns/Parse.py `feed`) as one step per
character; a space or `.` is a rest (no sample has that symbol):

    d1 >> play("x.o.")                 # four steps: kick, rest, snare, rest
    d1 >> play("x.[oo].")              # a step split in two (one event, two hits)
    d1 >> play("|x2|.o.")              # the third kick sample of the pack
    d1 >> play("<x...x...><..o...o.>")  # layers: both play at once, step by step
    d1 >> play("x.o.", amp=[1, 1, 0.6, 1])  # a value per step (amp, pan, rate …)

A track is one sample (its character and number); a step is one event of
the player, `dur` beats long, split into `sub` cells. Writing gives one
string when no two tracks hit the same cell, else one layer per track.
`(…)` and `{…}` (one of several each time round, a random one) have no
place in a grid: such a string is left alone (`Unsupported`).
"""

from __future__ import annotations

import ast
import math
from dataclasses import dataclass, field

from .blocks import find_block
from .sample_edit import Arg, _column, _literal, _without

REST = "."
RESTS = " ."
NOT_SAMPLES = "()[]{}<>|"  # Renardo's brackets: no character of a track
MAX_SUB = 8  # cells a step at most
MAX_STEPS = 64
STEPS = (4, 8, 12, 16, 24, 32)  # lengths offered
SUBS = (1, 2, 3, 4)
DEFAULT_DUR = 0.5
# the parameter row's suggestions: (lowest, highest, default) of a bar
PARAMS = {
    "amp": (0.0, 1.0, 1.0),
    "pan": (-1.0, 1.0, 0.0),
    "rate": (-2.0, 2.0, 1.0),  # below 0 backwards
    "echo": (0.0, 1.0, 0.0),
}
NOT_PARAMS = (
    "dur",
    "sample",
)  # the grid's own, or not one per step  # Renardo's `dur` for play (Players.py ~602)


class Unsupported(ValueError):
    """A play string the grid cannot show (the message says why)."""


@dataclass
class Track:
    char: str
    sample: int = 0  # `|x2|`: which sample of the character's folder; 0 the first
    cells: list[bool] = field(default_factory=list)

    @property
    def token(self) -> str:
        return f"|{self.char}{self.sample}|" if self.sample else self.char


@dataclass
class Beat:
    steps: int
    sub: int = 1
    tracks: list[Track] = field(default_factory=list)
    # a value per step for a parameter (amp, pan …): those read or edited
    params: dict[str, list[float]] = field(default_factory=dict)
    # parameters whose value in the code is no number (a var, a pattern): left alone
    locked: set[str] = field(default_factory=set)

    @property
    def cells(self) -> int:
        return self.steps * self.sub

    def track(self, char: str, sample: int = 0) -> Track:
        """The track of that sample, made (empty) if there is none."""
        for track in self.tracks:
            if (track.char, track.sample) == (char, sample):
                return track
        track = Track(char, sample, [False] * self.cells)
        self.tracks.append(track)
        return track

    def toggle(self, row: int, cell: int) -> None:
        cells = self.tracks[row].cells
        cells[cell] = not cells[cell]

    def resized(self, steps: int | None = None, sub: int | None = None) -> Beat:
        """Another length (steps repeat or are cut) or another split of the
        step (a hit stays on its place in time where the new cells have one)."""
        steps = steps or self.steps
        sub = sub or self.sub
        out = Beat(steps, sub, locked=set(self.locked))
        for track in self.tracks:
            cells = [False] * (steps * sub)
            for cell, on in enumerate(track.cells):
                if not on:
                    continue
                step, part = divmod(cell, self.sub)
                where = part * sub / self.sub
                if where == int(where):
                    for repeat in range(step, steps, self.steps):
                        cells[repeat * sub + int(where)] = True
            out.tracks.append(Track(track.char, track.sample, cells))
        for name, values in self.params.items():
            out.params[name] = [values[k % self.steps] for k in range(steps)]
        return out

    def values(self, name: str) -> list[float]:
        """The parameter's value for every step (its default where unset)."""
        found = self.params.get(name)
        return list(found) if found is not None else [param_range(name)[2]] * self.steps

    def set_value(self, name: str, step: int, value: float) -> None:
        if name not in self.params:
            self.params[name] = self.values(name)
        self.params[name][step] = value


@dataclass(frozen=True)
class PlayCall:
    """`d1 >> play("x.o.", dur=1/2)` in the code."""

    player: str
    pattern: str
    line: int  # the statement's first and last line, 1-based
    end_line: int
    string_at: tuple[int, int, int]  # (line, start, end) of the string literal
    quote: str
    close: tuple[int, int]  # (line, column) of the closing ")"
    keywords: dict = field(default_factory=dict)  # dur, amp, sample -> Arg
    key_at: dict = field(default_factory=dict)


def find(text: str, line: int) -> PlayCall | None:
    """The `x >> play("…")` statement that covers `line`, or None."""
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
        if getattr(call.func, "id", "") != "play" or not call.args:
            continue
        node = call.args[0]
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
            return None
        where, start = at(node.lineno, node.col_offset)
        end_line, end = at(node.end_lineno, node.end_col_offset)
        if end_line != where:
            return None  # a string over several lines: not ours
        source = lines[where - 1][start:end]
        if source[:1] not in "\"'" or source[:3] in ('"""', "'''"):
            return None  # a prefix (r"…", f"…") or a triple quote: left alone

        def arg(value: ast.AST) -> Arg:
            row, a = at(value.lineno, value.col_offset)
            _, b = at(value.end_lineno, value.end_col_offset)
            return Arg(_literal(value), row, a, b)

        return PlayCall(
            player=expr.left.id,
            pattern=node.value,
            line=top,
            end_line=bottom,
            string_at=(where, start, end),
            quote=source[0],
            close=at(call.end_lineno, call.end_col_offset - 1),
            keywords={k.arg: arg(k.value) for k in call.keywords if k.arg},
            key_at={k.arg: at(k.lineno, k.col_offset) for k in call.keywords if k.arg},
        )
    return None


# --- reading a play string ---------------------------------------------------------------


def _items(text: str) -> list[list[tuple[str, int] | None]]:
    """The steps of a string without layers: each a list of its cells' hits
    ((character, sample) or None for a rest)."""
    steps: list[list[tuple[str, int] | None]] = []
    i = 0
    while i < len(text):
        char = text[i]
        if char in "({":
            kind = "(…): one of them each time round" if char == "(" else "{…}: a random one"
            raise Unsupported(f"{kind} has no place in a grid")
        if char in ")}]>":
            raise Unsupported(f"{char!r} without its opening bracket")
        if char == "<":
            raise Unsupported("layers <…> mixed with steps outside them")
        if char == "[":
            end = text.find("]", i + 1)
            if end < 0:
                raise Unsupported("'[' without ']'")
            inner = _items(text[i + 1 : end])
            if not inner:
                raise Unsupported("empty [ ]")
            if any(len(cells) != 1 for cells in inner):
                raise Unsupported("[…] inside […]")
            steps.append([cells[0] for cells in inner])
            i = end + 1
            continue
        if char == "|":
            end = text.find("|", i + 1)
            body = text[i + 1 : end] if end > 0 else ""
            if len(body) < 2 or not body[1:].isdigit() or body[0] in NOT_SAMPLES + RESTS:
                raise Unsupported(f"|{body}| (only one character and a number)")
            steps.append([(body[0], int(body[1:]))])
            i = end + 1
            continue
        steps.append([None if char in RESTS else (char, 0)])
        i += 1
    return steps


def _layers(text: str) -> list[str]:
    """`<a><b>` as ["a", "b"]; a string without layers as [text]."""
    if not text.lstrip().startswith("<"):
        return [text]
    layers, i = [], 0
    while i < len(text):
        if text[i] == " ":
            i += 1
            continue
        if text[i] != "<":
            raise Unsupported("layers <…> mixed with steps outside them")
        end = text.find(">", i + 1)
        if end < 0:
            raise Unsupported("'<' without '>'")
        layers.append(text[i + 1 : end])
        i = end + 1
    return layers


def param_range(name: str) -> tuple[float, float, float]:
    """(lowest, highest, default) of a parameter's bars; another than the
    suggested ones goes from 0 to 1, 0 when unset."""
    return PARAMS.get(name, (0.0, 1.0, 0.0))


def _numbers(value) -> list[float] | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return [float(value)]
    if (
        isinstance(value, list)
        and value
        and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value)
    ):
        return [float(v) for v in value]
    return None


def parse(text: str, keywords: dict | None = None) -> Beat:
    """The grid of a play string; `keywords` the call's other values (name:
    a number, a list of numbers, or None for code that is no literal)."""
    layers = [_items(layer) for layer in _layers(text)]
    if not any(layers):
        return Beat(8)
    steps = math.lcm(*(len(layer) for layer in layers if layer))
    sub = math.lcm(*(len(cells) for layer in layers for cells in layer))
    if steps > MAX_STEPS:
        sizes = sorted({len(layer) for layer in layers if layer})
        if len(sizes) > 1:  # each layer comes round on its own: together only after all
            raise Unsupported(f"layers of {', '.join(map(str, sizes))} steps meet again"
                              f" after {steps} (at most {MAX_STEPS})")  # fmt: skip
        raise Unsupported(f"{steps} steps (at most {MAX_STEPS})")
    if sub > MAX_SUB:
        raise Unsupported(f"a step in {sub} parts (at most {MAX_SUB})")
    beat = Beat(steps, sub)
    for layer in layers:
        if not layer:
            continue
        for step in range(steps):
            cells = layer[step % len(layer)]
            width = sub // len(cells)
            for k, hit in enumerate(cells):
                if hit is not None:
                    beat.track(*hit).cells[step * sub + k * width] = True
    for name, value in (keywords or {}).items():
        if name in NOT_PARAMS:
            continue
        found = _numbers(value)
        if found is None:
            beat.locked.add(name)
        else:
            beat.params[name] = [found[k % len(found)] for k in range(steps)]
    return beat


# --- writing it ----------------------------------------------------------------------------


def _step_text(tokens: list[str | None]) -> str:
    """One step's cells as Renardo reads them: a token, or `[…]` in as few
    parts as hold its hits."""
    sub = len(tokens)
    for parts in range(1, sub + 1):
        if sub % parts:
            continue
        width = sub // parts
        if all(tokens[k] is None for k in range(sub) if k % width):
            picked = [tokens[k * width] or REST for k in range(parts)]
            return picked[0] if parts == 1 else "[" + "".join(picked) + "]"
    return "[" + "".join(t or REST for t in tokens) + "]"  # not reached


def _string(beat: Beat, tracks: list[Track]) -> str:
    out = []
    for step in range(beat.steps):
        tokens: list[str | None] = []
        for part in range(beat.sub):
            cell = step * beat.sub + part
            hits = [t.token for t in tracks if t.cells[cell]]
            tokens.append(hits[0] if hits else None)
        out.append(_step_text(tokens))
    return "".join(out)


def to_string(beat: Beat) -> str:
    """The play string of the grid (one string, or a layer per track when
    two tracks hit at once)."""
    used = [t for t in beat.tracks if any(t.cells)]
    if not used:
        return REST * beat.steps
    together = any(sum(t.cells[cell] for t in used) > 1 for cell in range(beat.cells))
    if not together:
        return _string(beat, used)
    return "".join(f"<{_string(beat, [t])}>" for t in used)


def number(value: float) -> str:
    return str(int(value)) if value == int(value) else f"{value:g}"


def param_text(beat: Beat, name: str) -> str | None:
    """`[1, 0.5, …]` for the code, one number when all steps have it, or
    None when all are at the default."""
    values = beat.params.get(name)
    if values is None or all(v == param_range(name)[2] for v in values):
        return None
    if all(v == values[0] for v in values):
        return number(values[0])
    return "[" + ", ".join(number(v) for v in values) + "]"


def params_text(beat: Beat) -> list[str]:
    """`name=value` of every parameter the grid gives a value."""
    texts = {name: param_text(beat, name) for name in beat.params if name not in beat.locked}
    return [f"{name}={text}" for name, text in texts.items() if text is not None]


def _literal_of(text: str):
    return ast.literal_eval(text)


def literal(text: str, quote: str = '"') -> str:
    escaped = text.replace("\\", "\\\\").replace(quote, "\\" + quote)
    return quote + escaped + quote


def write(text: str, call: PlayCall, beat: Beat) -> tuple[int, int, str]:
    """(first line, last line, new text of those lines): the statement with
    the grid's string and its parameters; everything else as it was. A
    parameter back at its default goes out if it was a list."""
    lines = text.split("\n")
    body = lines[call.line - 1 : call.end_line]
    edits: list[tuple[int, int, int, str]] = []
    line, start, end = call.string_at
    edits.append((line, start, end, literal(to_string(beat), call.quote)))
    added, gone = [], []
    for name in beat.params:
        if name in beat.locked:
            continue
        value = param_text(beat, name)
        arg = call.keywords.get(name)
        if value is not None and arg is not None:
            if _numbers(arg.value) != _numbers(_literal_of(value)):
                edits.append((arg.line, arg.start, arg.end, value))
        elif value is not None:
            added.append(f"{name}={value}")
        elif arg is not None and isinstance(arg.value, list):
            gone.append(name)
    if gone:  # one at a time: the commas of two side by side would overlap
        edits.append(_without(lines, call, gone[0]))  # type: ignore[arg-type]
    if added:
        row, col = call.close
        words = ", ".join(added)
        before = lines[row - 1][:col].rstrip()
        edits.append((row, col, col, f" {words}," if before.endswith(",") else f", {words}"))
    for row, a, b, new in sorted(edits, reverse=True):
        k = row - call.line
        body[k] = body[k][:a] + new + body[k][b:]
    if len(gone) > 1:  # the next one out, in the text as it is now
        lines[call.line - 1 : call.end_line] = body
        again = find("\n".join(lines), call.line)
        if again is not None:
            return write("\n".join(lines), again, beat)
    return call.line, call.end_line, "\n".join(body)


def statement(player: str, beat: Beat, dur: float = DEFAULT_DUR) -> str:
    """A new player for the grid."""
    words = [literal(to_string(beat))]
    if dur != DEFAULT_DUR:
        words.append(f"dur={number(dur)}")
    words.extend(params_text(beat))
    return f"{player} >> play({', '.join(words)})"


def dur_of(call: PlayCall | None) -> float | None:
    """The step's length in beats, if the code gives one number (None: a
    list or a var, the grid cannot show it as one)."""
    if call is None or "dur" not in call.keywords:
        return DEFAULT_DUR
    value = call.keywords["dur"].value
    return float(value) if isinstance(value, (int, float)) else None
