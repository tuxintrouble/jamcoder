"""System and scsynth load for the status line.

A small thread asks psutil once a second and posts `monitor` events; the
text is put together in `monitor_text` (no Tk, unit-tested).
"""

from __future__ import annotations

import threading

CPU_WARN, RAM_WARN, SERVER_WARN = 85.0, 90.0, 80.0
INTERVAL_SECONDS = 1.0
SERVER_NAMES = ("scsynth", "supernova")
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


class Monitor:
    def __init__(self, post) -> None:
        self.post = post
        self._stop = threading.Event()
        self._server = None
        self._since_scan = SCAN_EVERY  # look at the first reading

    def start(self) -> None:
        threading.Thread(target=self._run, name="monitor", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def sample(self, psutil) -> dict:
        """One measurement. `sc_cpu` is the scsynth process, if one runs."""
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
                    self._server = next(
                        (
                            p
                            for p in psutil.process_iter(["name"])
                            if p.info["name"] in SERVER_NAMES
                        ),
                        None,
                    )
                if self._server is not None:
                    self._server.cpu_percent(interval=None)  # the first call only primes
            elif self._server is not None:
                sample["sc_cpu"] = self._server.cpu_percent(interval=None)
        except psutil.Error:
            self._server = None
        return sample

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
