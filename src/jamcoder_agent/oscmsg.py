"""OSC messages to and from scsynth, by hand (stdlib only)."""

from __future__ import annotations

import math
import struct
from typing import Any


def _pad(data: bytes) -> bytes:
    return data + b"\0" * (4 - len(data) % 4)


def message(address: str, *args: Any) -> bytes:
    """An OSC message with int, float, string and blob (bytes) arguments."""
    tags, data = ",", b""
    for arg in args:
        if isinstance(arg, bool) or not isinstance(arg, (int, float, str, bytes)):
            raise TypeError(f"no OSC type for {arg!r}")
        if isinstance(arg, bytes):
            size = struct.pack(">i", len(arg))
            tags, data = tags + "b", data + size + arg + b"\0" * (-len(arg) % 4)
        elif isinstance(arg, int):
            tags, data = tags + "i", data + struct.pack(">i", arg)
        elif isinstance(arg, float):
            tags, data = tags + "f", data + struct.pack(">f", arg)
        else:
            tags, data = tags + "s", data + _pad(arg.encode())
    return _pad(address.encode()) + _pad(tags.encode()) + data


def typed(address: str, tags: str, args: list[Any]) -> bytes:
    """A message again from what a decoder gave, keeping its types (an int
    that should be a float stays one)."""
    values = []
    for tag, arg in zip(tags.lstrip(","), args, strict=False):
        values.append(float(arg) if tag == "f" else int(arg) if tag == "i" else arg)
    return message(address, *values)


NTP_OFFSET = 2208988800  # seconds from 1900 (OSC time) to 1970 (time.time())


def time_tag(at: float) -> bytes:
    """The OSC time tag of the wall time `at`; 0: at once."""
    if at <= 0:
        return struct.pack(">Q", 1)
    fraction, seconds = math.modf(at)
    return struct.pack(">LL", int(seconds) + NTP_OFFSET, int(fraction * 2**32))


def bundle(*messages: bytes, at: float = 0.0) -> bytes:
    """An OSC bundle to be played at the wall time `at` (`time.time()`),
    or at once."""
    out = _pad(b"#bundle") + time_tag(at)
    for item in messages:
        out += struct.pack(">i", len(item)) + item
    return out


def parse(data: bytes) -> tuple[str, list[Any]] | None:
    """Address and arguments of an OSC message (i, f, s), or None."""
    try:
        end = data.index(b"\0")
        address = data[:end].decode("ascii")
        pos = end + 4 - end % 4
        end = data.index(b"\0", pos)
        tags = data[pos:end].decode("ascii")
        pos = end + 4 - (end - pos) % 4
        args: list[Any] = []
        for tag in tags[1:]:
            if tag in "if":
                args.append(struct.unpack_from(">i" if tag == "i" else ">f", data, pos)[0])
                pos += 4
            elif tag == "s":
                end = data.index(b"\0", pos)
                args.append(data[pos:end].decode("utf-8", "replace"))
                pos = end + 4 - (end - pos) % 4
            else:
                return None
    except (ValueError, struct.error, UnicodeDecodeError):
        return None
    return address, args
