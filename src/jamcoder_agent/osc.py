"""Just enough OSC to ask scsynth for its load (stdlib only).

scsynth answers `/status` with `/status.reply`: an unused int, the numbers of
UGens, synths, groups and SynthDefs, average and peak CPU in percent, and the
nominal and actual sample rate.
"""

from __future__ import annotations

import socket
import struct
from typing import Any


def _pad(data: bytes) -> bytes:
    return data + b"\0" * (4 - len(data) % 4)


STATUS_REQUEST = _pad(b"/status") + _pad(b",")


def _string(data: bytes, pos: int) -> tuple[str, int]:
    end = data.index(b"\0", pos)
    return data[pos:end].decode("ascii", "replace"), end + 4 - (end - pos) % 4


def parse_status_reply(data: bytes) -> dict[str, Any] | None:
    """The load figures of a `/status.reply` packet, or None if it is not one."""
    try:
        address, pos = _string(data, 0)
        tags, pos = _string(data, pos)
        if address != "/status.reply" or not tags.startswith(",iiiiiff"):
            return None
        _, ugens, synths, groups, defs, avg, peak = struct.unpack_from(">iiiiiff", data, pos)
    except (ValueError, struct.error):
        return None
    return {
        "ugens": ugens,
        "synths": synths,
        "groups": groups,
        "synthdefs": defs,
        "avg_cpu": round(avg, 1),
        "peak_cpu": round(peak, 1),
    }


def query_status(host: str, port: int, timeout: float = 0.3) -> dict[str, Any] | None:
    """Ask scsynth once. None if it does not answer (e.g. not running)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(timeout)
            # connected: without a server the answer is "refused" at once,
            # not a wait for the whole timeout
            sock.connect((host, int(port)))
            sock.send(STATUS_REQUEST)
            data = sock.recv(1024)
    except OSError:
        return None
    return parse_status_reply(data)


def _osc_value(value: Any) -> str:
    if isinstance(value, float):
        return f"{value:.4g}"
    if isinstance(value, bytes):
        return f"<{len(value)} bytes>"
    return str(value)


def describe_osc(message: Any, depth: int = 0) -> list[str]:
    """One line per OSC message, bundles unpacked: "/s_new pluck 1001 0 1 freq 261.6"."""
    parts = message.values() if callable(getattr(message, "values", None)) else []
    if hasattr(message, "timetag"):  # a bundle: its values are messages (or bundles)
        if depth > 4:
            return []
        return [line for part in parts for line in describe_osc(part, depth + 1)]
    address = str(getattr(message, "address", "?"))
    return [" ".join([address, *(_osc_value(v) for v in parts)])]
