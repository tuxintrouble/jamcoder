"""Akai APC mini mk2: the launcher's pads (runs in the Renardo process).

The device is described in devices/apc_mini_mk2.json; this module makes its
class from that file, for code and tests: `ApcMini()` finds the port, lights
the pads and mixes with its faders, as the role *Launcher* does.
"""

from __future__ import annotations

from pathlib import Path

from .device_files import load
from .file_grid import grid_class
from .launch_grid import set_launch_hook  # noqa: F401 (the agent's hook)

ApcMini = grid_class(load(Path(__file__).resolve().parent / "devices" / "apc_mini_mk2.json"))
