"""Ctrl+J: a call's arguments one a line, or back on one line (no Tk).

    p1 >> pluck([0, 2], dur=1/2, amp=0.8).every(4, "stutter")

becomes

    p1 >> pluck(
        [0, 2],
        dur=1/2,
        amp=0.8,
    ).every(4, "stutter")

and back. The call is the one of the statement at the cursor: after `>>`
the synth's, else the first. Strings and nested brackets are respected
(Python's tokenizer reads them); a statement with a comment between the
arguments is not joined, the comment would swallow the rest.
"""

from __future__ import annotations

import io
import tokenize

INDENT = "    "
OPEN, CLOSE = "([{", ")]}"


def _tokens(text: str) -> list[tokenize.TokenInfo]:
    try:
        return list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return []


def _offsets(text: str) -> list[int]:
    """The offset of each line's start (line 1 at index 1)."""
    starts, at = [0, 0], 0
    for line in text.splitlines(keepends=True):
        at += len(line)
        starts.append(at)
    return starts


def statement(lines: list[str], line: int) -> tuple[int, int] | None:
    """The first and last line (1-based) of the statement at `line`: the
    lines its open brackets hold together."""
    depth_at: list[int] = []  # bracket depth at each line's start
    depth = 0
    for text in lines:
        depth_at.append(depth)
        depth = max(0, depth + _balance(text))
    if not 1 <= line <= len(lines):
        return None
    first = line
    while first > 1 and depth_at[first - 1] > 0:
        first -= 1
    last = first
    depth = 0
    for number in range(first, len(lines) + 1):
        depth += _balance(lines[number - 1])
        last = number
        if depth <= 0:
            break
    return (first, last) if last >= line else None


def _balance(text: str) -> int:
    """Open minus closed brackets in a line, outside strings and comments."""
    count, quote, at = 0, "", 0
    while at < len(text):
        char = text[at]
        if quote:
            if char == "\\":
                at += 1
            elif text.startswith(quote, at):
                at += len(quote) - 1
                quote = ""
        elif char == "#":
            break
        elif char in "\"'":
            quote = text[at : at + 3] if text[at : at + 3] in ('"""', "'''") else char
            at += len(quote) - 1
        elif char in OPEN:
            count += 1
        elif char in CLOSE:
            count -= 1
        at += 1
    return count


def _opening(tokens: list[tokenize.TokenInfo]) -> int | None:
    """The index of the call's `(`: after `>>` (if there is one) at the top
    level, a name or a call's result before it."""
    seen_arrow = not any(t.type == tokenize.OP and t.string == ">>" for t in tokens)
    depth = 0
    for index, token in enumerate(tokens):
        if token.type != tokenize.OP:
            continue
        if token.string == ">>" and depth == 0:
            seen_arrow = True
        elif token.string in OPEN:
            before = tokens[index - 1] if index else None
            called = before is not None and (
                before.type == tokenize.NAME or before.string in (")", "]")
            )
            if token.string == "(" and depth == 0 and seen_arrow and called:
                return index
            depth += 1
        elif token.string in CLOSE:
            depth -= 1
    return None


SKIP = (tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT)


def _call(text: str) -> tuple[int, int, list[tuple[int, int]], bool] | None:
    """The call to change in a statement: offsets of its `(` and `)`, the
    spans of its arguments, and whether a comment lies between them."""
    tokens = _tokens(text if text.endswith("\n") else text + "\n")
    opened = _opening(tokens)
    if opened is None:
        return None
    starts = _offsets(text)

    def offset(position: tuple[int, int]) -> int:
        return starts[position[0]] + position[1]

    depth, spans, start, end, comment = 0, [], None, 0, False
    for token in tokens[opened + 1 :]:
        if token.type == tokenize.COMMENT:
            comment = True
            continue
        if token.type in SKIP:
            continue
        is_op = token.type == tokenize.OP
        if is_op and depth == 0 and token.string in CLOSE + ",":
            if start is not None:
                spans.append((start, end))
            if token.string != ",":
                return offset(tokens[opened].start), offset(token.start), spans, comment
            start = None
            continue
        if is_op and token.string in OPEN:
            depth += 1
        elif is_op and token.string in CLOSE:
            depth -= 1
        if start is None:
            start = offset(token.start)
        end = offset(token.end)
    return None


def toggle(text: str) -> str | None:
    """The statement with its call's arguments one a line, or (spread over
    lines already) on one line; None if there is nothing to do."""
    found = _call(text)
    if found is None:
        return None
    opened, closed, spans, comment = found
    if not spans:
        return None
    args = [text[a:b] for a, b in spans]
    head, tail = text[:opened], text[closed + 1 :]
    if "\n" in text[opened:closed]:  # spread: join
        if comment:
            return None
        joined = [" ".join(part.strip() for part in arg.split("\n")) for arg in args]
        return f"{head}({', '.join(joined)}){tail}"
    indent = text[: len(text) - len(text.lstrip())]
    inner = indent + INDENT
    body = "".join(f"{inner}{arg},\n" for arg in args)
    return f"{head}(\n{body}{indent}){tail}"


def fold_long(lines: list[str], line: int, width: int) -> tuple[int, str] | None:
    """Autofold: (line, its statement folded) when `line` is a statement of
    one line longer than `width` characters whose call can spread its
    arguments; None otherwise (already spread, no call, `width` 0: off)."""
    if width <= 0 or not 1 <= line <= len(lines) or len(lines[line - 1]) <= width:
        return None
    found = statement(lines, line)
    if found is None or found != (line, line):
        return None
    new = toggle(lines[line - 1])
    return (line, new) if new is not None and "\n" in new else None
