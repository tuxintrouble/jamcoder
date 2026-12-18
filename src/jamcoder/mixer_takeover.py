"""A guest's hardware faders, sent to the host's mixer with soft takeover.

The faders of a guest's MIDI mixer move the guest's own (silent) mixer. What
moved goes to the host, but only once the fader has caught the host's value:
it came near it or went past it. Until then the host's value stays, and a
fader that stands elsewhere does not make it jump. A value the host gets
from elsewhere (its own fader, another guest) lets go of the fader again.
"""

from __future__ import annotations

CATCH = 0.03  # this near the host's value, a fader has it
SAME = 0.005  # the host's value is one that was sent
RECENT = 32  # values sent that may still be on their way back


def values(payload: dict | None) -> dict[tuple[str, str], float]:
    """{(strip name, kind): value} of a `mixer` event; the master as ("", "master")."""
    out: dict[tuple[str, str], float] = {}
    if not payload:
        return out
    for column in payload.get("columns") or []:
        name = str(column.get("name") or "")
        for kind in ("vol", "pan"):
            if name and isinstance(column.get(kind), int | float):
                out[(name, kind)] = float(column[kind])
    master = payload.get("master") or {}
    for kind, key in (("master", "level"), ("master_pan", "pan")):
        if isinstance(master.get(key), int | float):
            out[("", kind)] = float(master[key])
    return out


class Takeover:
    def __init__(self) -> None:
        self._sent: dict[tuple[str, str], list[float]] = {}  # caught: the values sent lately

    def moves(self, before: dict, now: dict, there: dict) -> list[tuple[str, str, float]]:
        """What of the own mixer moved from `before` to `now` and goes to the
        host, whose values are `there`: [(name, kind, value)]."""
        out = []
        for key, value in now.items():
            old = before.get(key)
            if old is None or abs(value - old) < 1e-9:
                continue
            host = there.get(key)
            if host is None:
                continue
            sent = self._sent.get(key) or []
            held = any(abs(host - s) <= SAME for s in sent)  # the network is slower than a hand
            caught = abs(value - host) <= CATCH or (old - host) * (value - host) <= 0
            if held or caught:
                self._sent[key] = [*sent[-RECENT + 1 :], value]
                out.append((key[0], key[1], value))
            else:
                self._sent.pop(key, None)  # the host's value came from elsewhere
        return out
