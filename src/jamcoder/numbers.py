"""Find and step number literals in a line of code (no Tk, unit-tested)."""

from __future__ import annotations

import re
from decimal import Decimal

_NUMBER = re.compile(r"(?<![\w.])-?(?:\d+\.\d*|\.\d+|\d+)(?![\w.])")


def number_at(line: str, col: int) -> tuple[int, int] | None:
    """(start, end) of the number the cursor is in or directly behind."""
    for match in _NUMBER.finditer(line):
        start, end = match.span()
        if line[start] == "-" and start > 0 and re.search(r"[\w)\]]\s*\Z", line[:start]):
            start += 1  # a minus operator, not a sign: 4-1
        if start <= col <= end:
            return start, end
    return None


def empty_value_at(line: str, col: int) -> int | None:
    """The column where a value is missing: the cursor stands behind a `=`
    (not a comparison) and nothing but a comma or closing bracket follows."""
    before, after = line[:col].rstrip(), line[col:].strip()
    if not re.search(r"(?<![=!<>+\-*/%&|^])=\Z", before):
        return None
    return col if not after or after[0] in ",)#" else None


def step(text: str, direction: int, fine: bool = False) -> str:
    """The number one step up or down, written like the original.

    Integers move by about a tenth of their size (2000 → ±100, 300 → ±10,
    12 → ±1). Floats move by the place before their last digit, at least by
    tenths (0.5 → ±0.1, 0.25 → ±0.1, 0.125 → ±0.01). `fine` is one place
    finer than the last digit for floats, a tenth of the step for integers.
    """
    value = Decimal(text)
    if "." not in text:
        digits = len(text.lstrip("-"))
        size = Decimal(10) ** max(0, digits - 2)
        if fine:
            size = max(Decimal(1), size / 10)
        return str(int(value + direction * size))
    decimals = len(text.split(".")[1])
    size = Decimal(1).scaleb(-(decimals + 1 if fine else max(1, decimals - 1)))
    result = value + direction * size
    places = max(decimals, -size.as_tuple().exponent)
    return f"{result:.{places}f}"


def drag_range(text: str, known: tuple[float, float, bool] | None) -> tuple[float, float, bool]:
    """(lowest, highest, whole numbers only) for a slider on the number
    `text`. Without a known range: from 0 to twice the value, at least 1;
    a negative number gets the same room below zero. The number itself is
    always inside."""
    value = float(text)
    if known is not None:
        lo, hi, whole = known
    else:
        top = max(1.0, abs(value) * 2)
        lo, hi, whole = (-top if value < 0 else 0.0), top, "." not in text and abs(value) >= 20
    return min(lo, value), max(hi, value), whole


def drag_text(value: float, text: str, lo: float, hi: float, whole: bool) -> str:
    """`value` written for a slider between lo and hi that started at `text`:
    fine enough to hear every step, not finer."""
    if whole:
        return str(int(round(value)))
    decimals = len(text.split(".")[1]) if "." in text else 0
    span = hi - lo
    wanted = 0 if span >= 200 else 1 if span >= 20 else 2
    return f"{value:.{min(4, max(decimals, wanted))}f}"


def format_like(value: float, *samples: str) -> str:
    """Write `value` with as many decimals as the most precise sample (0–4)."""
    decimals = max((len(s.split(".")[1]) if "." in s else 0) for s in samples)
    if decimals == 0 and all(float(s) == int(float(s)) for s in samples):
        span = max(abs(float(s)) for s in samples)
        if span >= 20:
            return str(int(round(value)))
        decimals = 2
    return f"{value:.{min(4, decimals)}f}"


NOTE_LENGTHS = frozenset({"dur", "sus"})  # how long notes are: no slider for them


def parameter_at(line: str, col: int) -> tuple[str, int, int] | None:
    """(name, start, end) of the number of a parameter the cursor is at:
    `lpf=800` with the cursor in or right behind 800, or on lpf. Only a plain
    number right after `name=` counts; a pattern (`[0, 2]`, `(0, 4)`, `var(…)`)
    does not, and neither do the note lengths `dur` and `sus`."""
    candidates = []
    span = number_at(line, col)
    if span is not None:
        candidates.append(span)
    word = re.search(r"\w*\Z", line[:col]).group() + re.match(r"\w*", line[col:]).group()
    if word:  # on a parameter's name: its value
        start = col - len(re.search(r"\w*\Z", line[:col]).group()) + len(word)
        value = re.match(r"\s*=\s*", line[start:])
        if value is not None and not line[start + value.end() :].startswith("="):
            after = number_at(line, start + value.end())
            if after is not None and after[0] == start + value.end():
                candidates.append(after)
    for start, end in candidates:
        rest = line[end:].lstrip()
        head = re.search(r"(?:^|[(,\s.])(\w+)\s*=\s*\Z", line[:start])
        if head is not None:
            if head.group(1) in NOTE_LENGTHS:
                continue
            if rest and rest[0] not in ",)#;":  # part of an expression: 800 * 2
                continue
            return head.group(1), start, end
        openers = _openers(line[:start])
        if not openers:
            continue
        if rest[:1] not in (",", ")", "]") or not re.search(r"[\[(,]\s*\Z", line[:start]):
            continue  # not an element of a list: an expression
        name = _list_owner(line, openers)
        if name is not None:
            return name, start, end
    return None


def _openers(before: str) -> list[int]:
    """Where the brackets still open before a place are, innermost first."""
    stack: list[int] = []
    quote = ""
    for i, char in enumerate(before):
        if quote:
            quote = "" if char == quote else quote
        elif char in "\"'":
            quote = char
        elif char in "[(":
            stack.append(i)
        elif char in "])" and stack:
            stack.pop()
    return stack[::-1] if not quote else []


def _list_owner(line: str, openers: list[int]) -> str | None:
    """The parameter a list (or tuple) belongs to, through patterns around
    it: `lpf=[400, 800]`, `amp=var([0.5, 1], 4)`, `pan=P[-1, 1]`. A number
    right inside a call is an argument (the 4 of var), not a list's value."""
    first = openers[0]
    if line[first] == "(" and re.search(r"\w\s*\Z", line[:first]):
        return None  # var([…], 4): the 4
    for at in openers:
        before = line[:at]  # name= right before the bracket, or name=var( / name=P[
        head = re.search(r"(?:^|[(,\s.])(\w+)\s*=\s*(?:[A-Za-z_]\w*\s*)?\Z", before)
        if head is not None:
            return None if head.group(1) in NOTE_LENGTHS else head.group(1)
        if re.search(r"(?:\w\s*|[\[(,]\s*)\Z", before):
            continue  # a pattern or a list around it: look further out
        return None
    return None


def is_whole(text: str) -> bool:
    """An int literal (800) rather than a float (0.8, 1e3, 800.)."""
    return not re.search(r"[.eE]", text)


def slider_step(lo: float, hi: float, whole: bool, fine: bool = False) -> float:
    """One press of an arrow key: a hundredth of the range (Shift: a
    thousandth); ints move by whole numbers, at least 1."""
    step = (hi - lo) / (1000 if fine else 100)
    return max(1.0, float(round(step))) if whole else step
