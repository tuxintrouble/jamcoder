"""What a synth costs the processor (no Tk): percent of one core while 16
of its notes sound, taken from the processor time scsynth needs to render
them offline (NRT: no sound card, a running server is left alone).

Renardo's and JamCoder's synths have theirs in synth_info.json
(scripts/measure_synth_load.py); one's own are measured by the synth check.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

from jamcoder_agent.oscmsg import message

from . import synth_check as check

VOICES = 16
SECONDS = 4.0
TIMEOUT = 60
STEPS = (5.0, 15.0)  # percent: from the first on medium, from the second heavy
WORDS = ("light", "medium", "heavy")
DRIVERS = (  # what makes a synth dear, as far as its code says it: for the tooltip
    ("GVerb", r"\bGVerb\b"),
    ("FreeVerb", r"\bFreeVerb2?\b"),
    ("FFT", r"\b(?:FFT|IFFT|PV_\w+|Convolution2?)\b"),
    ("PitchShift", r"\bPitchShift\b"),
    ("Klank", r"\b(?:Dyn)?Klan[kg]\b"),
    ("grains", r"\b(?:GrainBuf|GrainSin|GrainFM|GrainIn|TGrains|Warp1)\b"),
    ("delays", r"\b(?:Buf)?(?:Comb|Allpass)[NLC]\b"),
)
_COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)


def score(defs: Path, name: str | None) -> bytes:
    """16 notes at once, each with its pitch on a bus of its own; None: none."""
    entries = []
    if name is not None:
        load = message("/d_load", str(defs / f"{name}.scsyndef"))
        entries.append(check.bundle(load, *check.tables(name), at=0.0))
        notes = []
        for i in range(VOICES):
            freq = 65.41 * 2 ** (i * 4 / 12)  # C2 up, four semitones apart
            notes.append(message("/c_set", i, freq))
            notes.append(message("/s_new", name, 1000 + i, 0, 0, "bus", i, "sus", SECONDS,
                                 "amp", 0.1, "freq", freq))  # fmt: skip
        entries.append(check.bundle(*notes, at=0.01))
    entries.append(check.bundle(message("/c_set", 99, 0.0), at=SECONDS))
    return b"".join(len(b).to_bytes(4, "big") + b for b in entries)


def cpu_seconds(scsynth: str, defs: Path, name: str | None) -> float | None:
    """The processor time of one render, the least of three; None if it
    failed, or where the system does not tell it (Windows)."""
    if not hasattr(os, "wait4"):
        return None
    commands = defs / "load.osc"
    commands.write_bytes(score(defs, name))
    times = []
    for _ in range(3):
        try:
            process = subprocess.Popen(
                [scsynth, "-N", str(commands), "_", os.devnull, str(check.RATE), "WAV",
                 "float", "-o", "2", "-i", "0"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, preexec_fn=_child,
            )  # fmt: skip
        except OSError:
            return None
        _pid, status, used = os.wait4(process.pid, 0)
        process.returncode = os.waitstatus_to_exitcode(status)
        if process.returncode != 0:
            return None
        times.append(used.ru_utime + used.ru_stime)
    return min(times)


def _child() -> None:
    import signal

    check._low()
    signal.alarm(TIMEOUT)  # a render that hangs ends


def measure(scsynth: str, defs: Path, names: list[str]) -> dict[str, float | None]:
    """The load of these synths, whose defs lie in `defs`; one after the other."""
    empty = cpu_seconds(scsynth, defs, None) if names else None
    found: dict[str, float | None] = {}
    for name in names:
        used = cpu_seconds(scsynth, defs, name) if empty is not None else None
        found[name] = None if used is None else round(max(0.0, used - empty) / SECONDS * 100, 1)
    return found


# --- shown ---------------------------------------------------------------------------------


def step(load: float) -> int:
    """0 light, 1 medium, 2 heavy."""
    return sum(load >= limit for limit in STEPS)


def dots(load: float | None) -> str:
    """`●●○`; "" if it is not known."""
    return "" if load is None else "●" * (step(load) + 1) + "○" * (2 - step(load))


def drivers(code: str) -> list[str]:
    code = _COMMENT.sub("", code)
    return [name for name, pattern in DRIVERS if re.search(pattern, code)]


def about(load: float | None, path: str = "") -> str:
    """The tooltip's line: `load: heavy (FreeVerb, delays)`."""
    if load is None:
        return ""
    try:
        code = Path(path).read_text(encoding="utf-8", errors="replace") if path else ""
    except OSError:
        code = ""
    by = drivers(code) if step(load) else []
    return f"load: {WORDS[step(load)]}" + (f" ({', '.join(by)})" if by else "")
