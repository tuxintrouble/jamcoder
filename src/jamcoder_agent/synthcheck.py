"""Which SynthDefs the server is missing, and loading them again (stdlib only).

Renardo asks sclang to load about 140 SynthDef files at start, all at once
over UDP; some of those requests get lost, and those synths stay silent, in
patterns too (see renardo-internals.md). After the start the agent asks the
server for every file synth and lets Renardo load the missing ones again,
one after the other.

Asking makes no sound: a node of the synth on a private bus with amp 0 that
is freed in the same breath; a missing def answers `/fail … not found`.
"""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Callable, Iterable
from pathlib import Path

from . import sclang_pipe
from .oscmsg import bundle, message, parse
from .protocol import PROBE_LOUD, PROBE_QUIET

PROBE_NODE = 1_999_998  # far above the node ids Renardo uses
PRIVATE_BUS = 1000  # an audio and a control bus nothing reads
ANSWER_SECONDS = 0.5  # one synth's answer; scsynth answers in well under a millisecond
READY_SECONDS = 60.0  # how long to wait for the server after Renardo starts
READY_POLL_SECONDS = 1.0
# One at a time, each until the server has it: a row of requests at once
# overruns sclang, as at Renardo's start.
LOAD_SECONDS = 3.0  # sclang compiles, then the server has it
LOAD_POLL_SECONDS = 0.1
SETTLE_SECONDS = 2.0  # asked again after this while Renardo still loads
SETTLE_ROUNDS = 10
QUIET_AFTER_SECONDS = 2.0  # late lines of the last questions still stay out of the log


class Probe:
    """A UDP line to scsynth for questions; the answers come back to it."""

    def __init__(self, host: str, port: int, node: int = PROBE_NODE) -> None:
        """`node`: the id its silent synth takes; probes that may run at the
        same time need their own, or one finds a "duplicate node ID"."""
        self.node = int(node)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.connect((host, int(port)))
        self._sync = 7100

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass

    def _answers(self, sync_id: int) -> list[tuple[str, list]] | None:
        """What came back up to `/synced sync_id`; None without an answer."""
        out = []
        deadline = time.monotonic() + ANSWER_SECONDS
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                return None
            self.sock.settimeout(left)
            try:
                data = self.sock.recv(65536)
            except OSError:  # timeout, or no server on the port
                return None
            parsed = parse(data)
            if parsed is None:
                continue
            if parsed[0] == "/synced" and parsed[1][:1] == [sync_id]:
                return out
            out.append(parsed)

    def ready(self) -> bool:
        """The server answers."""
        self._sync += 1
        try:
            self.sock.send(message("/sync", self._sync))
        except OSError:
            return False
        return self._answers(self._sync) is not None

    def has(self, name: str) -> bool | None:
        """The server knows the SynthDef; None if it does not answer."""
        self._sync += 1
        try:
            # one bundle: its lines in the log stand together, between the
            # markers (the IDE leaves them out)
            self.sock.send(
                bundle(
                    message(PROBE_QUIET),
                    message("/s_new", name, self.node, 1, 0, "bus", PRIVATE_BUS, "amp", 0.0),
                    message(PROBE_LOUD),
                )
            )
            # quiet: a def sclang has not compiled yet made no node to free
            self.sock.send(bundle(message("/error", -1), message("/n_free", self.node)))
            self.sock.send(message("/sync", self._sync))
        except OSError:
            return None
        answers = self._answers(self._sync)
        if answers is None:
            return None
        return not any(
            address == "/fail" and args[:1] == ["/s_new"] and "not found" in str(args).lower()
            for address, args in answers
        )


def missing(probe: Probe, names: Iterable[str]) -> list[str] | None:
    """The names the server does not know; None if it stopped answering."""
    out = []
    for name in names:
        known = probe.has(name)
        if known is None:
            return None
        if not known:
            out.append(name)
    return out


def load_until(
    probe: Probe,
    names: Iterable[str],
    load: Callable[[], None],
    seconds: float = READY_SECONDS,
    again: float = LOAD_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> set[str]:
    """Load a file of JamCoder's defs (sclang compiles it) and ask the
    server for them until it has them all: a request sent while sclang or
    the server still start is lost, so it goes out again every `again`
    seconds. Returns the names the server has when done or out of time."""
    wanted, have = list(names), set()
    load()
    deadline, reload = clock() + seconds, clock() + again
    while True:
        for name in wanted:
            if name not in have and probe.has(name):
                have.add(name)
        if len(have) == len(wanted) or clock() >= deadline:
            return have
        if clock() >= reload:
            load()
            reload = clock() + again
        sleep(READY_POLL_SECONDS / 2)


def resolve_conflicts(text: str) -> str | None:
    """Some of Renardo's .scd files were shipped with git merge conflicts
    (<<<<<<< … ======= … >>>>>>>), which sclang cannot read. Keeps the second
    side (the later fix); None if there is no conflict."""
    if "\n=======" not in "\n" + text or "<<<<<<< " not in text:
        return None
    out, side = [], 0
    for line in text.splitlines(keepends=True):
        if line.startswith("<<<<<<< "):
            side = 1
        elif line.startswith("=======") and side == 1:
            side = 2
        elif line.startswith(">>>>>>> ") and side == 2:
            side = 0
        elif side != 1:
            out.append(line)
    return "".join(out)


def _settled(probe, names, running, sleep) -> list[str] | None:
    """What is missing once Renardo's own loading has come to rest: while
    the number still falls, sclang is still at it and asked again later."""
    lost = missing(probe, names)
    for _ in range(SETTLE_ROUNDS):
        if not lost or not running():
            return lost
        sleep(SETTLE_SECONDS)
        again = missing(probe, lost)
        if again is None or len(again) >= len(lost):
            return again
        lost = again
    return lost


def _report(found: int, mended: list[str], still: list[str], folder, log) -> None:
    if found:
        log(f"synthdefs: loaded {found} synths again that Renardo's start left out", "normal")
    if mended:
        log(
            f"synthdefs: mended a merge conflict in Renardo's {', '.join(mended)} "
            f"(copy in {folder})",
            "normal",
        )
    if still:
        log(
            f"synthdefs: still missing: {', '.join(still)} "
            "(a UGen the server lacks, e.g. sc3-plugins, or a broken .scd file)",
            "normal",
        )


def _wait_for(
    probe: Probe, name: str, sleep: Callable[[float], None], clock: Callable[[], float]
) -> bool:
    """Until the server has the def (sclang compiles it first)."""
    deadline = clock() + LOAD_SECONDS
    while True:
        if probe.has(name):
            return True
        if clock() >= deadline:
            return False
        sleep(LOAD_POLL_SECONDS)


def repair(
    probe: Probe,
    synths: dict[str, tuple[Callable[[], object], str]],
    log: Callable[[str, str], None],
    running: Callable[[], bool] = lambda: True,
    sleep: Callable[[float], None] = time.sleep,
    load_file: Callable[[str], None] | None = None,
    folder: Path | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> list[str] | None:
    """Wait for the server, load every missing synth again, one at a time
    (`synths`: name -> (its load function, its .scd file)), mend the files
    with merge conflicts (a copy in `folder`, loaded with `load_file`), and
    say what is still missing. Returns that list, or None if the server
    never answered."""
    sclang_pipe.QUIET_NAMES.update(synths)
    try:
        return _repair(probe, synths, log, running, sleep, load_file, folder, clock)
    finally:
        names = set(synths)
        timer = threading.Timer(
            QUIET_AFTER_SECONDS, lambda: sclang_pipe.QUIET_NAMES.difference_update(names)
        )
        timer.daemon = True
        timer.start()


def _repair(probe, synths, log, running, sleep, load_file, folder, clock) -> list[str] | None:
    waited = 0.0
    while not probe.ready():
        if not running() or waited >= READY_SECONDS:
            return None
        sleep(READY_POLL_SECONDS)
        waited += READY_POLL_SECONDS
    lost = _settled(probe, sorted(synths), running, sleep)
    if not lost:
        return lost
    still, mended = [], []
    for name in lost:
        if not running():
            return None
        load, path = synths[name]
        fixed = None
        if load_file is not None and folder is not None:
            try:
                fixed = resolve_conflicts(Path(path).read_text(encoding="utf-8"))
            except OSError:
                fixed = None
        if fixed is None:  # a sound file: Renardo's own way, sclang loads it
            try:
                load()
            except Exception as exc:
                log(f"synthdefs: {name} not loaded: {exc!r}", "verbose")
            if _wait_for(probe, name, sleep, clock):
                continue
        if fixed is not None:
            copy = folder / f"{name}.scd"
            copy.parent.mkdir(parents=True, exist_ok=True)
            copy.write_text(fixed, encoding="utf-8")
            load_file(str(copy))
            if _wait_for(probe, name, sleep, clock):
                mended.append(name)
                continue
        still.append(name)
    _report(len(lost) - len(still), mended, still, folder, log)
    return still
