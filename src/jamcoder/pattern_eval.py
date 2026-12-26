"""What a note pattern plays, worked out without Renardo (no Tk).

`p1 >> pluck(P[0, 2, 4] + [0, 1])` plays 0 3 4 1 2 5: the editor shows the
result beside the notes typed (popups.NoteHeights). Here, for the common
cases, by Renardo's rules (checked against renardo_lib, Patterns/Main.py):

- P[…] is a Pattern; a list in it alternates (P[0, [2, 3]] plays 0 2 0 3),
  a tuple is a chord (PGroup).
- An operation of a Pattern with a list or Pattern goes element by element
  until both come round together (the lowest common multiple of their
  lengths); with a number or a chord it acts on every element.
- `|` joins, `&` pairs into chords; reverse/mirror, rotate, stutter,
  palindrome.

Anything else (PRand, var, a function of one's own) is not worked out here:
`offline` returns None and the runtime is asked instead, if the expression
is `safe` to evaluate there.
"""

from __future__ import annotations

import ast
import math
import operator
import re
from dataclasses import dataclass
from fractions import Fraction

MAX_NOTES = 16  # a cycle longer than this is cut
RANDOM = re.compile(r"Rand|White|Walk|shuffle|Chain|Tree|PZ12|PSq|PRhythm")
_PATTERN_NAME = re.compile(r"P[A-Z]\w*\Z")


class Unsupported(ValueError):
    pass


class Pat(list):
    """A Renardo Pattern: its elements are numbers, Groups and Pats."""


class Group(tuple):
    """A chord (Renardo's PGroup)."""


@dataclass(frozen=True)
class Result:
    """The notes one round of a pattern plays, chords as several; None for
    a step without a note. `random`: it plays differently each time."""

    notes: list[tuple[Fraction, ...] | None]
    random: bool = False


# --- evaluation -------------------------------------------------------------------

_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}


def _number(value) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise Unsupported(repr(value))
    return Fraction(str(value)) if isinstance(value, float) else Fraction(value)


def _as_pattern(value) -> Pat:
    """A plain list or tuple as Renardo makes a Pattern of it."""
    if isinstance(value, Pat):
        return value
    if isinstance(value, (list, Group)) or type(value) is tuple:
        return Pat(_inside(v) for v in value)
    return Pat([value])


def _inside(value):
    """An element of a Pattern: lists alternate, tuples are chords."""
    if isinstance(value, Pat | Group):
        return value
    if isinstance(value, list):
        return Pat(_inside(v) for v in value)
    if type(value) is tuple:
        return Group(_inside(v) for v in value)
    return value


def _apply(a, b, fn):
    """`fn` of two elements, by Renardo's rules."""
    if isinstance(a, Pat) or isinstance(b, Pat):
        if isinstance(a, Pat) and isinstance(b, Pat):
            size = math.lcm(len(a), len(b)) if a and b else 0
            return Pat(_apply(a[i % len(a)], b[i % len(b)], fn) for i in range(size))
        if isinstance(a, Pat):
            return Pat(_apply(x, b, fn) for x in a)
        return Pat(_apply(a, y, fn) for y in b)
    if a is None or b is None:  # a silent step stays so, also with a chord
        if fn in (operator.add, operator.sub, operator.mul):
            return None
        raise Unsupported("None with /, //, % or **")  # an error in Renardo
    if isinstance(a, Group) and isinstance(b, Group):
        size = math.lcm(len(a), len(b)) if a and b else 0
        return Group(_apply(a[i % len(a)], b[i % len(b)], fn) for i in range(size))
    if isinstance(a, Group):
        return Group(_apply(x, b, fn) for x in a)
    if isinstance(b, Group):
        return Group(_apply(a, y, fn) for y in b)
    try:
        return fn(a, b)
    except ZeroDivisionError as exc:
        raise Unsupported("division by zero") from exc


def _binary(op: ast.operator, a, b):
    if isinstance(op, ast.BitOr):  # P[0, 2] | [4]: joined
        return Pat([*_as_pattern(a), *_as_pattern(b)])
    if isinstance(op, ast.BitAnd):  # chords of pairs
        a, b = _as_pattern(a), _as_pattern(b)
        size = math.lcm(len(a), len(b)) if a and b else 0
        return Pat(_pair(a[i % len(a)], b[i % len(b)]) for i in range(size))
    fn = _OPS.get(type(op))
    if fn is None:
        raise Unsupported(type(op).__name__)
    if isinstance(a, Pat) or isinstance(b, Pat):
        return _apply(_inside(a), _inside(b), fn)  # a list alternates, a tuple a chord
    if isinstance(a, list) and isinstance(b, list) and fn is operator.add:
        return [*a, *b]  # plain Python lists: joined
    if isinstance(a, list | tuple) or isinstance(b, list | tuple):
        raise Unsupported("Python list arithmetic")
    return _apply(a, b, fn)


def _pair(a, b) -> Group:
    return Group([*(a if isinstance(a, Group) else (a,)), *(b if isinstance(b, Group) else (b,))])


def _reversed(pattern: Pat) -> Pat:
    return Pat(_reversed(v) if isinstance(v, Pat) else v for v in reversed(pattern))


def _method(pattern: Pat, name: str, args: list) -> Pat:
    if name in ("reverse", "mirror") and not args:
        return _reversed(pattern) if name == "mirror" else Pat(reversed(pattern))
    if name == "palindrome" and not args:
        return Pat([*pattern, *reversed(pattern)])
    if name == "rotate" and len(args) <= 1:
        n = int(args[0]) if args else 1
        n %= len(pattern) or 1
        return Pat([*pattern[n:], *pattern[:n]])
    if name == "stutter" and len(args) <= 1:
        n = int(args[0]) if args else 2
        return Pat(v for v in pattern for _ in range(max(0, n)))
    raise Unsupported(name)


def _eval(node: ast.AST):  # noqa: C901
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant):
        return None if node.value is None else _number(node.value)  # None: a silent step
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
        value = _eval(node.operand)
        if not isinstance(value, Fraction):
            raise Unsupported("a sign before a pattern")
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.List):
        return [_eval(e) for e in node.elts]
    if isinstance(node, ast.Tuple):
        return tuple(_eval(e) for e in node.elts)
    if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
        if node.value.id != "P" or isinstance(node.slice, ast.Slice):
            raise Unsupported("subscript")
        inner = node.slice
        items = inner.elts if isinstance(inner, ast.Tuple) else [inner]
        return Pat(_inside(_eval(e)) for e in items)
    if isinstance(node, ast.BinOp):
        return _binary(node.op, _eval(node.left), _eval(node.right))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and not node.keywords:
        target = _eval(node.func.value)
        if not isinstance(target, Pat):
            raise Unsupported("a method of a plain list")
        return _method(target, node.func.attr, [_eval(a) for a in node.args])
    raise Unsupported(type(node).__name__)


def _step(value, i: int):
    """What element `i` plays: a list in a pattern alternates (Renardo's getitem)."""
    if isinstance(value, Pat):
        if not value:
            return None
        return _step(value[i % len(value)], i // len(value))
    return value


def _notes(value) -> tuple[Fraction, ...] | None:
    if isinstance(value, Group):
        out = [n for v in value if (n := _notes(v))]
        return tuple(x for chord in out for x in chord) or None
    if isinstance(value, Fraction):
        return (value,)
    return None


def _played_length(value) -> int:
    """Steps until every alternation has come round (Renardo's len)."""
    if not isinstance(value, Pat) or not value:
        return 1
    inner = math.lcm(*(_played_length(v) for v in value))
    return len(value) * inner


def offline(code: str) -> Result | None:
    """The notes `code` plays in one round, or None if it is not one of the
    cases worked out here."""
    try:
        value = _as_pattern(_eval(ast.parse(code.strip(), mode="eval")))
    except (SyntaxError, Unsupported, ValueError, TypeError, OverflowError, RecursionError):
        return None
    count = min(MAX_NOTES, _played_length(value))
    return Result([_notes(_step(value, i)) for i in range(count)])


# --- in the runtime ------------------------------------------------------------------


def safe(code: str) -> bool:
    """May the runtime evaluate it while it is being typed? Numbers, lists,
    P[…], Renardo's pattern functions (PRand …) and their methods only:
    nothing that could have an effect or take long."""
    try:
        tree = ast.parse(code.strip(), mode="eval")
    except SyntaxError:
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and not (node.id == "P" or _PATTERN_NAME.match(node.id)):
            return False
        if isinstance(node, ast.Attribute) and node.attr.startswith("_"):
            return False
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return False
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow | ast.LShift):
            return False  # 9 ** 9 ** 9
        if isinstance(node, ast.Lambda | ast.comprehension | ast.NamedExpr | ast.Starred):
            return False
    return True


def from_runtime(reply: dict | None, code: str) -> Result | None:
    """The runtime's answer to `inspect` (its first values) as one round."""
    if not reply or reply.get("error") or not isinstance(reply.get("values"), list):
        return None
    values = [_runtime_notes(v) for v in reply["values"]]
    random = bool(RANDOM.search(code))
    if not random:
        values = values[: period(values)]
    return Result(values[:MAX_NOTES], random)


def _runtime_notes(value) -> tuple[Fraction, ...] | None:
    if isinstance(value, list):
        out = [n for v in value if (n := _runtime_notes(v))]
        return tuple(x for chord in out for x in chord) or None
    try:
        return (_number(value),)
    except Unsupported:
        return None


def period(values: list) -> int:
    """The shortest round the values repeat in (all of them if none)."""
    for size in range(1, len(values)):
        if all(values[i] == values[i % size] for i in range(len(values))):
            return size
    return len(values)
