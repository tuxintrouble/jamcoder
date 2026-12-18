"""Measure what each synth costs and write it into synth_info.json:

    .venv/bin/python scripts/measure_synth_load.py [--dry] [synth ...]

How it is measured: src/jamcoder/synth_load.py. The numbers serve to compare
synths; another computer has others, in about the same order. Run nothing
else beside it (about 10 minutes for all).
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from jamcoder import synth_check, synth_load  # noqa: E402

INFO = ROOT / "src" / "jamcoder" / "backends" / "renardo" / "synth_info.json"
OWN = ROOT / "src" / "jamcoder" / "synth_files"
RENARDO = Path("~/.local/share/pipx/venvs/renardo/lib").expanduser()
SYNTHS = "python3*/site-packages/renardo_lib/SynthDefManagement/sclang_code/scsynth"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("synths", nargs="*")
    parser.add_argument("--dry", action="store_true", help="print only, write nothing")
    args = parser.parse_args()
    sclang, scsynth = shutil.which("sclang"), shutil.which("scsynth")
    if not sclang or not scsynth:
        sys.exit("needs sclang and scsynth")
    infos = json.loads(INFO.read_text(encoding="utf-8"))
    files = {p.stem: str(p) for d in (*RENARDO.glob(SYNTHS), OWN) for p in sorted(d.glob("*.scd"))}
    todo = {n: p for n, p in files.items() if n in (args.synths or infos)}
    with tempfile.TemporaryDirectory(prefix="jamcoder-load-") as folder:
        work = Path(folder)
        built = synth_check.build(sclang, todo, work)
        loads = synth_load.measure(scsynth, work, sorted(built))
    for name in sorted(todo):
        load = loads.get(name)
        print(f"{name:20} " + ("failed" if load is None else f"{load:6.1f} %"))
        if load is not None and name in infos:
            infos[name]["load"] = load
    if not args.dry:
        INFO.write_text(json.dumps(infos, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
