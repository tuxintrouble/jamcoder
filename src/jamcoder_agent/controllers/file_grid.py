"""A grid controller from a device file's `launcher` part (device_files.py):
the same as a GridController subclass written in Python, without writing
one. Runs in the Renardo process; stdlib and launch_grid only.

    from file_grid import grid_class
    Grid = grid_class(spec)          # a class of its own per device
    pads = Grid()                    # finds its port, lights its pads

A Python device file can still bring `pad(column, row)`, `light(state,
colour)` and `start(device)`; they replace what the file's numbers say.
"""

from __future__ import annotations

from typing import Any

from .launch_grid import COLOURS, LIGHTS, GridController


class FileGrid(GridController):
    """What every device-file grid shares; `grid_class` fills in the rest."""

    spec: dict = {}

    def pad(self, column: int, row: int) -> tuple | None:
        pads = self.spec["launcher"]["pads"]
        if 1 <= row <= len(pads) and 1 <= column <= len(pads[row - 1]):
            return pads[row - 1][column - 1]
        return None

    def _one(self, key: str, number: int) -> tuple | None:
        found = self.spec["launcher"].get(key) or []
        if 1 <= number <= len(found):
            kind, value, _channel = found[number - 1]
            return (kind, value)
        return None

    def track(self, column: int) -> tuple | None:
        return self._one("stops", column)

    def scene(self, row: int) -> tuple | None:
        return self._one("scenes", row)

    def fader(self, number: int) -> tuple | None:
        return self._one("faders", number)

    def shift_button(self) -> tuple | None:
        shift = self.spec["launcher"].get("shift")
        return None if shift is None else (shift[0], shift[1])


def _lights(given: dict | None) -> dict:
    out = dict(LIGHTS)
    for state, value in (given or {}).items():
        if isinstance(value, (list, tuple)) and len(value) == 2:
            out[str(state)] = (int(value[0]), int(value[1]))
        elif isinstance(value, int):
            out[str(state)] = (value, 0)
    return out


def grid_class(spec: dict) -> type[FileGrid]:
    """A GridController class for this device file (its own, so that a
    second run of the line replaces the first device, as for the others)."""
    part = spec["launcher"]
    attrs: dict[str, Any] = {
        "spec": spec,
        "device": spec["device"],
        "port": spec["port"],
        "columns": spec["columns"],
        "rows": part["rows"],
        "tracks": len(part.get("stops") or []),
        "tracks_at": part["stops_at"],
        "scenes": len(part.get("scenes") or []),
        "faders": len(part.get("faders") or []),
        "master": part["master"],
        "free_name": part["free_name"],
        "pages": part["pages"],
        "channel": part.get("channel"),
        "soft_keys": dict(part.get("soft_keys") or {}),
        "stop_all": part.get("stop_all", 0),
        "device_keys": tuple(part.get("device_keys") or ()),
        "button_lights": bool(part.get("button_lights")),
        "mode_sysex": tuple(part.get("mode_sysex") or ()),
        "own_modes": dict(part.get("own_modes") or {}),
        "leave_modes": tuple(part.get("leave_modes") or ()),
        "page_buttons": dict(part["page_buttons"]),
        "mode_buttons": dict(part.get("mode_buttons") or {}),
        "lights": _lights(part.get("lights")),
        "colours": {**COLOURS, **(part.get("colours") or {})},
    }
    functions = spec.get("functions") or {}
    if "pad" in functions:
        attrs["pad"] = lambda self, column, row: functions["pad"](column, row)
    if "light" in functions:
        attrs["light"] = lambda self, state, colour="": functions["light"](state, colour)
    if "start" in functions:
        attrs["start_device"] = lambda self: functions["start"](self)
    name = "".join(c for c in spec["device"].title() if c.isalnum()) or "Device"
    return type(f"{name}Grid", (FileGrid,), attrs)
