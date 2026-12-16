"""Numbers for synths in a buffer of the server (stdlib only): the DX7
voices jc_fmsyn reads (`jamcoder/dx7.py`). The buffer number is fixed, the
synth's default: Renardo is told it is taken, so its samples go elsewhere.
A long table comes in parts (`offset`, `total`); one worker takes them in
the order they came, so the buffer is made before it is filled.
"""

from __future__ import annotations

import queue
import threading
from collections.abc import Callable
from typing import Any

from .oscmsg import message

CHUNK = 1000  # numbers in one /b_setn: well under a UDP packet
_jobs: queue.Queue = queue.Queue()
_worker: list[threading.Thread] = []


def load(server: Any, samples: Any, buf: int, values: list[float],
         done: Callable[[bool, str], None], offset: int = 0,
         total: int | None = None) -> None:  # fmt: skip
    """Put `values` at `offset` of buffer `buf`; at offset 0 the buffer is
    made anew for `total` numbers (all of them if not given). `done(ok,
    message)` from the worker thread."""
    _jobs.put((server, samples, int(buf), values, done, int(offset), total))
    if not _worker or not _worker[0].is_alive():
        _worker[:] = [threading.Thread(target=_work, name="tables", daemon=True)]
        _worker[0].start()


def _work() -> None:
    while True:
        try:
            job = _jobs.get(timeout=30)
        except queue.Empty:
            return
        try:
            _fill(*job)
        except Exception as exc:
            job[4](False, repr(exc))


def _fill(server, samples, buf, values, done, offset, total) -> None:
    from .bounce import Server, _about

    scsynth = Server(str(server.addr), int(server.port))
    try:
        if buf >= len(samples._buffers):
            done(False, f"buffer {buf}: the server has only {len(samples._buffers)}")
            return
        held = samples._buffers[buf]
        if held is not None and not getattr(held, "jamcoder_table", False):
            done(False, f"buffer {buf} holds a sample")
            return
        if offset == 0:
            samples._buffers[buf] = type("Table", (), {"jamcoder_table": True})()
            frames = max(1, int(total if total is not None else len(values)))
            answer = scsynth.ask(message("/b_alloc", buf, frames, 1), _about("/b_alloc"), 5.0)
            if answer[:1] != ["/done"]:
                said = " ".join(map(str, answer)) or "no answer"
                done(False, f"buffer {buf} not made ({said})")
                return
        for start in range(0, len(values), CHUNK):
            part = [float(v) for v in values[start : start + CHUNK]]
            scsynth.send(message("/b_setn", buf, offset + start, len(part), *part))
            if start // CHUNK % 20 == 19 and not scsynth.synced():  # let it keep up
                done(False, "the server does not answer")
                return
        if not scsynth.synced(5.0):
            done(False, "the server does not answer")
            return
        done(True, f"{offset + len(values)} numbers in buffer {buf}")
    finally:
        scsynth.close()
