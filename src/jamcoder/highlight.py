"""Syntax highlighting as pure text logic (no Tk, unit-tested).

Python plus Renardo extras: player names, synth names, keyword arguments.
`Highlighter` works line by line and reports only the lines whose tokens may
have changed, so the Tk layer re-tags as little as possible.
"""

from __future__ import annotations

import builtins
import keyword
import re
from collections.abc import Iterable
from typing import NamedTuple

TAGS = (
    "comment",
    "string",
    "number",
    "keyword",
    "builtin",
    "renardo",
    "player",
    "synth",
    "param",
)

KEYWORDS = frozenset(keyword.kwlist)
BUILTINS = frozenset(name for name in dir(builtins) if not name.startswith("_"))
RENARDO_NAMES = frozenset(
    [
        "Clock",
        "Scale",
        "Root",
        "Group",
        "Master",
        "Server",
        "Samples",
        "SynthDefs",
        "var",
        "linvar",
        "expvar",
        "bounce",
        "once",
        "after",
        "midi_out",
        "sinvar",
        "Pvar",
        "PRand",
        "PWhite",
        "PDur",
        "PEuclid",
        "PStutter",
        "PShuf",
        "PRange",
        "PTri",
        "PSine",
        "PStep",
        "PSum",
        "PBern",
        # the other pattern functions of renardo_lib/Patterns and mapvar (TimeVar.py)
        "PAlt",
        "PBeat",
        "PChain",
        "PDelay",
        "PDelta",
        "PEuclid2",
        "PFibMod",
        "PIndex",
        "PJoin",
        "PPairs",
        "PQuicken",
        "PRhythm",
        "PSq",
        "PSquare",
        "PStretch",
        "PStrum",
        "PTree",
        "PWalk",
        "PwRand",
        "PxRand",
        "PZ12",
        "PZip",
        "PZip2",
        "mapvar",
        "nextBar",
        "futureBar",
        "when",
    ]
)

# the names above that are always called: completion brings their brackets
RENARDO_CALLS = frozenset(
    n
    for n in RENARDO_NAMES
    if n[0] == "P"
    or n
    in {
        "Group",
        "var",
        "linvar",
        "expvar",
        "sinvar",
        "bounce",
        "once",
        "after",
        "midi_out",
        "nextBar",
        "futureBar",
    }
)

_PLAYER_NAME = re.compile(r"[a-z][a-z0-9]\Z")  # Renardo predefines all of these
_PATTERN_NAME = re.compile(r"P(?:[A-Z]\w*|var|attern)?\Z")  # P, PRand, Pvar; not Path

_TOKEN = re.compile(
    r"""
      (?P<comment>\#.*)
    | (?P<string>(?i:[rbuf]{0,2})(?P<quote>'''|\"\"\"|'|"))
    | (?P<number>(?<![\w.])(?:0[xX][0-9a-fA-F_]+|0[bB][01_]+|0[oO][0-7_]+
        |(?:\d[\d_]*\.?[\d_]*|\.\d[\d_]*)(?:[eE][+-]?\d+)?[jJ]?))
    | (?P<name>[^\W\d]\w*)
    | (?P<shift>>>)
    | (?P<open>[(\[{])
    | (?P<close>[)\]}])
    """,
    re.VERBOSE,
)
_STRING_END = {
    "'": re.compile(r"(?:\\.|[^\\'])*'"),
    '"': re.compile(r'(?:\\.|[^\\"])*"'),
}

MAX_DEPTH = 50


class Token(NamedTuple):
    start: int  # column, 0-based
    end: int  # exclusive
    tag: str


class State(NamedTuple):
    """What a line inherits from the lines above it."""

    quote: str = ""  # open triple quote: ''' or \"\"\"
    depth: int = 0  # open brackets


START = State()


def _next_char(line: str, pos: int) -> str:
    """The two characters from the first non-space one at or after `pos`
    ("" at the end): enough to tell `(` from `>>`."""
    while pos < len(line) and line[pos] in " \t":
        pos += 1
    return line[pos : pos + 2]


def _name_tag(name: str, line: str, end: int, after_shift: bool, depth: int, synths) -> str | None:
    if name in KEYWORDS:
        return "keyword"
    following = _next_char(line, end)
    if following == ">>":
        return "player"
    if after_shift:
        return "synth"
    if following[:1] == "(" and name in synths:
        return "synth"
    if following[:1] == "." and _PLAYER_NAME.match(name):
        return "player"
    if depth > 0 and following[:1] == "=" and following != "==":
        return "param"
    if name in RENARDO_NAMES or (_PATTERN_NAME.match(name) and following[:1] in ("(", "[")):
        return "renardo"
    if name in BUILTINS:
        return "builtin"
    return None


def tokenize_line(
    line: str, state: State = START, synths: Iterable[str] = frozenset()
) -> tuple[list[Token], State]:
    """Tokens of one line and the state handed to the next line.

    Bracket depth is dropped at a blank line: blocks end there, and an
    unbalanced bracket being typed must not recolour the rest of the file.
    """
    if not line.strip() and not state.quote:
        return [], START
    tokens: list[Token] = []
    pos = 0
    quote, depth = state.quote, state.depth
    if quote:
        end = line.find(quote)
        if end < 0:
            return [Token(0, len(line), "string")] if line else [], state
        pos = end + len(quote)
        tokens.append(Token(0, pos, "string"))
        quote = ""
    after_shift = False
    while True:
        match = _TOKEN.search(line, pos)
        if match is None:
            break
        kind = match.lastgroup
        start, pos = match.start(), match.end()
        if kind == "comment":
            tokens.append(Token(start, pos, "comment"))
            break
        if kind == "string":
            q = match.group("quote")
            if len(q) == 3:
                end = line.find(q, pos)
                if end < 0:
                    tokens.append(Token(start, len(line), "string"))
                    quote = q
                    break
                pos = end + 3
            else:
                closing = _STRING_END[q].match(line, pos)
                pos = closing.end() if closing else len(line)
            tokens.append(Token(start, pos, "string"))
        elif kind == "number":
            tokens.append(Token(start, pos, "number"))
        elif kind == "name":
            tag = _name_tag(match.group(), line, pos, after_shift, depth, synths)
            if tag:
                tokens.append(Token(start, pos, tag))
        elif kind == "open":
            depth = min(depth + 1, MAX_DEPTH)
        elif kind == "close":
            depth = max(depth - 1, 0)
        after_shift = kind == "shift"
    return tokens, State(quote, depth)


class Highlighter:
    """Keeps per-line results and reports which lines need new tags."""

    def __init__(self, synths: Iterable[str] = (), tokenize=None) -> None:
        """`tokenize`: another language's tokenize_line (same signature)."""
        self.synths = frozenset(synths)
        self.tokenize = tokenize or tokenize_line
        self._lines: list[str | None] = []  # None: to be coloured again
        self._starts: list[State] = []
        self._ends: list[State] = []

    def set_synths(self, synths: Iterable[str]) -> bool:
        """Returns True if the set changed (then everything is re-reported)."""
        synths = frozenset(synths)
        if synths == self.synths:
            return False
        self.synths = synths
        self._lines, self._starts, self._ends = [], [], []
        return True

    def touch(self, first: int, last: int | None = None) -> None:
        """Lines `first`..`last` (1-based) are reported by the next update even
        if their text is the same: Tk took their tags (a text replaced by
        the same text, such as a preset put in again)."""
        for i in range(first - 1, min(last or first, len(self._lines))):
            if i >= 0:
                self._lines[i] = None

    def update(self, lines: list[str]) -> list[tuple[int, list[Token]]]:
        """Take the new text; return [(line_number, tokens)] for changed lines.

        Line numbers are 1-based. Lines that only moved (text inserted or
        removed above them) are not reported: Tk moves their tags with them.
        """
        old = self._lines
        prefix = 0
        limit = min(len(old), len(lines))
        while prefix < limit and old[prefix] == lines[prefix]:
            prefix += 1
        suffix = 0
        while suffix < limit - prefix and old[-1 - suffix] == lines[-1 - suffix]:
            suffix += 1
        tail_from = len(lines) - suffix  # first line of the unchanged tail
        shift = len(old) - len(lines)

        starts, ends = self._starts[:prefix], self._ends[:prefix]
        state = ends[-1] if ends else START
        changed = []
        for i in range(prefix, len(lines)):
            if i >= tail_from and self._starts[i + shift] == state:
                starts += self._starts[i + shift :]
                ends += self._ends[i + shift :]
                break
            tokens, end = self.tokenize(lines[i], state, self.synths)
            changed.append((i + 1, tokens))
            starts.append(state)
            ends.append(end)
            state = end
        self._lines, self._starts, self._ends = list(lines), starts, ends
        return changed
