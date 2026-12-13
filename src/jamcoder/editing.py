"""Editing rules without Tk: words to delete, the Home key, moving lines,
matching brackets, pairs typed together and the word under the cursor.
Columns and offsets count characters."""

from __future__ import annotations

import re

OPENERS = {"(": ")", "[": "]", "{": "}"}
CLOSERS = {v: k for k, v in OPENERS.items()}
QUOTES = ("'", '"')
WORD = re.compile(r"\w")


def _kind(char: str) -> int:
    """0 a blank, 1 a word character, 2 anything else."""
    if char.isspace():
        return 0
    return 1 if WORD.match(char) else 2


def word_left(line: str, col: int) -> int:
    """Where Ctrl+Backspace deletes back to: over blanks, then over a run of
    word characters or of other characters. At the line start: -1 (join
    with the line before)."""
    if col == 0:
        return -1
    i = col
    while i > 0 and line[i - 1] in " \t":
        i -= 1
    return _run_left(line, i) if i else 0


def _run_left(line: str, i: int) -> int:
    kind = _kind(line[i - 1])
    while i > 0 and _kind(line[i - 1]) == kind:
        i -= 1
    return i


def word_right(line: str, col: int) -> int:
    """Where Ctrl+Delete deletes to; at the line end: -1 (join with the next)."""
    if col >= len(line):
        return -1
    i = col
    while i < len(line) and line[i] in " \t":
        i += 1
    if i == len(line):
        return i
    kind = _kind(line[i])
    while i < len(line) and _kind(line[i]) == kind:
        i += 1
    return i


def smart_home(line: str, col: int) -> int:
    """Home: to the first character of the code; from there to the line start."""
    first = len(line) - len(line.lstrip())
    return 0 if col == first else first


def move_lines(lines: list[str], first: int, last: int, direction: int) -> list[str] | None:
    """Lines `first` to `last` (0-based, inclusive) one place up (-1) or down
    (1). None at the edge."""
    if direction < 0 and first == 0 or direction > 0 and last >= len(lines) - 1:
        return None
    moved = list(lines)
    if direction < 0:
        moved[first - 1 : last + 1] = [*lines[first : last + 1], lines[first - 1]]
    else:
        moved[first : last + 2] = [lines[last + 1], *lines[first : last + 1]]
    return moved


def brackets(text: str) -> dict[int, int]:
    """Every bracket that has its partner, both ways, outside strings and
    comments (Python rules: #, '…', "…", triple quotes)."""
    pairs: dict[int, int] = {}
    stack: list[tuple[str, int]] = []
    i, n = 0, len(text)
    while i < n:
        char = text[i]
        if char == "#":
            end = text.find("\n", i)
            i = n if end < 0 else end
            continue
        if char in QUOTES:
            quote = char * 3 if text.startswith(char * 3, i) else char
            j = i + len(quote)
            while j < n:
                if text[j] == "\\":
                    j += 2
                    continue
                if text.startswith(quote, j) or (len(quote) == 1 and text[j] == "\n"):
                    break
                j += 1
            i = j + len(quote)
            continue
        if char in OPENERS:
            stack.append((char, i))
        elif char in CLOSERS:
            while stack and stack[-1][0] != CLOSERS[char]:
                stack.pop()  # an opener left open inside: not this one's partner
            if stack:
                _opener, start = stack.pop()
                pairs[start], pairs[i] = i, start
        i += 1
    return pairs


def matching(pairs: dict[int, int], text: str, cursor: int) -> tuple[int, int] | None:
    """The bracket at the cursor (after it first, then before it) and its partner."""
    for at in (cursor, cursor - 1):
        if 0 <= at < len(text) and text[at] in OPENERS.keys() | CLOSERS.keys() and at in pairs:
            return (at, pairs[at])
    return None


def typed(char: str, before: str, after: str) -> str:
    """What a typed bracket or quote does with pairing on: "pair" (it and its
    partner, the cursor between), "over" (step over the same character
    after the cursor) or "plain"."""
    nxt = after[:1]
    if char in CLOSERS or char in QUOTES and nxt == char:
        if nxt != char:
            return "plain"
        if char in QUOTES:
            return "over" if before.count(char) % 2 == 1 else "plain"
        line = before + after
        return "over" if line.count(CLOSERS[char]) <= line.count(char) else "plain"
    if char in OPENERS:
        return "pair" if not nxt or nxt.isspace() or nxt in ")]},:" else "plain"
    if char in QUOTES:
        prev = before[-1:]
        if WORD.match(prev or " ") or before.count(char) % 2 == 1 or WORD.match(nxt or " "):
            return "plain"  # it's, or the end of a string
        return "pair" if not nxt or nxt.isspace() or nxt in ")]},:" else "plain"
    return "plain"


def empty_pair(before: str, after: str) -> bool:
    """The cursor between a pair typed together: Backspace takes both."""
    prev, nxt = before[-1:], after[:1]
    return bool(prev) and (OPENERS.get(prev) == nxt or prev in QUOTES and nxt == prev)


def closing(char: str) -> str:
    return OPENERS.get(char, char)


def word_at(line: str, col: int) -> tuple[int, int] | None:
    """The name the cursor is in or just after: (start, end), at least two
    characters and not a number."""
    for m in re.finditer(r"\w+", line):
        if m.start() <= col <= m.end():
            word = m.group()
            if len(word) < 2 or word[0].isdigit():
                return None
            return m.span()
    return None


def occurrences(text: str, word: str) -> list[tuple[int, int]]:
    """Every place the whole `word` stands."""
    return [m.span() for m in re.finditer(rf"(?<!\w){re.escape(word)}(?!\w)", text)]


def kind(char: str) -> int:
    """For undo steps: a blank (0), a word character (1) or a sign (2)."""
    return _kind(char)


def reindent(pasted: str, before: str) -> str:
    """Pasted lines take the indentation of the cursor's line: with only blanks
    before the cursor, the common indentation of the pasted lines gives way
    to those blanks. After code, or a single line, it stays as it is."""
    lines = pasted.split("\n")
    if len(lines) < 2 or before.strip():
        return pasted
    filled = [line for line in lines if line.strip()]
    if not filled:
        return pasted
    common = min(len(line) - len(line.lstrip()) for line in filled)
    first = lines[0][common:] if lines[0].strip() else lines[0].lstrip()
    rest = [before + line[common:] if line.strip() else "" for line in lines[1:]]
    return "\n".join([first, *rest])
