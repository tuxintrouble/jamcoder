"""The cheat sheet names only keys the app has: each one is in the manual's
key table, which a GUI test checks against the menus (audit D4)."""

import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
ARROWS = {"Up": "↑", "Down": "↓", "Left": "←", "Right": "→"}
KEY = re.compile(
    r"(?<![\w+])((?:(?:Ctrl|Alt|Shift)\+)*(?:F\d{1,2}|Enter|Space|Tab|PgUp|PgDn|Up|Down"
    r"|(?<=\+)[A-Z0-9.,/#]))(?![\w])"
)


def keys(text: str) -> set[str]:
    return {
        "+".join(ARROWS.get(part, part) for part in key.split("+"))
        for key in KEY.findall(text)
        if "+" in key or key.startswith("F")
    }


def test_every_key_of_the_cheat_sheet_is_in_the_manual():
    sheet = (ROOT / "src/jamcoder/learn/cheatsheet.py").read_text()
    table = (ROOT / "docs/manual.md").read_text().split("## 14. Keys at a glance", 1)[1]
    missing = sorted(k for k in keys(sheet) if f"`{k}`" not in table and f"`{k} " not in table)
    assert missing == []
