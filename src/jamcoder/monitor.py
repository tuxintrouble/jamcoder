"""System and scsynth load for the status line.

A small thread asks psutil once a second and posts `monitor` events; the
text is put together in `monitor_text` (no Tk, unit-tested).
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable

CPU_WARN, RAM_WARN, SERVER_WARN = 85.0, 90.0, 80.0
INTERVAL_SECONDS = 1.0
SERVER_NAMES = ("scsynth", "supernova")
LANGUAGE_NAME = "sclang"  # compiles the synths: SuperCollider too
SCAN_EVERY = 5  # without a sound server: look for one every so many readings
MAX_FAILURES = 10  # readings failing in a row before the monitor gives up


def monitor_text(system: dict | None, server: dict | None) -> tuple[str, bool]:
    """(text, overload) from the last `monitor` and `server` events.

    e.g. "CPU 12%  RAM 41%  sc 3% (peak 5%) 12 synths"
    """
    parts, overload = [], False
    if system:
        cpu, ram = system.get("cpu"), system.get("ram")
        if cpu is not None:
            parts.append(f"CPU {cpu:.0f}%")
            overload |= cpu >= CPU_WARN
        if ram is not None:
            parts.append(f"RAM {ram:.0f}%")
            overload |= ram >= RAM_WARN
    if server:
        avg, peak = server.get("avg_cpu", 0.0), server.get("peak_cpu", 0.0)
        parts.append(f"sc {avg:.0f}% (peak {peak:.0f}%) {server.get('synths', 0)} synths")
        overload |= peak >= SERVER_WARN
    elif system and system.get("sc_cpu") is not None:
        parts.append(f"sc {system['sc_cpu']:.0f}%")  # process load, scsynth itself is silent
    return "  ".join(parts), overload


def meters(system: dict | None, server: dict | None) -> list[tuple[str, float | None, bool]]:
    """The toolbar's bars: (name, percent or None, too high) for CPU, RAM
    and SC (scsynth's average load; too high by its peak)."""
    system = system or {}
    cpu, ram = system.get("cpu"), system.get("ram")
    if server:
        sc, sc_warn = server.get("avg_cpu", 0.0), server.get("peak_cpu", 0.0) >= SERVER_WARN
    else:
        sc = system.get("sc_cpu")
        sc_warn = False
    return [
        ("CPU", cpu, cpu is not None and cpu >= CPU_WARN),
        ("RAM", ram, ram is not None and ram >= RAM_WARN),
        ("SC", sc, sc_warn),
    ]


def cpu_shares(system: dict | None) -> str:
    """The CPU bar's tooltip: whose load it is, in parts of the whole computer
    as the bar shows it; "" without a reading."""
    system = system or {}
    cpu = system.get("cpu")
    if cpu is None:
        return ""
    ours = (system.get("shares") or {}).items()
    lines = [f"the whole computer {cpu:.0f}%", *(f"{name} {share:.0f}%" for name, share in ours)]
    if ours:
        lines.append(f"other programs {max(0.0, cpu - sum(share for _, share in ours)):.0f}%")
    return "\n".join(lines)


class _Brake:
    """On at the limit, off again after a calm while; a longer one each time
    it was let go too early, so that nothing goes on and off all the time."""

    CALM_SECONDS, MOST_SECONDS, SOON_SECONDS = 10.0, 300.0, 60.0

    def __init__(self, readings: int) -> None:
        self.on = False
        self.readings = readings  # so many high ones in a row
        self._high = 0
        self._wait = self.CALM_SECONDS
        self._calm_since: float | None = None
        self._let_go: float | None = None

    def hear(self, high: bool, calm: bool, now: float) -> None:
        if not self.on:
            self._high = self._high + 1 if high else 0
            if self._high >= self.readings:
                soon = self._let_go is not None and now - self._let_go < self.SOON_SECONDS
                self._wait = min(self.MOST_SECONDS, self._wait * 2) if soon else self.CALM_SECONDS
                self.on, self._high, self._calm_since = True, 0, None
        elif not calm:
            self._calm_since = None
        elif self._calm_since is None:
            self._calm_since = now
        elif now - self._calm_since >= self._wait:
            self.on, self._let_go = False, now


MEASURED = frozenset({"spectrum", "level", "scope"})  # visuals SuperCollider works for


class Relief:
    """The sound comes first: which visuals pause while it is at its limit.
    SuperCollider at its limit: what it measures for them. The whole
    computer: every picture, drawing takes time from the sound too."""

    SC_HIGH, SC_CALM = (70.0, SERVER_WARN), (55.0, 65.0)  # average, peak
    CPU_CALM = 70.0

    def __init__(self) -> None:
        self._server, self._computer = _Brake(1), _Brake(2)

    def server(self, status: dict, now: float) -> None:
        load = float(status.get("avg_cpu") or 0), float(status.get("peak_cpu") or 0)
        high = any(is_ >= most for is_, most in zip(load, self.SC_HIGH, strict=True))
        calm = all(is_ < most for is_, most in zip(load, self.SC_CALM, strict=True))
        self._server.hear(high, calm, now)

    def system(self, sample: dict, now: float) -> None:
        cpu = sample.get("cpu")
        if cpu is not None:
            self._computer.hear(cpu >= CPU_WARN, cpu < self.CPU_CALM, now)

    @property
    def paused(self) -> frozenset[str]:
        """Kinds of visuals.KINDS."""
        if self._computer.on:
            return MEASURED | {"punchcard", "keyboard"}
        return MEASURED if self._server.on else frozenset()

    @property
    def reason(self) -> str:
        """For the status line and the button's tooltip; "" while nothing pauses."""
        if self._computer.on:
            return "computer busy: visuals paused"
        return "SuperCollider busy: sound visuals paused" if self._server.on else ""


def _sum(*loads: float | None) -> float | None:
    found = [load for load in loads if load is not None]
    return sum(found) if found else None


class Monitor:
    def __init__(self, post, runtime: Callable[[], int | None] = lambda: None) -> None:
        """`runtime`: the process id of the language (Renardo), None: none runs."""
        self.post, self.runtime = post, runtime
        self._stop = threading.Event()
        self._server = self._language = None
        self._known: dict[int, object] = {}  # pid -> process, whose load was read before
        self._since_scan = SCAN_EVERY  # look at the first reading

    def start(self) -> None:
        threading.Thread(target=self._run, name="monitor", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def sample(self, psutil) -> dict:
        """One measurement. `sc_cpu` is the scsynth process, if one runs;
        `shares` who has how much of `cpu`."""
        sample = {
            "cpu": psutil.cpu_percent(interval=None),
            "ram": psutil.virtual_memory().percent,
            "sc_cpu": None,
        }
        try:
            if self._server is None or not self._server.is_running():
                self._server = None
                self._since_scan += 1
                if self._since_scan >= SCAN_EVERY:  # going through all processes costs
                    self._since_scan = 0
                    self._server = self._language = None
                    for p in psutil.process_iter(["name"]):
                        name = (p.info["name"] or "").removesuffix(".exe")
                        if name in SERVER_NAMES and self._server is None:
                            self._server = p
                        elif name == LANGUAGE_NAME and self._language is None:
                            self._language = p
                if self._server is not None:
                    self._server.cpu_percent(interval=None)  # the first call only primes
            elif self._server is not None:
                sample["sc_cpu"] = self._server.cpu_percent(interval=None)
        except psutil.Error:
            self._server = None
        language = self._language.pid if self._language is not None else None
        loads = {
            "JamCoder": self._load(psutil, os.getpid()),
            "Renardo": self._load(psutil, self.runtime()),
            "SuperCollider": _sum(sample["sc_cpu"], self._load(psutil, language)),
        }
        cores = psutil.cpu_count() or 1  # a process counts 100 for each core it fills
        sample["shares"] = {n: load / cores for n, load in loads.items() if load is not None}
        return sample

    def _load(self, psutil, pid: int | None) -> float | None:
        """Of one process, since the last reading; None the first time."""
        if pid is None:
            return None
        try:
            known = self._known.get(pid)
            if known is None or not known.is_running():
                self._known[pid] = known = psutil.Process(pid)
                known.cpu_percent(interval=None)
                return None
            return known.cpu_percent(interval=None)
        except psutil.Error:  # it has ended
            self._known.pop(pid, None)
            return None

    def _run(self) -> None:
        try:
            import psutil
        except ImportError:  # the IDE works without it
            return
        psutil.cpu_percent(interval=None)
        failures = 0
        while not self._stop.wait(INTERVAL_SECONDS):
            try:
                self.post("monitor", self.sample(psutil))
                failures = 0
            except Exception as exc:  # one bad reading must not end the display for good
                failures += 1
                if failures == 1:
                    self.post("log", {"text": f"caw: monitor: {exc!r}\n"})
                if failures >= MAX_FAILURES:
                    return
