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


def _order(path: Path) -> tuple:
    """9_… before 10_…, then by name."""
    number = path.stem.split("_", 1)[0]
    return (0, int(number), path.stem) if number.isdigit() else (1, 0, path.stem)


def guide(synth: str) -> Path | None:
    """The guide of one of JamCoder's synths: how it is built, to play through."""
    path = DIR / "synths" / f"{synth}.py"
    return path if path.is_file() else None


def files(kind: str, extra: Path | None = None) -> list[tuple[str, Path]]:
    """[(title, path)] for "tutorials", "examples" or "synths", plus the user's own
    from `extra` (a folder with the same sub-folders)."""
    found = []
    for base in (DIR, extra):
        if base is not None:
            found += sorted((Path(base) / kind).glob("*.py"), key=_order)
    return [(title(path), path) for path in found]
