"""The mix as a line of the set, written and read by the IDE; no Tk.

    jcmix.levels(b1=-3.5, drums=(-6, 0.3), d3=None, mute=["d2"])

A player or group and its fader in dB, or (dB, pan); None is the fader all
the way down. What stands at 0 dB in the middle is left out. The IDE reads
the line from the text, whether it ran or not, as the controls' pages.
"""

from __future__ import annotations

import ast
import math
import re
from dataclasses import dataclass, field

from jamcoder_agent.protocol import FADER_UNITY, fader_gain, fader_unit

from .fixed import _statement

COMMENT = "# the mixer, saved by JamCoder: fader in dB or (dB, pan); None: fader down"
AS_WRITTEN = (FADER_UNITY, 0.0)  # (the fader's place 0 … 1, pan)
SILENT_DB = -60.0  # below it the fader counts as down
_START = re.compile(r"^jcmix\s*\.\s*levels\s*\(")


@dataclass
class Mix:
    levels: dict[str, tuple[float, float]] = field(default_factory=dict)
    mute: set[str] = field(default_factory=set)
    line: int = 0  # where it stands (1-based), 0 when not in the text
    end_line: int = 0


def _number(node: ast.expr) -> float:
    value = ast.literal_eval(node)
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise ValueError("not a number")
    return float(value)


def _place(node: ast.expr) -> float:
    if isinstance(node, ast.Constant) and node.value is None:
        return 0.0
    return fader_unit(10 ** (min(_number(node), 60.0) / 20))


def _level(node: ast.expr) -> tuple[float, float]:
    if not isinstance(node, ast.Tuple):
        return _place(node), 0.0
    level, pan = node.elts
    return _place(level), max(-1.0, min(1.0, _number(pan)))


def parse(text: str) -> Mix | None:
    """The text's mix, an empty one without a line (the last line counts);
    None while the line cannot be read (half typed): leave it alone then."""
    if "jcmix" not in text:
        return Mix()
    lines = text.split("\n")
    starts = [i for i, line in enumerate(lines) if _START.match(line)]
    if not starts:
        return Mix()
    source, last = _statement(lines, starts[-1])
    try:
        call = ast.parse(source).body[0].value  # type: ignore[attr-defined]
        if not isinstance(call, ast.Call) or call.args:
            return None
        mix = Mix(line=starts[-1] + 1, end_line=last + 1)
        for word in call.keywords:
            if word.arg is None:
                return None
            if word.arg == "mute":
                mix.mute = {str(name) for name in ast.literal_eval(word.value)}
            else:
                mix.levels[word.arg] = _level(word.value)
    except (SyntaxError, ValueError, TypeError, IndexError, AttributeError):
        return None
    return mix


def _value(place: float, pan: float) -> str:
    gain = fader_gain(place)
    db = 20 * math.log10(gain) if gain > 0 else -math.inf
    level = "None" if db < SILENT_DB else f"{round(db, 1) + 0.0:g}"
    pan = round(pan, 2) + 0.0
    return f"({level}, {pan:g})" if pan else level


def render(levels: dict[str, tuple[float, float]], mute: set[str]) -> str:
    """The line; "" when everything is as written."""
    parts = []
    for name, (place, pan) in levels.items():
        value = _value(place, pan)
        if value != "0" and name.isidentifier() and name != "mute":
            parts.append(f"{name}={value}")
    if mute:
        parts.append("mute=[" + ", ".join(f'"{name}"' for name in sorted(mute)) + "]")
    return f"jcmix.levels({', '.join(parts)})" if parts else ""


def canonical(mix: Mix) -> str:
    """The line as `render` writes it, to compare by."""
    return render(dict(sorted(mix.levels.items())), mix.mute)


def _first(lines: list[str], mix: Mix) -> int:
    """The index where the mix starts: its line, or the comment above it."""
    start = mix.line - 1
    return start - 1 if start and lines[start - 1].strip() == COMMENT else start


def named(text: str, mix: Mix) -> set[str]:
    """The names the text has outside the mix line: levels of others go."""
    lines = text.split("\n")
    if mix.line:
        del lines[_first(lines, mix) : mix.end_line]
    return set(re.findall(r"[A-Za-z_]\w*", "\n".join(lines)))


def change(text: str, mix: Mix, new: str) -> tuple[int, int, str] | None:
    """(start, end, replacement) that puts `new` in the line's place, at the
    end of a text without one, with a comment that says what it is, or takes
    both out (""). A line that is there keeps what stands above it."""
    if not mix.line:
        if not new:
            return None
        body = len(text.rstrip("\n"))
        return body, len(text), ("\n\n" if body else "") + f"{COMMENT}\n{new}\n"
    lines = text.split("\n")
    first = mix.line - 1 if new else _first(lines, mix)
    start = sum(len(line) + 1 for line in lines[:first])
    end = start + len("\n".join(lines[first : mix.end_line]))
    if new:
        return None if text[start:end] == new else (start, end, new)
    if not text[end:].strip("\n"):  # the last block: with the blank lines round it
        body = len(text[:start].rstrip("\n"))
        return body, len(text), "\n" if body else ""
    return start, min(len(text), end + 1), ""
