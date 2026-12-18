"""The fixed controls (`jcctl`, Shift+F7) as the set's code says them; no Tk.

A page is one line of the set, written and read by the IDE:

    jcctl.page(1, knobs=["b1.lpf", "b1.room"], faders=["b1.atk", None, "p1.rel"])

Each place names a player's parameter ("player.parameter"); None leaves it
free. A page has two rows of ROW places: knobs above, faders below. The IDE
reads the lines from the text, whether they ran or not, as it reads the
launcher's marks.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field

ROW = 8  # places per row, whatever the device
ROWS = ("knobs", "faders")
_START = re.compile(r"^[ \t]*jcctl\s*\.\s*page\s*\(")
_MIX = re.compile(r"^jcmix\s*\.\s*levels\s*\(")
COMMENT = '# the controls, saved by JamCoder: "player.parameter" on each; None: free'
_TARGET = re.compile(r"^\s*([A-Za-z_]\w*)\s*\.\s*([A-Za-z_]\w*)\s*$")


@dataclass
class Page:
    number: int  # 1-based, as in the code
    knobs: list[str | None] = field(default_factory=lambda: [None] * ROW)
    faders: list[str | None] = field(default_factory=lambda: [None] * ROW)
    line: int = 0  # where it stands (1-based), 0 when not in the text yet
    end_line: int = 0

    def row(self, name: str) -> list[str | None]:
        return self.knobs if name == "knobs" else self.faders

    def empty(self) -> bool:
        return not any(self.knobs) and not any(self.faders)


def target(text: str | None) -> tuple[str, str] | None:
    """("b1", "lpf") for "b1.lpf"; None for anything else."""
    found = _TARGET.match(text or "")
    return (found.group(1), found.group(2)) if found else None


def _row(node: ast.expr | None) -> list[str | None]:
    out: list[str | None] = []
    if isinstance(node, ast.List | ast.Tuple):
        for item in node.elts[:ROW]:
            value = item.value if isinstance(item, ast.Constant) else None
            out.append(value if isinstance(value, str) and target(value) else None)
    return out + [None] * (ROW - len(out))


def _statement(lines: list[str], first: int) -> tuple[str, int]:
    """The statement that starts at index `first`, to its closing bracket:
    (its text, the index of its last line)."""
    depth, last = 0, first
    for last in range(first, len(lines)):
        depth += sum(lines[last].count(c) for c in "([{")
        depth -= sum(lines[last].count(c) for c in ")]}")
        if depth <= 0:
            break
    return "\n".join(s.strip() for s in lines[first : last + 1]), last


def parse(text: str) -> dict[int, Page]:
    """{page number: Page} of every `jcctl.page(…)` line; a line that does
    not parse (half typed) is left out, a later one of the same number wins."""
    pages: dict[int, Page] = {}
    lines = text.split("\n")
    for index, line in enumerate(lines):
        if not _START.match(line):
            continue
        source, last = _statement(lines, index)
        try:
            call = ast.parse(source).body[0].value  # type: ignore[attr-defined]
        except (SyntaxError, IndexError, AttributeError):
            continue
        if not isinstance(call, ast.Call) or not call.args:
            continue
        number = call.args[0]
        if not isinstance(number, ast.Constant) or not isinstance(number.value, int):
            continue
        rows = {k.arg: k.value for k in call.keywords if k.arg in ROWS}
        pages[max(1, number.value)] = Page(
            max(1, number.value),
            _row(rows.get("knobs")),
            _row(rows.get("faders")),
            index + 1,
            last + 1,
        )
    return pages


def render(page: Page) -> str:
    """The line of a page; trailing free places are left out."""

    def row(items: list[str | None]) -> str:
        items = list(items)
        while items and not items[-1]:
            items.pop()
        return "[" + ", ".join(f'"{i}"' if i else "None" for i in items) + "]"

    parts = [str(page.number)]
    parts += [f"{name}={row(page.row(name))}" for name in ROWS if any(page.row(name))]
    return f"jcctl.page({', '.join(parts)})"


def place(pages: dict[int, Page], number: int, row: str, name: str) -> tuple[Page, int]:
    """Where `name` goes: the first free place of `row` on page `number`,
    else of a later page (made if needed). (the page, the 0-based place);
    a name already on that page keeps its place."""
    page = pages.get(number) or Page(number)
    for where in (page.knobs, page.faders):
        if name in where:
            return page, where.index(name)
    at = number
    while True:
        page = pages.get(at) or Page(at)
        items = page.row(row)
        if None in items:
            return page, items.index(None)
        at += 1


def swap(page: Page, place: int, other: int) -> bool:
    """Two places of a page change over (0 … ROW-1 the knobs, then the
    faders); a free place takes the other's. False if nothing changed."""
    total = 2 * ROW
    if place == other or not (0 <= place < total and 0 <= other < total):
        return False

    def at(index: int) -> tuple[list[str | None], int]:
        return (page.knobs if index < ROW else page.faders), index % ROW

    (row_a, a), (row_b, b) = at(place), at(other)
    if row_a[a] is None and row_b[b] is None:
        return False
    row_a[a], row_b[b] = row_b[b], row_a[a]
    return True


def change(text: str, pages: dict[int, Page], page: Page) -> tuple[int, int, str]:
    """How the text changes so that it holds `page` as it is now: (first
    line, last line, new text) replacing lines first … last (1-based,
    inclusive); last == first - 1 inserts before `first`. An empty page's
    line goes. The first page goes to the end of the text, under a comment
    that says what it is, before the mixer's line."""
    placed = sorted((p for p in pages.values() if p.line), key=lambda p: p.number)
    lines = text.split("\n")
    if page.line:
        first, last = page.line, page.end_line
        if not page.empty():
            return first, last, render(page)
        if len(placed) == 1 and first > 1 and lines[first - 2].strip() == COMMENT:
            first -= 1
            if first > 1 and not "".join((lines[first - 2], *lines[last : last + 1])).strip():
                first -= 1  # the blank line above it too
        return first, last, ""
    before = [p for p in placed if p.number < page.number]
    if placed:
        line = before[-1].end_line + 1 if before else placed[0].line
        return line, line - 1, render(page)
    new = f"{COMMENT}\n{render(page)}\n"
    mix = next((n for n, line in enumerate(lines, 1) if _MIX.match(line)), 0)
    if mix:
        line = mix - 1 if mix > 1 and lines[mix - 2].startswith("#") else mix
        return line, line - 1, new
    body = max((n for n, line in enumerate(lines, 1) if line.strip()), default=0)
    if body:
        new = "\n" + new
    if body == len(lines):  # no line break at the end: after the last line
        return body + 1, body, new.rstrip("\n")
    return body + 1, len(lines), new
