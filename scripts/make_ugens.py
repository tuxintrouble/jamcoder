"""Writes the UGens SuperCollider knows, with their arguments, for the
editor's .scd completion: src/jamcoder/backends/supercollider/ugens.json.

    python3 scripts/make_ugens.py [path/to/sclang]

Needs sclang (no server). UGens of the sc3-plugins are marked "plugin".
"""

from __future__ import annotations

import ast
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

OUT = Path(__file__).parents[1] / "src/jamcoder/backends/supercollider/ugens.json"
EXTRA = "Env, EnvGen, Pan2, Splay, Mix, SynthDef, Line, XLine, Linen"

CODE = """
var out = List.new, fmt = {{ |m|
    if(m.isNil) {{ nil }} {{
        [m.argNames.asArray.drop(1).collect(_.asString),
         m.prototypeFrame.asArray.drop(1).collect {{ |v| v.asCompileString }}]
    }}
}};
var classes = (UGen.allSubclasses ++ [{extra}]).asSet.asArray.sort {{ |a, b| a.name < b.name }};
classes.do {{ |c|
    var meta = c.class;
    out.add([c.name.asString,
        fmt.(meta.findRespondingMethodFor(\\ar)), fmt.(meta.findRespondingMethodFor(\\kr)),
        fmt.(meta.findRespondingMethodFor(\\ir)), fmt.(meta.findMethod(\\new)),
        c.filenameSymbol.asString.containsi("sc3plugins").asString]);
}};
File.use("{path}", "w", {{ |f| out.do {{ |row| f.write(row.asCompileString ++ "\\n") }} }});
"jamcoder: ugens %".format(out.size).postln;
0.exit;
"""


def parse(line: str) -> tuple[str, dict]:
    """One row as sclang writes it: [name, ar, kr, ir, new, plugin]."""
    row = ast.literal_eval(line.replace(" nil", " None").replace("nil,", "None,"))
    name, *methods, plugin = row
    entry: dict = {"plugin": plugin == "true"}
    for rate, method in zip(("ar", "kr", "ir", "new"), methods, strict=True):
        if method is not None:
            names, defaults = method
            defaults = [*defaults, *["nil"] * len(names)]  # a method with ...args has fewer
            entry[rate] = [[n, d] for n, d in zip(names, defaults, strict=False)]
    return name, entry


def main() -> int:
    sclang = sys.argv[1] if len(sys.argv) > 1 else shutil.which("sclang")
    if not sclang:
        print("no sclang", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory() as folder:
        rows, script = Path(folder) / "ugens.txt", Path(folder) / "ugens.scd"
        script.write_text(CODE.format(extra=EXTRA, path=rows.as_posix()))
        subprocess.run([sclang, str(script)], timeout=120, capture_output=True, check=False)
        found = dict(parse(line) for line in rows.read_text().splitlines() if line.strip())
    OUT.write_text(json.dumps(found, separators=(",", ":"), sort_keys=True) + "\n")
    print(f"{len(found)} UGens -> {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
