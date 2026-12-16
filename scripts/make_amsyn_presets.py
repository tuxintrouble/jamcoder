"""Make JamCoder's own presets of `jc_amsyn` from amsynth's factory banks
(/usr/share/amsynth/banks, amsynth installed), with the notice beside
them: src/jamcoder/preset_files/jc_amsyn.json and jc_amsyn.LICENSE.txt.

    .venv/bin/python scripts/make_amsyn_presets.py [banks folder]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from jamcoder import amsynth_import  # noqa: E402

OUT = ROOT / "src" / "jamcoder" / "preset_files"
NOTICE = """\
jc_amsyn.json: the sounds of amsynth's factory banks, as presets of jc_amsyn

amsynth, an analogue modelling synthesizer, is written by Nick Dowell and
others, https://github.com/amsynth/amsynth, and licensed under the GNU
General Public License, version 2 or later (GPL-2.0-or-later). Its sound
banks come with it under the same license; their sounds were made by many
people, named in the banks and in amsynth's AUTHORS file.

JamCoder (GPL-3.0-or-later) brings them converted to the parameters of its
own synth jc_amsyn ({banks} banks, {count} sounds; scripts/make_amsyn_presets.py).
They sound near amsynth, not the same. You may share and change them under
the GPL: https://www.gnu.org/licenses/
"""


def main() -> None:
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/usr/share/amsynth/banks")
    files = amsynth_import.banks([folder])
    if not files:
        sys.exit(f"no amsynth banks in {folder}")
    found = amsynth_import.presets(files)
    rows = (f"{json.dumps(k)}: {json.dumps(v, separators=(', ', ': '))}" for k, v in found.items())
    text = "{\n" + ",\n".join(rows) + "\n}\n"  # a preset a line
    (OUT / "jc_amsyn.json").write_text(text, encoding="utf-8")
    notice = NOTICE.format(banks=len(files), count=len(found))
    (OUT / "jc_amsyn.LICENSE.txt").write_text(notice, encoding="utf-8")
    print(f"{len(found)} presets from {len(files)} banks: {OUT / 'jc_amsyn.json'}")


if __name__ == "__main__":
    main()
