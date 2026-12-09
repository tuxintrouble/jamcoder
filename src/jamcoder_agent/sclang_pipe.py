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

WORTH_SHOWING = ("ERROR", "FAILURE", "WARNING", "Exception")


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
    try:
        for raw in iter(stream.readline, b""):
            line = raw.decode("utf-8", "replace").rstrip()
            if any(word in line for word in WORTH_SHOWING):
                say(f"[sclang] {line}")
    except Exception:  # noqa: S110  (sclang ended, or the pipe was closed)
        pass


def keep_draining(process: Any, say: Callable[[str], None] | None = None) -> int:
    """Read the process's stdout and stderr pipes for good; returns how many."""
    say = say or (lambda text: print(text, flush=True))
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
            target=_drain, args=(stream, say), name=f"ide-agent-sclang-{name}", daemon=True
        ).start()
        started += 1
    return started
