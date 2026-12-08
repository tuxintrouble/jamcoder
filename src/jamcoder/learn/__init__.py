"""Tutorials, example sets and the cheat sheet: plain Renardo files whose
blocks are cards to run one by one (no Tk, unit-tested).
"""

from __future__ import annotations

from pathlib import Path

DIR = Path(__file__).parent
CHEATSHEET = DIR / "cheatsheet.py"


def title(path: Path) -> str:
    """The first comment line of the file, else its name."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            first = f.readline().strip()
    except OSError:
        first = ""
    return first.lstrip("# ").strip() or path.stem


def files(kind: str, extra: Path | None = None) -> list[tuple[str, Path]]:
    """[(title, path)] for "tutorials" or "examples", plus the user's own
    from `extra` (a folder with the same sub-folders)."""
    found = []
    for base in (DIR, extra):
        if base is not None:
            found += sorted((Path(base) / kind).glob("*.py"))
    return [(title(path), path) for path in found]
