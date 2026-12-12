"""Akai APC mini mk2 for JamCoder's launcher (runs in the Renardo process).

    from apc_mini import ApcMini
    apc = ApcMini()

The 8 x 8 pads launch the clips of the IDE's launcher grid, the track
buttons below stop a column's player, the scene buttons on the right
launch a row, shift does the other thing. Faders 1-8 set the volume of the
column's player, fader 9 all of them. See launch_grid.py for how it works
and how to write such a class for another device.

The MIDI numbers are those of Akai's "APC mini mk2 Communication Protocol"
v1.0; not yet checked on a device.
"""

from __future__ import annotations

from .launch_grid import GridController, set_launch_hook  # noqa: F401 (the agent's hook)

PAD_NOTES = range(0x00, 0x40)  # note-on, channel 1; 0 = bottom left, row by row up
TRACK_NOTES = range(0x64, 0x6C)  # the 8 buttons below the pads
SCENE_NOTES = range(0x70, 0x78)  # the 8 buttons on the right, top first
SHIFT_NOTE = 0x7A
FADER_CCS = range(0x30, 0x39)  # faders 1-8, then 9 (master)


class ApcMini(GridController):
    device = "APC mini mk2"
    port = "APC mini mk2"  # ALSA adds "Control" and numbers
    columns = rows = 8
    tracks = scenes = 8
    faders = 9
    master = True
    role = "APC mini"
    free_name = "apf"
    # shift with the four right buttons below the pads (printed ▲ ▼ ◀ ▶):
    # another page of 8 rows or columns (order still to check on a device)
    page_buttons = {5: "up", 6: "down", 7: "left", 8: "right"}

    def pad(self, column, row):
        return ("note", PAD_NOTES.start + (self.rows - row) * self.columns + column - 1)

    def track(self, column):
        return ("note", TRACK_NOTES.start + column - 1)

    def scene(self, row):
        return ("note", SCENE_NOTES.start + row - 1)

    def fader(self, number):
        return ("cc", FADER_CCS.start + number - 1)

    def shift_button(self):
        return ("note", SHIFT_NOTE)
