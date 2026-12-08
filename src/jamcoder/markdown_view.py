"""Markdown for a panel of the projection (no Tk): a small subset, enough for
notes to the audience: headings, paragraphs, lists, code, pictures, a rule;
**bold**, *italic* and `code` inside a line.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import NamedTuple

_INLINE = re.compile(r"(\*\*[^*]+\*\*|__[^_]+__|`[^`]+`|\*[^*\s][^*]*\*|_[^_\s][^_]*_)")
_IMAGE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)\s*\Z")
_ITEM = re.compile(r"(?:[-*+]|\d+[.)])\s+")


class Block(NamedTuple):
    kind: str  # "h1" "h2" "h3" "p" "li" "code" "image" "rule"
    runs: tuple = ()  # ((text, style), ...): style "" "b" "i" "code"
    path: str = ""  # an image's file


def runs(text: str) -> tuple:
    """A line's text in runs of one style."""
    out = []
    for part in _INLINE.split(text):
        if not part:
            continue
        if part[:2] in ("**", "__") and part[-2:] == part[:2] and len(part) > 4:
            out.append((part[2:-2], "b"))
        elif part[0] == "`" and part[-1] == "`" and len(part) > 2:
            out.append((part[1:-1], "code"))
        elif part[0] in "*_" and part[-1] == part[0] and len(part) > 2:
            out.append((part[1:-1], "i"))
        else:
            out.append((part, ""))
    return tuple(out)


def parse(text: str, folder: Path | None = None) -> list[Block]:
    """The blocks of a Markdown text; picture paths relative to `folder`."""
    blocks: list[Block] = []
    paragraph: list[str] = []
    in_code = False

    def flush() -> None:
        if paragraph:
            blocks.append(Block("p", runs(" ".join(paragraph))))
            paragraph.clear()

    for raw in text.splitlines():
        line = raw.rstrip()
        if line.lstrip().startswith("```"):
            flush()
            in_code = not in_code
            continue
        if in_code:
            blocks.append(Block("code", ((raw.rstrip("\n"), "code"),)))
            continue
        stripped = line.strip()
        if not stripped:
            flush()
            continue
        heading = re.match(r"(#{1,3})\s+(.*)", stripped)
        image = _IMAGE.match(stripped)
        item = _ITEM.match(stripped)
        if heading:
            flush()
            blocks.append(Block(f"h{len(heading.group(1))}", runs(heading.group(2))))
        elif image:
            flush()
            path = Path(image.group(2)).expanduser()
            if folder is not None and not path.is_absolute():
                path = folder / path
            blocks.append(Block("image", ((image.group(1), ""),), str(path)))
        elif re.fullmatch(r"(-{3,}|\*{3,}|_{3,})", stripped):
            flush()
            blocks.append(Block("rule"))
        elif item:
            flush()
            blocks.append(Block("li", runs(stripped[item.end() :])))
        else:
            paragraph.append(stripped)
    flush()
    return blocks


def words(block_runs: tuple) -> list[tuple[str, str]]:
    """The runs cut into words (each keeps the blank after it), for wrapping."""
    return [(word, style) for text, style in block_runs for word in re.findall(r"\S+\s*|\s+", text)]
