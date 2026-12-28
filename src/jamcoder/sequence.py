"""The sequence view's plan: what the `after`s of a text play one after the
other, without Tk and without Renardo.

`plan` starts at the first scene (or block) with an `after` and follows the
chain: each step lasts `times` runs of the longest player of the block that
holds the `after` (of the whole scene for a scene's own `after`, a block of
its own under the heading; `run_beats`, by the agent's rules in arrange.py: every
list of the player comes round together; random or a var: bars), up to the
next bar line. A scene step plays the scene's clips (and what it keeps), a
player's block replaces only its column, no target stops the block's
players. The chain ends where it comes back (↻), when nothing plays any
more, or at a step without `after`, which plays on (drawn open).

`now_at` puts the agent's running `after` on the plan: which step, how far.
"""

from __future__ import annotations

import ast
import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from fractions import Fraction

from jamcoder_agent import arrange

from . import launcher, pattern_eval

MAX_STEPS = 32  # a longer chain is cut (it comes back long before, as a rule)
OPEN_BARS = 4  # a step that plays on is drawn this long
SAMPLE_SYNTHS = ("play",)  # their dur is 1/2 by default (Players.py: SamplePlayer)
_CHANGING = re.compile(r"\b\w*var\(")


@dataclass
class Segment:
    column: str  # the launcher column (a player, or a group)
    start: float  # beats from the plan's start
    end: float
    row: int
    label: str
    colour: str  # a pad colour name, as the launcher's lights
    open: bool = False  # it plays on: no after ends it
    line: int = 0  # where a click goes: the step's after if this block holds it, else the block


@dataclass
class Mark:
    beat: float
    name: str  # the step's scene or block; "↻ intro" where the chain comes back; "■"
    line: int = 0  # where a click goes: the step's after (else its first block)
    node: tuple = ()  # a step's start: ("scene", row) or ("clip", first line); () for ↻ ■ ?


@dataclass
class Step:
    name: str
    start: float
    length: float
    players: tuple[str, ...]  # of the block whose after ends it
    scene: object = None  # the after's target, as written
    player: object = None
    times: int = 1
    line: int = 0  # its after


@dataclass
class Plan:
    segments: list[Segment] = field(default_factory=list)
    marks: list[Mark] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)
    end: float = 0.0
    start: tuple = ()  # its first step: ("scene", row) or ("clip", first line)

    @property
    def empty(self) -> bool:
        return not self.marks


# --- how long a run is ------------------------------------------------------------


def _play_steps(text: str) -> int:
    """Steps of one round of a play string: [..] {..} <..> are one step, an
    alternation (..) one step that takes as many rounds as it has parts."""
    pairs = {"[": "]", "(": ")", "{": "}", "<": ">"}
    steps, rounds, depth, inner, opener = 0, 1, 0, 0, ""
    for char in text:
        if depth == 0:
            steps += 1
            if char in pairs:
                opener, depth, inner = char, 1, 0
        elif char == opener:
            depth += 1
        elif char == pairs[opener]:
            depth -= 1
            if depth == 0 and opener == "(" and inner:
                rounds = math.lcm(rounds, inner)
        elif depth == 1:
            inner += 1
    return max(1, steps) * rounds


def _unknown(code: str) -> bool:
    return bool(pattern_eval.RANDOM.search(code) or _CHANGING.search(code))


def _pattern(node: ast.AST):
    """The pattern of an argument, rest(x) as x (a step all the same)."""
    try:
        source = ast.unparse(node)
        if _unknown(source):
            return None
        source = re.sub(r"\brest\(([^()]*)\)", lambda m: m.group(1) or "1", source)
        return pattern_eval._as_pattern(pattern_eval._eval(ast.parse(source, mode="eval").body))
    except Exception:
        return None


def _length(node: ast.AST) -> int | None:
    """The played length of a note or list argument; None if not worked out."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return _play_steps(node.value)
    value = _pattern(node)
    return None if value is None else pattern_eval._played_length(value)


def _durs(node: ast.AST | None, synth: str) -> list[float] | None:
    """The durations of one round (rest(x) counts x); None if not worked out."""
    if node is None:
        return [0.5 if synth in SAMPLE_SYNTHS else 1.0]
    value = _pattern(node)
    if value is None:
        return None
    out = []
    for i in range(pattern_eval._played_length(value)):
        step = pattern_eval._step(value, i)
        if not isinstance(step, Fraction):
            return None
        out.append(float(step))
    return out


def run_beats(line: str) -> float | None:
    """Beats of one run of the player `name >> synth(…)` on `line`, or None
    (no fixed run: random notes or durations, a var, not worked out)."""
    try:
        tree = ast.parse(line.strip())
    except SyntaxError:
        return None
    expr = tree.body[0].value if tree.body and isinstance(tree.body[0], ast.Expr) else None
    if not (isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.RShift)):
        return None
    call = expr.right
    if not isinstance(call, ast.Call):
        return None
    lengths = []
    if call.args:
        found = _length(call.args[0])
        if found is None:
            return None
        lengths.append(found)
    dur = None
    for keyword in call.keywords:
        if keyword.arg == "dur":
            dur = keyword.value
        elif keyword.arg and isinstance(keyword.value, (ast.List, ast.Subscript)):
            found = _length(keyword.value)
            if found is not None:  # a random effect list does not change the notes
                lengths.append(found)
    durs = _durs(dur, getattr(call.func, "id", ""))
    return None if durs is None else arrange.run_length(lengths, durs)


def step_length(block: str, times: int, bar: float) -> float:
    """`times` runs of the block's longest player, on to the next bar line;
    without a fixed run, `times` bars (as the agent counts)."""
    runs = [run_beats(line) for line in block.splitlines() if ">>" in line]
    fixed = [r for r in runs if r is not None]
    return arrange.end_beat(0.0, max(1, int(times)), max(fixed) if fixed else None, bar)


def block_after(text: str) -> dict | None:
    """The last `after(…)` of a block (the one that counts): times, scene,
    player, as the agent reads them."""
    if "after(" not in text:
        return None
    from .backends.fake import after_calls  # the same reading as offline

    found = after_calls(text)
    return found[-1] if found else None


# --- the chain --------------------------------------------------------------------


class _Walker:
    """Walks the chain; `seen` ends it where it reaches a step already
    planned (↻)."""

    def __init__(self, grid: launcher.Grid, lines: Callable[[int, int], str],
                 colour_of: Callable, bar: float) -> None:  # fmt: skip
        self.grid, self.lines, self.colour_of, self.bar = grid, lines, colour_of, bar
        self.seen: set = set()

    def after_of(self, clip) -> dict | None:
        for first, last in clip.blocks:
            found = block_after(self.lines(first, last))
            if found is not None:
                return found
        return None

    def scene_after(self, row: int, clips: list) -> launcher.Clip | None:
        """A scene's own after (a block of its own under the heading) as a
        clip of the whole scene: its columns, its players."""
        own = self.grid.scene_afters.get(row)
        if own is None:
            return None
        span = tuple(sorted({n for c in clips for n in c.span}))
        players = tuple(dict.fromkeys(p for c in clips for p in c.players))
        return launcher.Clip(span[0] if span else 0, row, span, own[0], own[1], "", players)

    def column(self, n: int) -> str:
        columns = self.grid.columns
        return columns[n - 1] if 0 < n <= len(columns) else ""

    def after_line(self, clip) -> int:
        """The line of the last after(…) in the clip's blocks, else 0."""
        found = 0
        for first, last in clip.blocks:
            for offset, line in enumerate(self.lines(first, last).splitlines()):
                if line.lstrip().startswith("after("):
                    found = first + offset
        return found

    def label_in(self, clip, column: str) -> str:
        """A clip's label in one column's lane: a block of several players
        without a name of its own shows what this player plays there."""
        if clip.split and clip.line_mark(column)[1]:  # a mark on its line
            return clip.line_mark(column)[1]
        if not clip.split or clip.label != " ".join(clip.players)[: len(clip.label)]:
            return clip.label
        start = re.compile(rf"^\s*{re.escape(column)}\s*>>")
        for first, last in clip.blocks:
            for line in self.lines(first, last).splitlines():
                if start.match(line):
                    at = launcher.comment_start(line)
                    code = (line if at is None else line[:at]).split(">>", 1)[1].strip()
                    return " ".join(code.split()) or column
        return clip.label

    def name_of(self, node: tuple) -> str:
        kind, where = node
        if kind == "scene":
            return self.grid.scene_names.get(where, f"scene {where}")
        return where.label or ", ".join(where.players)

    def walk(self, node: tuple, playing: dict, beat: float, track: Track) -> None:  # noqa: C901
        """Lays the chain from `node` into `track`."""
        bar = self.bar
        for _ in range(MAX_STEPS):
            kind, where = node
            key = (kind, where if kind == "scene" else where.first_line)
            name = self.name_of(node)
            if key in self.seen:
                track.marks.append(Mark(beat, f"↻ {name}"))
                break
            self.seen.add(key)
            mark = Mark(beat, name, node=key)
            track.marks.append(mark)
            if kind == "scene":
                clips = sorted(self.grid.row(where), key=lambda c: c.first_line)
                if self.grid.scenes:  # as a scene button: what it has no block for stops
                    kept = self.grid.keeps.get(where, frozenset())
                    playing = {c: v for c, v in playing.items() if c in kept}
            else:
                clips = [where]
            playing = dict(playing)
            for clip in clips:
                for n in clip.span:
                    column = self.column(n)
                    playing[column] = (clip.row, self.label_in(clip, column),
                                       self.colour_of(clip, column),
                                               clip.first_line)  # fmt: skip
            holder = self.scene_after(where, clips) if kind == "scene" else None
            counted = clips if holder is not None else []  # a scene's after: all its blocks
            holder = holder or next((c for c in clips if self.after_of(c)), None)
            jump = self.after_line(holder) if holder is not None else 0
            mark.line = jump or (clips[0].first_line if clips else 0)
            asked = self.after_of(holder) if holder is not None else None
            if asked is None:  # plays on: the end of this walk
                track.lay(playing, beat, OPEN_BARS * bar, name, mark.line, open_=True)
                beat += OPEN_BARS * bar
                break
            text = "\n".join(self.lines(a, b) for c in counted or [holder] for a, b in c.blocks)
            if asked.get("bars") is not None:  # bars, whatever plays
                length = arrange.end_beat(0.0, max(1, int(asked["bars"])), None, bar)
            else:
                length = step_length(text, asked.get("times") or 1, bar)
            track.lay(playing, beat, length, name, mark.line, holder=holder, jump=jump)
            scene, player = asked.get("scene"), asked.get("player")
            track.steps.append(Step(name, beat, length, tuple(holder.players), scene, player,
                                    int(asked.get("bars") or asked.get("times") or 1),
                                    mark.line))  # fmt: skip
            beat += length
            if scene is None and player is None:  # a stop: the block's players go
                gone = {self.column(n) for n in holder.span}
                playing = {c: v for c, v in playing.items() if c not in gone}
                track.marks.append(Mark(beat, "■", line=jump))
                if playing:
                    track.lay(playing, beat, OPEN_BARS * bar, "", 0, open_=True)
                    beat += OPEN_BARS * bar
                break
            if isinstance(scene, (list, tuple)) or isinstance(player, (list, tuple)):
                track.marks.append(Mark(beat, "? one target, not a list", line=jump))
                break
            found_kind, found = launcher.follow_up(self.grid, scene, player)
            if found_kind is None:
                track.marks.append(Mark(beat, f"? {found}", line=jump))
                break
            node = (found_kind, found)
        track.end = beat


@dataclass
class Track:
    segments: list[Segment] = field(default_factory=list)
    marks: list[Mark] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)
    end: float = 0.0

    def lay(self, playing: dict, start: float, length: float, name: str, line: int,
            open_: bool = False, holder=None, jump: int = 0) -> None:  # fmt: skip
        for col, (row, label, colour, first) in playing.items():
            to = jump if holder is not None and first == holder.first_line and jump else first
            self.segments.append(Segment(col, start, start + length, row, label, colour, open_, to))


def plan(grid: launcher.Grid, lines: Callable[[int, int], str], colour_of: Callable,
         bar: float = 4.0) -> Plan:  # fmt: skip
    """The chain of `grid` (the launcher grid of the text); `lines(first,
    last)` gives a block's text, `colour_of(clip, column)` its pad colour
    in that column's lane."""
    walker = _Walker(grid, lines, colour_of, bar or 4.0)
    with_after = [(c.first_line, c) for c in grid.clips if walker.after_of(c)]
    with_after += [(first, row) for row, (first, _last) in grid.scene_afters.items()]
    if not with_after:
        return Plan()
    track = Track()
    _line, first = min(with_after, key=lambda found: found[0])
    if isinstance(first, int):  # a scene's own after
        start = ("scene", first)
    else:
        start = ("scene", first.row) if grid.scenes else ("clip", first)
    walker.walk(start, {}, 0.0, track)
    return Plan(track.segments, track.marks, track.steps, track.end, track.marks[0].node)


def now_at(plan_: Plan, afters, beat: float) -> float | None:
    """Where the music is on the plan: the step whose block's `after` runs
    (a player in common, the same target), so far into it; None if none."""
    for after in afters:
        players = set(after.get("players") or ())
        for step in plan_.steps:
            same = step.scene == after.get("scene") and step.player == after.get("player")
            if same and players & set(step.players):
                into = max(0.0, beat - float(after.get("start") or 0))
                return step.start + min(into, step.length)
    return None


def step_at(plan_: Plan, beat: float, bar: float) -> tuple[Mark, float] | None:
    """The step a click on the time at `beat` starts, and the whole bars
    into it (none into a last step without after, nor its last bar)."""
    marks = [m for m in plan_.marks if m.node and m.beat <= beat]
    if not marks:
        return None
    mark = marks[-1]
    step = next((s for s in plan_.steps if s.start == mark.beat), None)
    if step is None:
        return mark, 0.0
    bars = int(max(0.0, beat - mark.beat) // bar)
    return mark, float(max(0, min(bars, int(step.length // bar) - 1)) * bar)


def has_after(plan_: Plan, node: tuple) -> bool:
    """The step that starts with `node` goes on (an after), not the plan's end."""
    mark = next((m for m in plan_.marks if m.node == node), None)
    return mark is not None and any(s.start == mark.beat for s in plan_.steps)


def bar_lines(start: float, end: float, bar: float) -> list[tuple[float, int]]:
    """[(beat, bar number)] of the bar lines in [start, end]; bar 1 is beat 0."""
    bar = bar or 4.0
    number = int(max(0.0, start) // bar)
    lines = []
    while number * bar <= end:
        lines.append((number * bar, number + 1))
        number += 1
    return lines
