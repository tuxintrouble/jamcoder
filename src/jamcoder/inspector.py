"""Pattern inspector: which expression to look at and how to draw its
values (no Tk, unit-tested). The values themselves come from the backend.
"""

from __future__ import annotations

import ast

_OPEN, _CLOSE = "([{", ")]}"


def _brackets(line: str) -> tuple[list[tuple[int, int]], int]:
    """Matched bracket pairs [(open, close)] outside strings, and where the
    code ends (a comment starts)."""
    pairs, stack = [], []
    quote = ""
    i = 0
    while i < len(line):
        char = line[i]
        if quote:
            if char == "\\":
                i += 1
            elif char == quote:
                quote = ""
        elif char in "\"'":
            quote = char
        elif char == "#":
            break
        elif char in _OPEN:
            stack.append(i)
        elif char in _CLOSE and stack:
            pairs.append((stack.pop(), i))
        i += 1
    pairs += [(start, i) for start in stack]  # still open: runs to the end
    return pairs, i


def _split(line: str, start: int, end: int) -> list[tuple[int, int]]:
    """Top-level comma-separated parts of line[start:end]."""
    parts, depth, quote, begin = [], 0, "", start
    i = start
    while i < end:
        char = line[i]
        if quote:
            if char == "\\":
                i += 1
            elif char == quote:
                quote = ""
        elif char in "\"'":
            quote = char
        elif char in _OPEN:
            depth += 1
        elif char in _CLOSE:
            depth -= 1
        elif char == "," and depth == 0:
            parts.append((begin, i))
            begin = i + 1
        i += 1
    parts.append((begin, end))
    return parts


def expression_at(line: str, col: int) -> str:
    """The pattern the cursor is in: one argument of the player's call
    (without its `name=`), else the right-hand side of the line."""
    pairs, code_end = _brackets(line)
    around = sorted(pair for pair in pairs if pair[0] < col <= pair[1])
    calls = [pair for pair in around if line[pair[0]] == "("]
    if calls:
        start, end = calls[0]  # the outermost call: the synth
        for part_start, part_end in _split(line, start + 1, end):
            if part_start <= col <= part_end:
                text = line[part_start:part_end]
                name, equals, value = text.partition("=")
                if equals and name.strip().isidentifier() and not value.startswith("="):
                    text = value
                return text.strip()
    if around:
        start, end = around[0]
        return line[start : end + 1].strip()
    code = line[:code_end]
    for separator in (">>", "="):
        if separator in code:
            return code.split(separator, 1)[1].strip()
    return code.strip()


def literal(code: str, count: int = 16) -> dict:
    """What an offline backend can say about an expression: literals only."""
    value = ast.literal_eval(code.strip())
    kind = type(value).__name__
    if isinstance(value, str):
        value = list(value)
    if isinstance(value, (list, tuple)):
        items = [list(v) if isinstance(v, tuple) else v for v in value]
        if not items:
            return {"kind": kind, "values": [], "length": 0}
        return {
            "kind": kind,
            "values": [items[i % len(items)] for i in range(count)],
            "length": len(items),
        }
    return {"kind": kind, "values": [value], "length": None}


def _text(value) -> str:
    if isinstance(value, list):
        return "(" + ", ".join(_text(v) for v in value) + ")"
    if isinstance(value, float):
        return f"{value:.3f}".rstrip("0").rstrip(".")
    return "·" if value is None else str(value)


def summary(code: str, result: dict) -> str:
    """Two lines: what it is, and its first values."""
    head = f"{code}   {result.get('kind', '')}"
    if result.get("length") is not None:
        head += f", length {result['length']}"
    if result.get("dur") is not None:
        head += f", dur {_text(result['dur']).strip('()')}"
    return head + "\n" + "  ".join(_text(v) for v in result.get("values") or [])


def _numbers(value) -> list[float]:
    if isinstance(value, bool):
        return []
    if isinstance(value, (int, float)):
        return [float(value)]
    if isinstance(value, list):
        return [n for part in value for n in _numbers(part)]
    return []


def roll(values: list, width: int, height: int) -> list[tuple[float, float, float, float]]:
    """A piano roll: one column per step, one bar per number (chords stack).

    Rectangles (x0, y0, x1, y1); the highest value is at the top. Steps
    without numbers (rests, sample characters) stay empty.
    """
    steps = [_numbers(v) for v in values]
    found = [n for step in steps for n in step]
    if not found:
        return []
    low, high = min(found), max(found)
    rows = max(high - low, 1.0)
    bar = max(3.0, min(height / 6, height / (rows + 1)))
    step_width = width / len(steps)
    out = []
    for i, step in enumerate(steps):
        for number in step:
            y = (height - bar) * (1 - (number - low) / rows)
            out.append((i * step_width + 1, y, (i + 1) * step_width - 1, y + bar))
    return out
