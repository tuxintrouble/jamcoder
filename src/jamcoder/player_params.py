"""The player view (`jcpar`): which parameters of a player sit on which control.

Sixteen controls a page (docs/konzept-steuerung.md): place 1 is the player's
strip, its volume (fader) and pan (knob); the other seven faders and seven
knobs hold its parameters.

`layout` is what a synth has, in a fixed order: its own arguments (faders),
the effects every player has, the most used first (knobs). `arrange` puts
them on pages as the code says (settings, page player view): page 1 holds
what the code gives the player, in the order it stands there, the rest
follows from page 2 on. A control keeps its place while the player is there
(`Kept`): a parameter does not jump away under the finger once its control
writes it into the line; one typed into the code goes to the end of the
code's part. Synth's inner arguments never get a control, nor what the
settings exclude (`dur`, `sus` at first). No Tk here: the panel draws what
this says.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

SLOTS = 7  # synth parameters and effects per page; place 1 is the strip
COLUMNS = SLOTS + 1  # a page's columns without a device that says otherwise


def set_columns(columns: int) -> bool:
    """A page as wide as the device that plays the player view (its device
    file's `columns`): place 1 the strip, the rest parameters. True if the
    width changed (the view is built again)."""
    global SLOTS
    slots = max(1, min(63, int(columns) - 1))
    changed, SLOTS = slots != SLOTS, slots
    return changed


NOT_ON_CONTROLS = frozenset(
    ("bus", "freq", "beat_dur", "gate", "amp", "pan", "sus", "dur", "buf", "input", "in")
)
SYNTH_FIRST = ("atk", "decay", "rel")
SYNTH_LAST = ("vib", "fmod", "blur", "rate", "peak", "level")
# the effects, the most used first; a pair that belongs together side by side
EFFECTS = (
    "lpf", "lpr", "hpf", "hpr", "room", "mix", "echo", "echotime", "shape", "chop",
    "crush", "bits", "dist", "drive", "lofi", "phaser", "phaserdepth", "chorus",
    "chorusrate", "ring", "bpf", "bpr", "mpf", "mpr", "formant", "coarse", "spin",
    "tremolo", "pshift", "vibdepth", "slide", "glide", "bend",
)  # fmt: skip
# What Renardo gives a player's note when its line says nothing: Player.reset
# sets atk, decay and rel from SimpleSynthDef.defaults and the base attributes
# (fmod, rate) to 0, whatever the synth's own file says (renardo-internals.md).
RENARDO_DEFAULTS = {"atk": 0.01, "decay": 0.01, "rel": 0.01, "fmod": 0.0, "rate": 0.0}
# ranges of synth arguments the parameter reference does not have
SYNTH_RANGES = {
    "atk": (0.0, 2.0),
    "decay": (0.0, 2.0),
    "rel": (0.0, 4.0),
    "fmod": (0.0, 8.0),
    "rate": (0.0, 4.0),
    "peak": (0.0, 1.0),
    "level": (0.0, 1.0),
    "cutoff": (200.0, 8000.0),
    "rq": (0.05, 1.0),
}
HZ = ("cutoff",)  # synth arguments in Hz besides the reference's


@dataclass(frozen=True)
class Param:
    name: str
    default: float | None  # what the player has when its line says nothing
    lo: float
    hi: float
    kind: str = "float"  # "hz" (a logarithmic knob), "int" or "float"
    doc: str = ""  # what it does, where the reference knows

    def unit(self, value: float) -> float:
        """Where `value` sits on the control, 0 … 1."""
        lo, hi = self.lo, self.hi
        if self.kind == "hz" and lo > 0 and hi > 0 and value > 0:
            where = (math.log(value) - math.log(lo)) / (math.log(hi) - math.log(lo))
        else:
            where = (value - lo) / (hi - lo) if hi != lo else 0.0
        return min(1.0, max(0.0, where))

    def value(self, unit: float) -> float:
        """The value at `unit` (0 … 1), rounded as one would write it."""
        unit = min(1.0, max(0.0, unit))
        lo, hi = self.lo, self.hi
        if self.kind == "hz" and lo > 0 and hi > 0:
            return float(round(math.exp(math.log(lo) + unit * (math.log(hi) - math.log(lo)))))
        value = lo + unit * (hi - lo)
        if self.kind == "int":
            return float(round(value))
        return round(value, 2 if abs(hi - lo) >= 1 else 3)


@dataclass(frozen=True)
class Layout:
    """The parameters of one player: its synth's and the effects."""

    synth: tuple[Param, ...]
    effects: tuple[Param, ...]

    @property
    def pages(self) -> int:
        longest = max(len(self.synth), len(self.effects))
        return max(1, math.ceil(longest / SLOTS))

    def page(self, number: int) -> tuple[tuple[Param, ...], tuple[Param, ...]]:
        """The synth parameters (faders 2-8) and effects (knobs 2-8) of page
        `number` (0-based, wrapping round)."""
        start = (number % self.pages) * SLOTS
        return self.synth[start : start + SLOTS], self.effects[start : start + SLOTS]

    def page_of(self, name: str) -> int | None:
        """The page (0-based) a parameter is on, None when it has no place."""
        for params in (self.synth, self.effects):
            index = next((i for i, p in enumerate(params) if p.name == name), None)
            if index is not None:
                return index // SLOTS
        return None


def text(value: float | None) -> str:
    """A value as the code would show it: 800, 0.5, 0.01."""
    if value is None:
        return "–"
    if float(value).is_integer():
        return str(int(value))
    return f"{value:g}"


def _reference(name: str, info: dict, default: float | None) -> Param:
    """A Param from the parameter reference (params.json), or a guess."""
    entry = info.get(name) or {}
    kind = {"Hz": "hz", "int": "int"}.get(entry.get("type", ""), "float")
    if name in HZ:
        kind = "hz"
    if entry.get("range"):
        lo, hi = (float(v) for v in entry["range"])
    elif name in SYNTH_RANGES:
        lo, hi = SYNTH_RANGES[name]
    else:
        lo, hi = 0.0, max(1.0, abs(default or 0) * 4)
    if default is None:
        try:
            default = float(str(entry.get("default", "")).split()[0])
        except (ValueError, IndexError):
            default = None
    return Param(name, default, lo, hi, kind, entry.get("doc", ""))


def layout(synth_args: list, effect_names, info: dict) -> Layout:
    """The layout for a synth whose file has `synth_args` ([name, default]
    in its order) among the effects Renardo knows (`effect_names`), with
    ranges from the parameter reference `info`."""
    args = {str(name): default for name, default in synth_args}
    usable = [n for n in args if n not in NOT_ON_CONTROLS]
    own = [n for n in usable if n not in SYNTH_FIRST and n not in SYNTH_LAST]
    order = [n for n in SYNTH_FIRST if n in args] + own + [n for n in SYNTH_LAST if n in args]
    synth = tuple(_reference(n, info, RENARDO_DEFAULTS.get(n, _number(args.get(n)))) for n in order)
    known = set(effect_names) | set(info)
    effects = tuple(_reference(n, info, None) for n in EFFECTS if n in known and n not in args)
    # the synth's own volume: a knob; the fader of slot 1 is the mixer's (amplify)
    effects = (_reference("amp", info, _number(args.get("amp", 1))), *effects)
    return Layout(synth, effects)


def _number(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def edit(
    call, name: str, value: float, indent: str | None = None
) -> tuple[int, int, int, str] | None:
    """The change of the player's line that sets `name` to `value`: (line,
    start, end, text), the columns end-exclusive; start == end inserts. None
    when the line gives `name` something that is no plain number (a pattern,
    an expression): the control leaves it alone. `indent`: a new parameter
    goes on a line of its own, so indented (None: on the same line)."""
    written = f"{name}={text(value)}"
    if name in call.values:
        number, (line, start, end) = call.values[name]
        if number is None:
            return None
        return line, start, end, text(value)
    line, col, mode = call.append
    if indent is not None and mode != "open":
        insert = f"\n{indent}{written}," if mode == "after_comma" else f",\n{indent}{written}"
    else:
        insert = {"open": written, "after_comma": f" {written},"}.get(mode, f", {written}")
    return line, col, col, insert


def at_cursor(call, line: int, column: int, line_text: str) -> str | None:
    """The keyword argument of `call` the cursor is in (`name=value`, from
    the name's first letter to the value's end), or None."""
    for name, (_number, (where, start, end)) in call.values.items():
        if where != line:
            continue
        before = line_text[:start].rstrip()
        if not before.endswith("="):
            continue
        first = len(before[:-1].rstrip()) - len(name)
        if first <= column <= end:
            return name
    return None


def current(call, param: Param) -> tuple[float | None, bool]:
    """(the value the control shows, whether it may move): the line's number,
    else the default; a pattern or an expression is shown as locked."""
    if call is not None and param.name in call.values:
        number = call.values[param.name][0]
        return (number, True) if number is not None else (None, False)
    return param.default, True


UNSET = "unset"  # a parameter the line does not name: shown dimmed, at its default


def kind(source: str) -> str:
    """What a value that is no plain number is, shown under its knob:
    `var`, `linvar`, `sinvar` … by name, anything else "pattern"."""
    found = re.match(r"\s*(\w+)\s*\(", source)
    return found.group(1) if found and found.group(1).endswith("var") else "pattern"


# --- the order of the code (settings, page player view) --------------------------

ORDERS = ("split", "code")  # synth params on faders, effects on knobs; or mixed as in the code
FILLS = ("rows", "columns")  # mixed: the knob row first, or knob and fader of a column
DEFAULT_EXCLUDE = ("dur", "sus")


@dataclass(frozen=True)
class Options:
    """How the player view arranges a player's parameters."""

    order: str = "split"
    fill: str = "rows"
    exclude: frozenset = frozenset(DEFAULT_EXCLUDE)


def exclude_names(text) -> frozenset:
    """`dur, sus` (commas or blanks) as a set of names."""
    return frozenset(re.findall(r"[A-Za-z_]\w*", str(text or "")))


@dataclass(frozen=True)
class Kept:
    """What stays while the player is there: the code's parameters in the
    order they came (only ever added to)."""

    code: tuple[str, ...] = ()


@dataclass(frozen=True)
class Arranged:
    """Pages of controls: per page (fader row, knob row), seven each at most;
    only what the code names. `rest`: the others it could name (the "+")."""

    rows: tuple[tuple[tuple[Param, ...], tuple[Param, ...]], ...]
    kept: Kept = Kept()
    rest: tuple[Param, ...] = ()

    @property
    def pages(self) -> int:
        return max(1, len(self.rows))

    def page(self, number: int) -> tuple[tuple[Param, ...], tuple[Param, ...]]:
        """(faders 2-8, knobs 2-8) of page `number`, 0-based, wrapping round."""
        if not self.rows:
            return (), ()
        return self.rows[number % self.pages]

    def page_of(self, name: str) -> int | None:
        for number, (faders, knobs) in enumerate(self.rows):
            if any(p.name == name for p in (*faders, *knobs)):
                return number
        return None


def _split_pages(faders: list[Param], knobs: list[Param]) -> list:
    count = max(math.ceil(len(faders) / SLOTS), math.ceil(len(knobs) / SLOTS))
    return [
        (tuple(faders[n * SLOTS : (n + 1) * SLOTS]), tuple(knobs[n * SLOTS : (n + 1) * SLOTS]))
        for n in range(count)
    ]


def _mixed_pages(params: list[Param], fill: str) -> list:
    pages = []
    for start in range(0, len(params), 2 * SLOTS):
        chunk = params[start : start + 2 * SLOTS]
        if fill == "columns":  # knob 2, fader 2, knob 3, fader 3 …
            knobs, faders = chunk[0::2], chunk[1::2]
        else:  # the knobs (the row above) first, then the faders
            knobs, faders = chunk[:SLOTS], chunk[SLOTS:]
        pages.append((tuple(faders), tuple(knobs)))
    return pages


def arrange(
    catalogue: Layout,
    in_code,
    options: Options = Options(),
    kept: Kept | None = None,
) -> Arranged:
    """The pages of a player whose synth has `catalogue` and whose code names
    the parameters `in_code`, in this order: controls only for those, packed
    without gaps. `kept`: what an earlier call placed (see Kept); what the
    code names since goes to the end. The others, not excluded, are `rest`."""
    kept = kept or Kept()
    known = {p.name: p for p in (*catalogue.synth, *catalogue.effects)}
    usable = [n for n in known if n not in options.exclude]
    code = [n for n in kept.code if n in known and n not in options.exclude and n in in_code]
    code += [
        n
        for n in dict.fromkeys(in_code)
        if n in known and n not in options.exclude and n not in code
    ]
    synth = {p.name for p in catalogue.synth}
    params = [known[n] for n in code]
    if options.order == "code":
        rows = _mixed_pages(params, options.fill)
    else:
        rows = _split_pages(
            [p for p in params if p.name in synth], [p for p in params if p.name not in synth]
        )
    rest = tuple(known[n] for n in usable if n not in code)
    return Arranged(tuple(rows) or (((), ()),), Kept(tuple(code)), rest)


def span_of(line: str, start: int, end: int) -> tuple[int | None, int | None]:
    """Where `name=value` stands in `line` with one of its commas, given the
    value's columns (`start`, `end` exclusive): what *remove* deletes. (None,
    None) when the value goes on past the line."""
    if end > len(line):
        return None, None
    begin = re.search(r"[A-Za-z_]\w*\s*=\s*$", line[:start])
    if begin is None:
        return None, None
    first = begin.start()
    after = re.match(r"\s*,[ \t]*", line[end:])
    if after is not None:  # `lpf=800, ` before the next: with its comma after
        return first, end + after.end()
    before = re.search(r",\s*$", line[:first])
    if before is not None:  # the last: with its comma before
        return before.start(), end
    return first, end
