"""The launcher: blocks of code run from buttons, keys and pads (no Tk,
unit-tested). How it is used: docs/manual.md (launcher, grid controllers).

A block is everything between two blank lines, as for Ctrl+Enter. A comment
in brackets anywhere in it marks it, on a line of its own above the players
or at the end of a line:

    # [3 chorus red @2,1]

Every part is optional and the order free:
- a number (`3`): the slot that Alt+3 runs (and pad 3 of a simple pad row);
- `@row` or `@column,row`: a fixed place in the grid (that column's stop
  button stops its players too, `Grid.guests`);
- a colour (`red`, `orange`, `yellow`, `lime`, `green`, `mint`, `cyan`,
  `sky`, `blue`, `purple`, `magenta`, `pink`, `white`; track_colours.py):
  the first colour word, or `colour=lime` (then colour words are label);
- the rest: the label; words in quotes are always label (`"red"`).

The grid (`grid`) works like a session view: a column per player, in the
order the players first appear in the text, and in it the player's blocks
from the top down, one per row. Blocks with players need no mark; a block
without players joins only when marked, in the column `code` after the
players. A block with several players spans their columns.

Scenes: a heading `# [scene chorus]` (name and colour optional) puts every
block below it, up to the next heading, into one row: the first heading's
blocks into row 1, and so on. Two blocks of the same player under one
heading: the lower one gets the pad. Once a text has headings, blocks above
the first one (setup, `Clock.bpm`) get no pad, unless marked with `@row`.
Launching such a scene stops, at the bar, the players it has no block for,
as in Ableton; `keep` lets them play on: `# [scene drop keep h1 b1]`, or a
line `# [keep h1]` under the heading.

Words of the file, each alone in its brackets on a line of its own:
- `# [setup]` in a block: it runs once when the file opens (tempo, scale,
  root), and it gets no pad;
- `# [autofold]` / `# [autofold off]`: from this line down to the next
  such line, lines longer than the editor's line length fold their
  arguments by themselves (as Ctrl+J), or do not, whatever the settings
  say; above the first one the settings decide.

Keywords (`scene`, `keep`, `strip`, `setup`, `autofold`, `-`) count only as
a mark's first word, `setup` and `autofold` only alone: `# [scene setup]`
is a scene named setup, `# [setup bass]` a pad named so. Words in quotes are
always label: `# ["setup"]`, `# [scene "red"]`. The editor colours what a
mark's words are (`mark_parts`).

What stays off the controller:
- `# [-]` in a block: the block;
- `# [- d3 p9]` anywhere: these players (no column, no fader);
- `# [- begin]` … `# [- end]`: every block in between.

A group becomes one column when its line is marked,
`drums = Group(d1, d2, d3)  # [strip]`, or when code binds it to a strip
(`apc[1].bind(drums)`): its members' blocks go there, at the place of the
first one. Under one scene heading the blocks of its members share one pad, which starts
them all. Strips bound in code (`fixed`) keep their column; the others
follow the text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

from . import track_colours
from .blocks import Block, block_starts, find_block

_BRACKETS = re.compile(r"\[([^\]\n]*)\]")
_PLACE = re.compile(r"@(?:(\d+),)?(\d+)\Z")
_NAME = re.compile(r"[A-Za-z_][\w.]*")
_CALL = re.compile(r">>\s*(.*)")
_TOKEN = re.compile(r"\"([^\"]*)\"|'([^']*)'|(\S+)")  # a word, or words in quotes
_COLOUR_IS = re.compile(r"colou?r=(\S+)\Z")
QUOTED = "\x00"  # marks a token that was in quotes: a label, never a colour

COLOURS = track_colours.NAMES
# `# [punchcard p1]`: visuals.py reads those
VISUALS = ("punchcard", "spectrum", "level", "scope", "keyboard")
MODES = ("rerun", "toggle")
CODE = ""  # the name of the column for blocks without players
GAP = "-"  # a column nothing is bound to (no player has this name)
LABEL_CHARS = 16
_AT_ONCE = re.compile(r"\bonce\([^#\n]*\bnow\s*=\s*True")
_AFTER = re.compile(r"(?<![\w.])after\s*\(")
_GROUP = re.compile(r"\s*([A-Za-z_]\w*)\s*=\s*Group\(([^)]*)\)")


@dataclass(frozen=True)
class Mark:
    number: int | None = None
    column: int | None = None
    row: int | None = None
    colour: str = ""
    label: str = ""
    skip: bool = False  # `# [-]`: this block stays off the controller
    skip_names: tuple[str, ...] = ()  # `# [- d3 p9]`: these players do
    region: str = ""  # `# [- begin]` / `# [- end]`
    strip: bool = False  # `# [strip]` on a Group line: one column for its players
    scene: bool = False  # `# [scene name colour]`: the blocks below are one row
    keep: tuple[str, ...] = ()  # `keep h1 b1`: players a scene lets play on
    setup: bool = False  # `# [setup]`: the block runs when the file opens
    autofold: str = ""  # `# [autofold]`: "on"; `# [autofold off]`: "off"


@dataclass(frozen=True)
class Slot:
    number: int
    first_line: int  # the block, 1-based, inclusive
    last_line: int
    mark_line: int  # the line with the comment
    label: str
    players: tuple[str, ...]


@dataclass(frozen=True)
class Clip:
    column: int  # 1-based; the first of `span`
    row: int
    span: tuple[int, ...]  # the columns it covers: one per player
    first_line: int
    last_line: int
    label: str
    players: tuple[str, ...]
    colour: str = ""
    number: int | None = None
    more: tuple[tuple[int, int], ...] = ()  # a group's pad in a scene: its other blocks
    # a block of several players: (player, colour, label) of marks on its lines
    lines: tuple[tuple[str, str, str], ...] = ()
    cut: bool = False  # a lower block of the scene took some of its players' pads

    @property
    def split(self) -> bool:
        """Its pads start only their own player's lines: a block of several
        players (in several columns, or some taken by a lower block)."""
        return len(self.span) > 1 or self.cut

    def line_mark(self, player: str) -> tuple[str, str]:
        """(colour, label) a mark on `player`'s line gives its pad, or ("", "")."""
        return next(((c, label) for p, c, label in self.lines if p == player), ("", ""))

    @property
    def blocks(self) -> tuple[tuple[int, int], ...]:
        """(first line, last line) of all it starts, from the top."""
        return ((self.first_line, self.last_line), *self.more)


@dataclass
class Grid:
    columns: list[str] = field(default_factory=list)  # player names; CODE for code
    clips: list[Clip] = field(default_factory=list)
    members: dict[str, tuple[str, ...]] = field(default_factory=dict)  # a group column's
    scene_names: dict[int, str] = field(default_factory=dict)  # row -> `# [scene name]`
    scenes: bool = False  # the rows come from scene headings: a scene stops the rest
    keeps: dict[int, frozenset] = field(default_factory=dict)  # row -> players kept on
    # column -> players of other columns whose block lies here (`@column,row`):
    # its stop button stops them too
    guests: dict[int, tuple[str, ...]] = field(default_factory=dict)
    # row -> (first, last line) of the scene's own after: a block of its own
    # under the heading with an after and no players; it runs with the scene
    scene_afters: dict[int, tuple[int, int]] = field(default_factory=dict)
    # row -> the colour of its heading (`# [scene drop red]`): every pad of it
    scene_colours: dict[int, str] = field(default_factory=dict)
    # row -> (first, last, players) of every block of the scene, from the top:
    # the scene button runs them all, also those a lower block took the pads of
    scene_blocks: dict[int, tuple[tuple[int, int, tuple[str, ...]], ...]] = field(
        default_factory=dict
    )

    def players_of(self, column: int) -> tuple[str, ...]:
        """The players a column stands for: its player, a group's members,
        and the players of blocks placed in it with `@column,row`."""
        if not 0 < column <= len(self.columns):
            return ()
        name = self.columns[column - 1]
        own = () if name in (CODE, GAP) else self.members.get(name, (name,))
        guests = tuple(p for p in self.guests.get(column, ()) if p not in own)
        return own + guests

    @property
    def rows(self) -> int:
        return max((c.row for c in self.clips), default=0)

    def at(self, column: int, row: int) -> Clip | None:
        return next((c for c in self.clips if c.row == row and column in c.span), None)

    def row(self, row: int) -> list[Clip]:
        """The clips of a row, each once (a scene)."""
        return [c for c in self.clips if c.row == row]

    def column(self, column: int) -> list[Clip]:
        return [c for c in self.clips if column in c.span]


def comment_start(line: str) -> int | None:
    """The column of the `#` that starts a comment, None without one; a `#`
    in a string does not count."""
    quote = ""
    i = 0
    while i < len(line):
        c = line[i]
        if quote:
            if c == "\\":
                i += 1
            elif line.startswith(quote, i):
                i += len(quote) - 1
                quote = ""
        elif c in "'\"":
            quote = c * 3 if line.startswith(c * 3, i) else c
            i += len(quote) - 1
        elif c == "#":
            return i
        i += 1
    return None


def parse_mark(line: str) -> Mark | None:
    """The mark a line's comment holds, if its comment starts with brackets."""
    at = comment_start(line)
    if at is None:
        return None
    found = _BRACKETS.match(line[at + 1 :].lstrip())
    if found is None:
        return None
    tokens = [
        QUOTED + (m.group(1) if m.group(1) is not None else m.group(2))
        if m.group(3) is None
        else m.group(3)
        for m in _TOKEN.finditer(found.group(1))
    ]
    if tokens and tokens[0] in VISUALS:  # a card of a player, no clip
        return None
    if tokens[:1] == ["-"]:
        rest = tokens[1:]
        region = rest[0] if rest[:1] in (["begin"], ["end"]) and len(rest) == 1 else ""
        names = () if region else tuple(rest)
        return Mark(skip=not region and not names, skip_names=names, region=region)
    if tokens == ["strip"]:
        return Mark(strip=True)
    if tokens == ["setup"]:
        return Mark(setup=True)
    if tokens in (["autofold"], ["autofold", "on"], ["autofold", "off"]):
        return Mark(autofold=tokens[1] if len(tokens) > 1 else "on")
    if tokens[:1] == ["keep"]:
        return Mark(keep=tuple(tokens[1:]))
    if tokens[:1] == ["scene"]:
        head, keep = tokens[1:], ()
        if "keep" in head:
            at = head.index("keep")
            head, keep = head[:at], tuple(head[at + 1 :])
        colour, words = _colour_and_words(head)
        return Mark(colour=colour, label=" ".join(words), scene=True, keep=keep)
    number = column = row = None
    colour, words = _colour_and_words(tokens, keep_places=True)
    rest: list[str] = []
    for token in words:
        place = _PLACE.match(token)
        if token.isdigit() and number is None and not rest:
            if int(token) < 1:
                return None
            number = int(token)
        elif place is not None and int(place.group(2)) >= 1:
            column = int(place.group(1)) if place.group(1) else None
            row = int(place.group(2))
        else:
            rest.append(token.lstrip(QUOTED))
    return Mark(number, column or None, row, colour, " ".join(rest))


def _colour_and_words(tokens: list[str], keep_places: bool = False) -> tuple[str, list[str]]:
    """A mark's colour and its other words: `colour=lime` (or `color=`)
    decides; without it the first colour word not in quotes. Quoted words
    stay words (a label "red herring")."""
    explicit = [m.group(1) for t in tokens if (m := _COLOUR_IS.match(t))]
    words = [t for t in tokens if not _COLOUR_IS.match(t)]
    if explicit:
        colour = track_colours.colour_name(explicit[-1]) or ""
        out = words
    else:
        colour, out = "", []
        for token in words:
            if not colour and not token.startswith(QUOTED) and track_colours.colour_name(token):
                colour = track_colours.colour_name(token)
            else:
                out.append(token)
    if not keep_places:
        out = [t.lstrip(QUOTED) for t in out]
    return colour, out


def _code_name(code: str) -> str:
    """What a block without players is called: the start of its first line
    of code (`Clock.bpm` for `Clock.bpm = 140`)."""
    for line in code.split("\n"):
        at = comment_start(line)
        line = (line if at is None else line[:at]).strip()
        if line:
            found = _NAME.match(line)
            return found.group(0) if found else line[:LABEL_CHARS]
    return ""


def at_once(code: str) -> bool:
    """A block with `once(p1, now=True)` is a pad for a sound at once: it
    does not wait for the bar like other blocks with players."""
    return any(
        _AT_ONCE.search(line if (at := comment_start(line)) is None else line[:at])
        for line in code.split("\n")
    )


def _short(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= LABEL_CHARS else text[: LABEL_CHARS - 1] + "…"


def _player_call(code: str) -> str:
    """What a one-player block plays, for its label: `play("x-o-")` → `play("x-o-")`."""
    for line in code.split("\n"):
        at = comment_start(line)
        found = _CALL.search(line if at is None else line[:at])
        if found:
            return _short(found.group(1))
    return ""


@dataclass(frozen=True)
class _Marked:
    block: Block
    mark: Mark | None
    mark_line: int
    players: tuple[str, ...]
    columns: tuple[str, ...] = ()  # where its players are: a group's name for a member
    scene: int = 0  # the scene heading above it (1-based), 0: none
    more: tuple[_Marked, ...] = ()  # the blocks below it that share its pad


def groups(text: str) -> dict[str, tuple[str, tuple[str, ...], bool]]:
    """{name: (line, members, marked)} of the text's `name = Group(a, b)`
    lines; `marked`: with `# [strip]`."""
    found = {}
    for n, line in enumerate(text.split("\n"), start=1):
        match = _GROUP.match(line)
        if match:
            members = tuple(m.strip() for m in match.group(2).split(",") if m.strip())
            mark = parse_mark(line)
            found[match.group(1)] = (n, members, bool(mark and mark.strip))
    return found


def skipped(text: str) -> tuple[set[str], list[tuple[int, int]]]:
    """The players `# [- …]` leaves out, and the line ranges between
    `# [- begin]` and `# [- end]` (an open one runs to the end)."""
    names: set[str] = set()
    ranges, begin = [], None
    lines = text.split("\n")
    for n, line in enumerate(lines, start=1):
        mark = parse_mark(line)
        if mark is None:
            continue
        names.update(mark.skip_names)
        if mark.region == "begin" and begin is None:
            begin = n
        elif mark.region == "end" and begin is not None:
            ranges.append((begin, n))
            begin = None
    if begin is not None:
        ranges.append((begin, len(lines)))
    return names, ranges


def scenes(text: str) -> list[tuple[int, str, str]]:
    """(line, name, colour) of the text's scene headings, from the top."""
    out = []
    for n, line in enumerate(text.split("\n"), start=1):
        mark = parse_mark(line) if "scene" in line else None
        if mark is not None and mark.scene:
            out.append((n, mark.label, mark.colour))
    return out


def setup_blocks(text: str) -> list[Block]:
    """The blocks with a `# [setup]` line, from the top: run when the file opens."""
    out = []
    lines = text.split("\n")
    for n, line in enumerate(lines, start=1):
        if "setup" not in line:
            continue
        mark = parse_mark(line)
        block = find_block(text, n) if mark is not None and mark.setup else None
        if block is not None and all(block.first_line != b.first_line for b in out):
            out.append(block)
    return out


def autofold(text: str, at: int | None = None) -> bool | None:
    """The file's own say on folding long lines at line `at` (1-based): the
    nearest `# [autofold]` (True) or `# [autofold off]` (False) line at or
    above it, None without one; without `at` the last in the file."""
    said = None
    for n, line in enumerate(text.split("\n"), start=1):
        if at is not None and n > at:
            break
        if "autofold" in line:
            mark = parse_mark(line)
            if mark is not None and mark.autofold:
                said = mark.autofold == "on"
    return said


KEYWORDS = ("scene", "keep", "strip", "setup", "autofold", "-")


def mark_parts(line: str) -> list[tuple[int, int, str]]:
    """(start, end, kind) of the words of a line's mark that are not label:
    kind "key" for a keyword (and `on`/`off`, `begin`/`end` after theirs),
    a colour's name for the word that gives the colour. Empty without a
    mark."""
    if "[" not in line:
        return []
    mark = parse_mark(line)
    if mark is None:
        return []
    at = comment_start(line)
    rest = line[at + 1 :]
    opened = at + 1 + len(rest) - len(rest.lstrip()) + 1  # after the "["
    found = _BRACKETS.match(rest.lstrip())
    words = [
        (m.start() + opened, m.end() + opened, m.group(3)) for m in _TOKEN.finditer(found.group(1))
    ]
    out: list[tuple[int, int, str]] = []
    plain = [(a, b, w) for a, b, w in words if w is not None]  # not in quotes
    first = words[0][2] if words else None
    meant = {
        "scene": mark.scene, "strip": mark.strip, "setup": mark.setup,
        "autofold": bool(mark.autofold), "keep": True,
        "-": bool(mark.skip or mark.skip_names or mark.region),
    }  # fmt: skip
    if first in KEYWORDS and meant[first]:
        out.append((words[0][0], words[0][1], "key"))
        follows = {"autofold": ("on", "off"), "-": ("begin", "end")}.get(first, ())
        out += [(a, b, "key") for a, b, w in plain[1:2] if w in follows]
        if first == "scene":
            out += [(a, b, "key") for a, b, w in plain[1:] if w == "keep"][:1]
    if mark.colour:
        explicit = [(a, b) for a, b, w in plain if _COLOUR_IS.match(w)]
        if explicit:
            out.append((*explicit[-1], mark.colour))
        else:
            keeps = [a for a, b, w in plain if w == "keep"] if mark.scene else []
            cut = keeps[0] if keeps else len(line)
            for a, b, w in plain[1 if mark.scene else 0 :]:
                if a < cut and track_colours.colour_name(w) == mark.colour:
                    out.append((a, b, mark.colour))
                    break
    return sorted(out)


def scene_keeps(text: str) -> dict[int, frozenset[str]]:
    """{row: players its launch lets play on}: `keep` in the heading or in a
    `# [keep …]` line below it."""
    out: dict[int, set[str]] = {}
    row = 0
    for line in text.split("\n"):
        mark = parse_mark(line) if "scene" in line or "keep" in line else None
        if mark is None:
            continue
        if mark.scene:
            row += 1
        if row and mark.keep:
            out.setdefault(row, set()).update(mark.keep)
    return {r: frozenset(names) for r, names in out.items()}


def _line_only(mark: Mark) -> bool:
    """A mark of colour and label only: on a player's line in a block of
    several players it is that player's pad's, not the block's."""
    return (mark.number is None and mark.column is None and mark.row is None
            and not (mark.skip or mark.skip_names or mark.region or mark.strip
                     or mark.scene or mark.keep or mark.setup
                     or mark.autofold))  # fmt: skip


def _statement_lines(block, players, names) -> dict[int, str]:
    """{line: player} of the players' statements in `block`."""
    out = {}
    for p in players:
        if p.name in names and block.first_line <= p.line <= block.last_line:
            for n in range(p.line, getattr(p, "end_line", p.line) + 1):
                out[n] = p.name
    return out


def _line_marks(text: str, block, players, names) -> tuple[tuple[str, str, str], ...]:
    """(player, colour, label) of the marks on the players' lines of a block
    of several players."""
    if len(names) < 2:
        return ()
    lines = text.split("\n")
    found: dict[str, tuple[str, str, str]] = {}
    for n, player in _statement_lines(block, players, names).items():
        mark = parse_mark(lines[n - 1])
        if mark is not None and _line_only(mark) and player not in found:
            found[player] = (player, mark.colour, mark.label)
    return tuple(found.values())


def _blocks(text: str, players) -> list[_Marked]:
    """Every block with its first mark (a scene heading is none), its
    players and its scene, from the top."""
    lines = text.split("\n")
    headings = [line for line, _name, _colour in scenes(text)]
    out = []
    for start in block_starts(text):
        block = find_block(text, start)
        if block is None:
            continue
        names = tuple(
            dict.fromkeys(
                p.name
                for p in sorted(players, key=lambda p: p.line)
                if block.first_line <= p.line <= block.last_line
            )
        )
        own = _statement_lines(block, players, names) if len(names) > 1 else {}
        mark, mark_line = None, 0
        for n in range(block.first_line, block.last_line + 1):
            found = parse_mark(lines[n - 1])
            if found is None or found.scene or found.keep or found.autofold:
                continue
            if n in own and _line_only(found):  # that player's pad's (Clip.lines)
                continue
            mark, mark_line = found, n
            break
        scene = sum(1 for line in headings if line <= block.last_line)
        out.append(_Marked(block, mark, mark_line, names, scene=scene))
    return out


def slots(text: str, players=()) -> dict[int, Slot]:
    """The numbered blocks of a text by slot number. `players` are the text's
    player lines (`language.PlayerLine`: name, line); the first block wins a
    number marked twice (see `doubled`)."""
    found: dict[int, Slot] = {}
    for item in _blocks(text, players):
        mark, block = item.mark, item.block
        if mark is None or mark.number is None or mark.number in found:
            continue
        label = mark.label or " ".join(item.players) or _code_name(block.code)
        found[mark.number] = Slot(
            mark.number,
            block.first_line,
            block.last_line,
            item.mark_line,
            label or f"slot {mark.number}",
            item.players,
        )
    return dict(sorted(found.items()))


def doubled(text: str) -> list[tuple[int, int]]:
    """(line, number) of marks whose number an earlier block already has."""
    seen: set[int] = set()
    out = []
    for item in _blocks(text, ()):
        number = item.mark.number if item.mark else None
        if number is None:
            continue
        if number in seen:
            out.append((item.mark_line, number))
        seen.add(number)
    return out


def _marks(item: _Marked) -> list[Mark]:
    """The marks of the blocks on its pad, from the top."""
    return [part.mark for part in (item, *item.more) if part.mark is not None]


def _clip_label(item: _Marked) -> str:
    label = next((mark.label for mark in _marks(item) if mark.label), "")
    if not label and len(item.players) == 1:
        label = _player_call(item.block.code) or item.players[0]
    return _short(label or " ".join(item.players) or _code_name(item.block.code)) or "code"


def _place(items: list[_Marked], columns: list[str]) -> list[tuple[_Marked, int, tuple[int, ...]]]:
    """(item, row, span) for each item: fixed places first, then everything
    else from the top, each in the first row free in all its columns."""
    taken: set[tuple[int, int]] = set()
    placed, rest = [], []

    def span_of(item: _Marked) -> tuple[int, ...]:
        return tuple(sorted(columns.index(name) + 1 for name in item.columns or (CODE,)))

    def take(item, row, span) -> None:
        taken.update((c, row) for c in span)
        placed.append((item, row, span))

    for item in items:
        mark = item.mark
        span = (mark.column,) if mark and mark.column else span_of(item)
        if mark and mark.row and all((c, mark.row) not in taken for c in span):
            take(item, mark.row, span)
        else:
            rest.append(item)
    if any(item.scene for item in items):  # scenes: their row; the lower block wins
        for item in reversed(rest):
            span = span_of(item)
            free = tuple(c for c in span if (c, item.scene) not in taken)
            if item.scene and free == span:
                take(item, item.scene, span)
            elif item.scene and free and len(span) > 1:  # the others' pads stay
                take(item, item.scene, free)
            elif item.scene:
                _join(placed, item, span)
        return placed
    for item in rest:
        span, row = span_of(item), 1
        while any((c, row) in taken for c in span):
            row += 1
        take(item, row, span)
    return placed


def _join(placed: list, item: _Marked, span: tuple[int, ...]) -> None:
    """A block of a group's member goes onto the pad another member has in
    this scene; not if one of its players has a block there already."""
    for n, (there, row, columns) in enumerate(placed):
        if (there.scene, columns, there.columns) != (item.scene, span, item.columns):
            continue
        fixed = there.mark is not None and there.mark.row
        group = len(item.columns) == 1 and item.columns[0] not in item.players
        if group and not fixed and not set(item.players) & set(there.players):
            # from the bottom up: the new one is the first
            players = item.players + there.players
            placed[n] = replace(item, players=players, more=(there, *there.more)), row, columns
        return


def _on_controller(text: str, players, fixed: dict) -> list[_Marked]:
    """The blocks that become clips, each with the columns of its players."""
    names, ranges = skipped(text)
    headed = bool(scenes(text))  # with headings, what is above the first is setup
    folded = {}  # member -> group
    for name, (_line, members, marked) in groups(text).items():
        if marked or name in fixed.values():
            folded.update((member, name) for member in members if member not in fixed.values())
    out = []
    for item in _blocks(text, players):
        mark = item.mark
        if mark is not None and (
            mark.skip or mark.skip_names or mark.region or mark.strip or mark.keep or mark.setup
        ):
            continue
        block = item.block
        if any(a <= block.first_line and block.last_line <= b for a, b in ranges):
            continue
        kept = tuple(p for p in item.players if p not in names)
        if item.players and not kept:
            continue
        if not kept and mark is None:
            continue
        if headed and not item.scene and not (mark and mark.row):
            continue
        columns = tuple(dict.fromkeys(folded.get(p, p) for p in kept))
        out.append(_Marked(block, mark, item.mark_line, kept, columns, item.scene))
    return out


def has_after(code: str) -> bool:
    """`after(…)` in the code, not in a comment."""
    return any(
        _AFTER.search(line if (at := comment_start(line)) is None else line[:at])
        for line in code.split("\n")
    )


def with_scene_players(code: str, players) -> str:
    """A scene's own after, told the scene's players: `after(bars=8)` →
    `after(scene_players=["d1", "b1"], bars=8)` (the agent counts them)."""
    names = ", ".join(f'"{p}"' for p in players)
    out = []
    for line in code.split("\n"):
        at = comment_start(line)
        head, tail = (line, "") if at is None else (line[:at], line[at:])
        out.append(_AFTER.sub(lambda m: f"{m.group(0)}scene_players=[{names}], ", head) + tail)
    return "\n".join(out)


def _scene_afters(text: str, players) -> dict[int, tuple[int, int]]:
    """{row: (first, last line)} of the blocks with an `after` and no
    players under a scene heading (the last in a scene counts)."""
    if not scenes(text):
        return {}
    _names, ranges = skipped(text)
    out = {}
    for item in _blocks(text, players):
        block = item.block
        if not item.scene or item.players or item.mark is not None:
            continue
        if any(a <= block.first_line and block.last_line <= b for a, b in ranges):
            continue
        if has_after(block.code):
            out[item.scene] = (block.first_line, block.last_line)
    return out


def _columns(order: list[str], fixed: dict) -> list[str]:
    """Bound strips at their place, the rest of `order` in the gaps, from
    the left; GAP where nothing is."""
    pool = [n for n in order if n not in fixed.values()]
    columns, place = [], 1
    while pool or place <= max(fixed, default=0):
        if place in fixed:
            columns.append(fixed[place])
        else:
            columns.append(pool.pop(0) if pool else GAP)
        place += 1
    return columns


def follow_up(grid: Grid, scene: str | None, player: str | None):
    """What an `after(scene=…, player=…)` starts: ("scene", row), ("clip",
    the player's block: in that scene, else its first in the text), or
    (None, why not)."""
    row = None
    if scene is not None:
        rows = [r for r, name in sorted(grid.scene_names.items())
                if name.casefold() == scene.casefold()]  # fmt: skip
        if not rows:
            return None, f"no scene {scene}"
        row = rows[0]
        if player is None:
            return "scene", row
    clips = [c for c in grid.clips if player in c.players and (row is None or c.row == row)]
    if not clips:
        return None, f"no block of {player}" + (f" in scene {scene}" if scene else "")
    return "clip", min(clips, key=lambda c: c.first_line)


def after_run(after: dict, beat: float) -> tuple[int, bool]:
    """(the run an `after` is in at `beat`, 1-based; whether it is its last)
    from the agent's event: start, end, times, run (None: bars)."""
    times = max(1, int(after.get("times") or 1))
    start, end = float(after.get("start") or 0), float(after.get("end") or 0)
    unit = float(after.get("run") or 0) or (end - start) / times or 1.0
    run = min(times, max(1, int((beat - start) // unit) + 1))
    return run, run == times or beat >= end - unit


def after_target(after: dict) -> str:
    """What an `after` starts, as the counter says it: a scene, a player, or
    both ("drop d1"); ■ for a stop."""
    names = (after.get("scene"), after.get("player"))
    return " ".join(str(n) for n in names if n is not None) or "■"


def after_text(afters, beat: float) -> str:
    """The status line while `after`s count: "d1 2/4 → drop", one each."""
    shown = []
    for after in afters:
        players = list(after.get("players") or ())
        who = players[0] + ("…" if len(players) > 1 else "") if players else "code"
        run, _last = after_run(after, beat)
        shown.append(f"{who} {run}/{after.get('times')} → {after_target(after)}")
    return "   ".join(shown)


def with_afters(grid: Grid, lights: list, afters, beat: float) -> list:
    """The lights with what the `after`s say: the pads of the block that
    counts show "3/4 → drop" (the target, or ■ for a stop); in the last run
    the target's pads blink as a launched clip does ("starting"), a block
    that stops blinks as stopping."""
    out = [list(light) for light in lights]
    at = {(c, r): light for light in out for c, r in [light[:2]]}
    for after in afters:
        players = set(after.get("players") or ())
        run, last = after_run(after, beat)
        scene, player = after.get("scene"), after.get("player")
        target = after_target(after)
        sources = [c for c in grid.clips if players & set(c.players)
                   and any(at.get((col, c.row), [0, 0, ""])[2] in ("playing", "partly")
                           for col in c.span)]  # fmt: skip
        for clip in sources:
            for col in clip.span:
                light = at.get((col, clip.row))
                if light is not None:
                    light[4] = f"{run}/{after.get('times')} → {target}"
                    if last and scene is None and player is None:
                        light[2] = "stopping"
        if not last or (scene is None and player is None):
            continue
        kind, found = follow_up(grid, scene, player)
        targets = grid.row(found) if kind == "scene" else [found] if kind == "clip" else []
        for clip in targets:
            for col in clip.span:
                light = at.get((col, clip.row))
                if light is not None and light[2] == "clip":
                    light[2] = "starting"
    return out


def grid(text: str, players=(), fixed: dict | None = None) -> Grid:
    """The session view of a text (see the module's docstring). `fixed`:
    {column: name} the controller's code bound; the other columns follow
    the text."""
    fixed = {int(c): str(n) for c, n in (fixed or {}).items() if int(c) >= 1 and n}
    marked = _on_controller(text, players, fixed)
    order: list[str] = []
    for item in marked:
        order.extend(name for name in item.columns if name not in order)
    columns = _columns(order, fixed)  # every name of `order` gets one
    items = marked
    if any(not item.columns for item in items):
        columns.append(CODE)
    placed = _place(items, columns)
    widest = max((max(span) for _i, _r, span in placed), default=0)
    columns += [CODE] * (widest - len(columns))  # a fixed place right of the last column
    found = groups(text)

    def in_span(item: _Marked, span: tuple[int, ...]) -> tuple[str, ...]:
        """The players of `item` whose column is in `span` (all, if it has its own)."""
        if len(span) >= len(set(item.columns)) or (item.mark and item.mark.column):
            return item.players
        names = {columns[c - 1] for c in span}
        members = {p for n in names for p in found.get(n, (0, ()))[1]}
        return tuple(p for p in item.players if p in names or p in members)

    clips = [
        Clip(
            span[0],
            row,
            span,
            item.block.first_line,
            item.block.last_line,
            _clip_label(item),
            in_span(item, span),
            next((mark.colour for mark in _marks(item) if mark.colour), ""),
            next((mark.number for mark in _marks(item) if mark.number), None),
            tuple((part.block.first_line, part.block.last_line) for part in item.more),
            _line_marks(text, item.block, players, item.players),
            in_span(item, span) != item.players,
        )
        for item, row, span in placed
    ]
    clips.sort(key=lambda c: (c.row, c.column))
    members = {name: found[name][1] for name in columns if name in found}
    headings = scenes(text)
    names = {row: name for row, (_line, name, _c) in enumerate(headings, start=1) if name}
    guests: dict[int, tuple[str, ...]] = {}
    for item, _row, span in placed:
        if item.mark and item.mark.column:  # a block put into another column
            column = span[0]
            own = members.get(columns[column - 1], (columns[column - 1],))
            new = [p for p in item.players if p not in own and p not in guests.get(column, ())]
            if new:
                guests[column] = guests.get(column, ()) + tuple(new)
    tints = {row: c for row, (_line, _name, c) in enumerate(headings, start=1) if c}
    return Grid(columns, clips, members, names, bool(headings), scene_keeps(text), guests,
                _scene_afters(text, players), tints, _scene_blocks(marked, placed))  # fmt: skip


def _scene_blocks(marked: list[_Marked], placed) -> dict:
    """{row: (first, last, players) of its blocks from the top}: those placed
    in the row, and the scene's blocks that got no pad (a lower block of the
    same players took them)."""
    out: dict[int, list] = {}
    where = {item.block.first_line: row for item, row, _span in placed}
    for item, row, _span in placed:
        for part in (item, *item.more):
            where.setdefault(part.block.first_line, row)
    for item in marked:
        row = where.get(item.block.first_line, item.scene if item.scene else 0)
        if row and (item.scene or item.block.first_line in where):
            out.setdefault(row, []).append(
                (item.block.first_line, item.block.last_line, item.players)
            )
    return {row: tuple(sorted(found)) for row, found in out.items()}


def running(slot, states: dict) -> list[str]:
    """The players of a slot or clip that run (`states`: the `players` event
    by name)."""
    return [name for name in slot.players if name in states]


def action(
    slot, states: dict, mode: str = "rerun", other: bool = False, plays: bool | None = None
) -> str:
    """What a press does: "run", "stop" or "none" (stop what does not play).
    `mode` "rerun" runs again what plays, "toggle" stops it; `other` (Shift,
    the device's shift button) does the other of the two. `plays`: whether
    it counts as playing (a clip only plays while its player plays that
    clip); by default when one of its players runs."""
    if plays is None:
        plays = bool(running(slot, states))
    stop = (plays and not other) if mode == "toggle" else other
    if stop:
        return "stop" if plays else "none"
    return "run"


def state(slot, states: dict, pending: bool = False, error: bool = False) -> str:
    """How a slot looks: "error", "starting" (waits for the bar or for its
    players to report), "stopping", "playing", "partly" (some of its players
    play) or "off"."""
    if error:
        return "error"
    if pending:
        return "starting"
    on = running(slot, states)
    if not on:
        return "off"
    if any((states.get(name) or {}).get("stopping") for name in on):
        return "stopping"
    return "playing" if len(on) == len(slot.players) else "partly"


def pad_players(grid: Grid, clip: Clip, column: int) -> tuple[str, ...]:
    """The players of `clip` whose pad is in `column` (a block of several
    players has a pad in each of their columns)."""
    own = set(grid.players_of(column))
    return tuple(p for p in clip.players if p in own) or clip.players


def pad_part(grid: Grid, clip: Clip, column: int, text: str, players) -> Clip:
    """What one pad of a block of several players starts: only its
    player's lines (`players`: the text's player lines, with `line` and
    `end_line`). The scene button starts the whole block; a block of one
    player, or a group's pad, is the clip itself."""
    if not clip.split:
        return clip
    own = pad_players(grid, clip, column)
    last: dict[str, tuple[int, int]] = {}  # a player twice in the block: the lower wins
    for p in sorted(players, key=lambda p: p.line):
        if p.name in own and any(a <= p.line <= b for a, b in clip.blocks):
            last[p.name] = (p.line, getattr(p, "end_line", p.line))
    ranges = sorted(last.values())
    if not ranges:
        return clip
    lines = text.split("\n")
    code = "\n".join(lines[ranges[0][0] - 1 : ranges[0][1]])
    colour, label = clip.line_mark(own[0])
    label = _short(label) if label else _player_call(code) or " ".join(own)
    return Clip(column, clip.row, (column,), ranges[0][0], ranges[0][1], label, own,
                colour or clip.colour, clip.number, tuple(ranges[1:]))  # fmt: skip


def clip_state(
    clip: Clip, states: dict, current: dict, pending: bool = False, error: bool = False
) -> str:
    """As `state`, but a clip plays only while its players play it: `current`
    says for each player the first line of the block it ran last. A column
    whose player plays another of its clips leaves this one "off"."""
    if error or pending:
        return state(clip, states, pending, error)
    starts = {first for first, _last in clip.blocks}
    mine = [name for name in running(clip, states) if current.get(name) in starts]
    if not mine:
        return "off"
    if any((states.get(name) or {}).get("stopping") for name in mine):
        return "stopping"
    return "playing" if len(mine) == len(clip.players) else "partly"


def muted(slot, states: dict) -> bool:
    on = running(slot, states)
    return bool(on) and all((states.get(name) or {}).get("muted") for name in on)
