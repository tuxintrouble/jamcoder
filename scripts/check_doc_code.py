"""Run the python examples of Markdown files in Renardo and report what fails.

Run it with the Python of Renardo's venv, without SuperCollider (no sound):

    ~/.local/share/pipx/venvs/renardo/bin/python scripts/check_doc_code.py docs/tutorial.md

Every ```python block is run in the order of the file, all in one namespace,
like a reader who plays the chapter from top to bottom. A block after a line
`<!-- no-check -->` is left out (examples that are wrong on purpose). After
each block the clock runs for a moment, so that errors a player only makes
when it plays are found too.
"""

from __future__ import annotations

import contextlib
import io
import re
import sys
import time
import traceback
from pathlib import Path

BLOCK = re.compile(r"^```python\n(.*?)^```", re.S | re.M)
SKIP = "<!-- no-check -->"
NOISE = ("SuperCollider", "SynthDefManagement", "FoxDot quark")
WAIT = 0.25  # seconds the clock runs after a block


def blocks(text: str) -> list[tuple[int, str]]:
    """(line number, code) of every block that is to be run."""
    found = []
    for match in BLOCK.finditer(text):
        before = text[: match.start()].rstrip().splitlines()
        if before and before[-1].strip() == SKIP:
            continue
        found.append((text.count("\n", 0, match.start()) + 2, match.group(1)))
    return found


def trouble(output: str) -> list[str]:
    """The lines of a block's output that say something went wrong."""
    lines = [line for line in output.splitlines() if not any(word in line for word in NOISE)]
    return [line for line in lines if "Error" in line or "Traceback" in line]


def check(path: Path, namespace: dict) -> int:
    failed = 0
    for line, code in blocks(path.read_text(encoding="utf-8")):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            try:
                exec(compile(code, f"{path}:{line}", "exec"), namespace)  # noqa: S102
            except Exception:
                traceback.print_exc()
            time.sleep(WAIT)
        problems = trouble(output.getvalue())
        if problems:
            failed += 1
            print(f"{path}:{line}\n  " + "\n  ".join(problems[-3:]))
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        namespace["Clock"].clear()
        time.sleep(WAIT)
    return failed


def main(paths: list[str]) -> int:
    quiet = io.StringIO()
    with contextlib.redirect_stdout(quiet), contextlib.redirect_stderr(quiet):
        exec("from renardo_lib.runtime import *", {})  # noqa: S102 - starts Renardo
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
        from jamcoder_agent.runtime import RenardoRuntime

        # Renardo's namespace with what JamCoder adds: once, Controller, jcmix …
        namespace = RenardoRuntime().namespace
        # and the synths it loads at each start: their names, there is no server
        from renardo_lib.SynthDefManagement.SimpleSynthDefs import LiveSynthDef

        for synth in (Path(sys.path[0]) / "jamcoder" / "synth_files").glob("*.scd"):
            namespace[synth.stem] = LiveSynthDef(synth.stem)
    total = failed = 0
    for name in paths:
        path = Path(name)
        count = len(blocks(path.read_text(encoding="utf-8")))
        bad = check(path, namespace)
        total, failed = total + count, failed + bad
        print(f"{path}: {count} blocks, {bad} failed")
    print(f"{total} blocks, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
