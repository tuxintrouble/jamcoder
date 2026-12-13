"""Novation Launchpads: the launcher's pads (runs in the Renardo process).

EXPERIMENTAL: written from Novation's programmer's references, not yet tried
on a device. The devices are described in devices/launchpad_x.py and
devices/launchpad_mini_mk3.py; this module makes their classes from those
files, for code and tests.
"""

from __future__ import annotations

from pathlib import Path

from .device_files import load
from .file_grid import grid_class

_DEVICES = Path(__file__).resolve().parent / "devices"
LaunchpadX = grid_class(load(_DEVICES / "launchpad_x.py"))
LaunchpadMini = grid_class(load(_DEVICES / "launchpad_mini_mk3.py"))
