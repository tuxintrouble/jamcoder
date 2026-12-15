"""Keep Renardo's sclang from blocking on its own output (stdlib only).

`renardo --boot` starts sclang with stdout and stderr as pipes
(renardo/supercollider_mgt/sclang_instances_mgt.py) and reads them only
until "Welcome to". After that nobody reads: once about 64 KB of output have
piled up, sclang blocks on its next print and stops taking any request. At
the start that cuts the SynthDef loading short (everything after "spick" or
so stays silent), later every `Server.loadSynthDef`. The agent reads both
pipes for the rest of the session; errors and warnings go to the log.
"""

from __future__ import annotations

import gc
import sys
import threading
from collections.abc import Callable
from typing import Any

from .protocol import PROBE_LOUD, PROBE_QUIET

WORTH_SHOWING = ("ERROR", "FAILURE", "WARNING", "Exception")
# The agent's own questions to the server (synthcheck.py) are not news: while
# it asks, "SynthDef <name> not found" for these names and the line after it
# stay out of the log, and so does everything about its probe node.
QUIET_NAMES: set[str] = set()
QUIET_NODES = ("1999998",)
# Known and mended, not news either: Renardo's own loading of its .scd files
# with merge conflicts (synthcheck.resolve_conflicts mends them) fails with
# this error, once per file at most; and a deprecation in Renardo's own files.
CONFLICT_ERROR = "syntax error, unexpected BINOP"
PARSE_FAILED = "Command line parse failed"
DEPRECATED = "is deprecated and will be removed"
known_errors = [0]  # how many CONFLICT_ERRORs are still Renardo's own


def count_conflicts(folder: Any) -> int:
    """Renardo's .scd files with a merge conflict in `folder`."""
    from pathlib import Path

    count = 0
    try:
        for path in Path(folder).glob("*.scd"):
            try:
                if "<<<<<<<" in path.read_text(encoding="utf-8", errors="replace"):
                    count += 1
            except OSError:
                continue
    except OSError:
        return 0
    return count


def renardo_scd_folder() -> Any:
    """Where Renardo keeps its SynthDef files, or None outside Renardo."""
    module = sys.modules.get("renardo_lib")
    if module is None or not getattr(module, "__file__", None):
        return None
    from pathlib import Path

    return Path(module.__file__).parent / "SynthDefManagement" / "sclang_code" / "scsynth"


def is_known_line(line: str, after_hidden: bool) -> bool:
    """Renardo's own known errors: a conflict file's syntax error (and the
    line after it), a deprecation warning."""
    if DEPRECATED in line:
        return True
    if CONFLICT_ERROR in line and known_errors[0] > 0:
        known_errors[0] -= 1
        return True
    return after_hidden and PARSE_FAILED in line


def is_probe_line(line: str, after_hidden: bool) -> bool:
    """A line about the agent's own probing, not worth showing."""
    if any(f"Node {node} not found" in line for node in QUIET_NODES):
        return True
    if PROBE_QUIET in line or PROBE_LOUD in line:  # the markers around a question
        return True
    if "SynthDef " in line and line.rstrip().endswith(" not found") and "ERROR" in line:
        name = line.rstrip()[: -len(" not found")].rsplit(" ", 1)[-1]
        return name in QUIET_NAMES
    return after_hidden and "FAILURE IN SERVER /s_new SynthDef not found" in line


def find_process() -> Any:
    """Renardo's sclang Popen, or None (no --boot, or another start)."""
    if "renardo" not in sys.modules:  # not inside Renardo (tests, other backends)
        return None
    try:  # RenardoApp.launch() never returns in pipe mode: its `self` is on the stack
        for frame in sys._current_frames().values():
            while frame is not None:
                instance = getattr(frame.f_locals.get("self"), "sc_instance", None)
                process = getattr(instance, "sclang_process", None)
                if process is not None:
                    return process
                frame = frame.f_back
    except Exception:  # noqa: S110  (then the slower way below)
        pass
    try:
        import subprocess

        for obj in gc.get_objects():
            if isinstance(obj, subprocess.Popen) and "sclang" in str(obj.args):
                return obj
    except Exception:  # noqa: S110  (no sclang of Renardo's: nothing to read)
        pass
    return None


def _drain(stream: Any, say: Callable[[str], None]) -> None:
    hidden = False
    try:
        for raw in iter(stream.readline, b""):
            line = raw.decode("utf-8", "replace").rstrip()
            if not any(word in line for word in WORTH_SHOWING):
                continue
            hidden = is_probe_line(line, hidden) or is_known_line(line, hidden)
            if not hidden:
                say(f"[sclang] {line}")
    except Exception:  # noqa: S110  (sclang ended, or the pipe was closed)
        pass


def keep_draining(process: Any, say: Callable[[str], None] | None = None) -> int:
    """Read the process's stdout and stderr pipes for good; returns how many."""
    say = say or (lambda text: print(text, flush=True))
    folder = renardo_scd_folder()
    if folder is not None:
        known_errors[0] = count_conflicts(folder)
    started = 0
    for name in ("stdout", "stderr"):
        stream = getattr(process, name, None)
        if stream is None or getattr(stream, "_jamcoder_drained", False):
            continue
        try:
            stream._jamcoder_drained = True
        except AttributeError:
            pass  # a stream without attributes: drained twice at worst
        threading.Thread(
            target=_drain, args=(stream, say), name=f"caw-agent-sclang-{name}", daemon=True
        ).start()
        started += 1
    return started
