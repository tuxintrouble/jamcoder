"""The parameter tables of JamCoder's synths in the manual, made of
src/jamcoder/backends/renardo/synth_params.json:

    .venv/bin/python scripts/make_synth_docs.py

Each table stands between `<!-- params jc_drum -->` and `<!-- end -->`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PARAMS = ROOT / "src" / "jamcoder" / "backends" / "renardo" / "synth_params.json"
MANUAL = ROOT / "docs" / "manual.md"
_PLACE = re.compile(r"(<!-- params (\w+) -->\n).*?(<!-- end -->)", re.S)


def table(params: dict[str, dict]) -> str:
    rows = ["| Parameter | Default | Range | What it does |", "| --- | --- | --- | --- |"]
    group = ""
    for name, entry in params.items():
        if entry["group"] != group:
            group = entry["group"]
            rows.append(f"| **{group[0].upper() + group[1:]}** | | | |")
        lo, hi = entry["range"]
        unit = " Hz" if entry["type"] == "Hz" else ""
        rows.append(f"| `{name}` | {entry['default']} | {lo:g} … {hi:g}{unit} | {entry['doc']} |")
    return "\n".join(rows) + "\n"


def filled(text: str) -> str:
    docs = json.loads(PARAMS.read_text(encoding="utf-8"))
    return _PLACE.sub(lambda m: f"{m[1]}\n{table(docs[m[2]])}\n{m[3]}", text)


if __name__ == "__main__":
    MANUAL.write_text(filled(MANUAL.read_text(encoding="utf-8")), encoding="utf-8")
