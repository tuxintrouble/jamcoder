"""Snippets with placeholders, palettes' fuzzy search (no Tk, unit-tested).

Snippet syntax: `${1:default}` or `$1` are stops in order, `$0` is where the
cursor ends up. A snippet file is plain code; an optional first line
`# name: description` gives it a title.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from pathlib import Path

from . import documents

_PLACEHOLDER = re.compile(r"\$\{(\d+)(?::([^{}]*))?\}|\$(\d+)")
_TITLE = re.compile(r"#\s*([^:\n]+?)\s*(?::\s*(.*))?$")
BUILTIN_DIR = Path(__file__).with_name("snippet_files")


@dataclass(frozen=True)
class Stop:
    number: int
    start: int  # offset in the expanded text
    end: int


@dataclass(frozen=True)
class Snippet:
    name: str
    description: str
    body: str
    path: Path | None = None  # the file it comes from


def expand(snippet: str) -> tuple[str, list[Stop]]:
    """Plain text and its stops, in visiting order ($0 last)."""
    out, stops, pos = [], [], 0
    length = 0
    for match in _PLACEHOLDER.finditer(snippet):
        chunk = snippet[pos : match.start()]
        out.append(chunk)
        length += len(chunk)
        default = match.group(2) or ""
        stops.append(Stop(int(match.group(1) or match.group(3)), length, length + len(default)))
        out.append(default)
        length += len(default)
        pos = match.end()
    out.append(snippet[pos:])
    stops.sort(key=lambda s: (s.number == 0, s.number))
    return "".join(out), stops


def parse_file(name: str, text: str) -> Snippet:
    first, _, rest = text.partition("\n")
    title = _TITLE.match(first) if first.startswith("#") and ":" in first else None
    if title:
        return Snippet(title.group(1), title.group(2) or "", rest.strip("\n"))
    return Snippet(name, "", text.strip("\n"))


def load(directories) -> list[Snippet]:
    """All snippets; a later directory replaces a snippet of the same name."""
    found: dict[str, Snippet] = {}
    for directory in directories:
        try:
            files = sorted(Path(directory).glob("*.py"))
        except OSError:
            continue
        for path in files:
            try:
                snippet = parse_file(path.stem, path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError):
                continue
            found[snippet.name] = replace(snippet, path=path)
    return sorted(found.values(), key=lambda s: s.name.lower())


NEW_BODY = "p1 >> pluck(${1:[0, 2, 4]}, dur=${2:1/2})$0"


def file_stem(name: str) -> str:
    """A snippet's name as a file name: letters, digits, - and _."""
    stem = re.sub(r"[^\w-]+", "_", name.strip(), flags=re.UNICODE).strip("_")
    return stem or "snippet"


def file_text(name: str, description: str, body: str) -> str:
    title = f"# {name}: {description}" if description else f"# {name}:"
    return f"{title}\n{body.strip(chr(10))}\n"


def create(directory: Path, name: str, body: str = "", description: str = "") -> Path:
    """A new snippet file of one's own. An existing one is kept as it is."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{file_stem(name)}.py"
    if not path.exists():
        documents.write_file(path, file_text(name.strip(), description, body or NEW_BODY))
    return path


def own_copy(snippet: Snippet, directory: Path) -> Path:
    """The file to edit: the snippet's own, or a copy of a built-in one in
    `directory`, which replaces the built-in one from then on."""
    directory = Path(directory)
    if snippet.path is not None and snippet.path.parent.resolve() == directory.resolve():
        return snippet.path
    return create(directory, snippet.name, snippet.body, snippet.description)


def fuzzy(query: str, text: str) -> int | None:
    """Score of `query` against `text` (lower is better), None if no match.

    All characters must appear in order; a substring beats scattered letters,
    an earlier match beats a later one.
    """
    query, text = query.lower().replace(" ", ""), text.lower()
    if not query:
        return 0
    at = text.find(query)
    if at >= 0:
        return at
    pos, spread = -1, 0
    for char in query:
        nxt = text.find(char, pos + 1)
        if nxt < 0:
            return None
        spread += nxt - pos - 1
        pos = nxt
    return 100 + spread


def search(query: str, entries: list[tuple[str, object]]) -> list[tuple[str, object]]:
    """Entries (label, value) matching the query, best first, order kept on ties."""
    scored = [(fuzzy(query, label), i, (label, value)) for i, (label, value) in enumerate(entries)]
    return [entry for score, _, entry in sorted(s for s in scored if s[0] is not None)]
