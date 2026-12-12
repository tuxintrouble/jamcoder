"""Novation Launchpads for JamCoder's launcher (runs in the Renardo process).
EXPERIMENTAL: written from Novation's programmer's references, not yet
tried on a device. If you own one, see "Pad controllers on real devices"
in the manual and tell us what works.

    from launchpad import LaunchpadX, LaunchpadMini
    lp = LaunchpadX()

The 8 x 8 pads launch the launcher's clips, the round buttons above stop a
column's player, those on the right launch a row; the lowest one on the
right is shift (stop instead of run again, mute instead of stop), so there
are seven scene buttons. No faders. The device runs in programmer mode
(sent when it connects), where every pad and button has a fixed number:

    pads      notes 11 (bottom left) … 88 (top right), row by row
    above     CC 91 … 98, from the left
    right     CC 89, 79, … 19, from the top

Lights: note-on (or CC for the buttons) with a colour of the palette as
velocity; channel 1 lit, 2 flashing, 3 pulsing (with the device's clock).
"""

from __future__ import annotations

from .launch_grid import GridController

STATIC, FLASH, PULSE = 0, 1, 2  # MIDI channels 1-3
DIM = 2  # in the palette, colour + 2 is a darker shade of it


class NovationLaunchpad(GridController):
    """What the Launchpads in programmer mode share; a model says its name,
    its port and the sysex id of its programmer mode."""

    device = "Launchpad (experimental)"
    port = "Launchpad"
    model_id = 0x0D  # the byte after 00 20 29 02 in its sysex
    columns = rows = 8
    tracks, tracks_at = 8, "top"
    scenes = 7  # the eighth button on the right is shift
    # the first four round buttons at the top are printed ▲ ▼ ◀ ▶: with shift,
    # another page of 8 rows or columns
    page_buttons = {1: "up", 2: "down", 3: "left", 4: "right"}

    def pad(self, column, row):
        return ("note", (9 - row) * 10 + column)

    def track(self, column):
        return ("cc", 90 + column)

    def scene(self, row):
        return ("cc", (9 - row) * 10 + 9)

    def shift_button(self):
        return ("cc", 19)

    def light(self, state, colour=""):
        """(velocity, channel): the clip's colour lit while it plays, pulsing
        while only some of its players play, flashing while it waits for the
        bar, a darker shade of it while it only sits there; red flashing
        while it stops."""
        tint = self.colours.get(colour, self.colours["green"])
        return {
            "playing": (tint, STATIC),
            "partly": (tint, PULSE),
            "starting": (tint, FLASH),
            "stopping": (self.colours["red"], FLASH),
            "error": (self.colours["red"], STATIC),
            "clip": (tint + DIM, STATIC),  # there, not playing: darker
        }.get(state, (0, STATIC))

    def start_device(self):
        self.sysex(0x00, 0x20, 0x29, 0x02, self.model_id, 0x0E, 0x01)  # programmer mode
        self._log("experimental: not yet tried on a device")


class LaunchpadX(NovationLaunchpad):
    device = "Launchpad X (experimental)"
    port = "LPX MIDI"  # the MIDI port, not the DAW port
    model_id = 0x0C


class LaunchpadMini(NovationLaunchpad):
    device = "Launchpad Mini MK3 (experimental)"
    port = "LPMiniMK3 MIDI"
    model_id = 0x0D
