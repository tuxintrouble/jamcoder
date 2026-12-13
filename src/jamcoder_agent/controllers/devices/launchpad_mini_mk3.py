"""Novation Launchpad Mini MK3 (experimental): a device file in Python, because it needs two
things numbers alone cannot say: a sysex that puts it in programmer mode,
and its own way of lighting the pads. Not yet tried on a device.

In programmer mode every pad and button has a fixed number: pads notes 11
(bottom left) … 88 (top right); the round buttons above CC 91 … 98; those on
the right CC 89, 79, … 19 from the top (19, the lowest, is shift).
"""

DEVICE = {
    "device": "Launchpad Mini MK3 (experimental)",
    "port": "LPMiniMK3 MIDI",  # the MIDI port, not the DAW port
    "about": "Pads launch, the buttons above stop a column, those on the right a row.",
    "columns": 8,
    "launcher": {
        "rows": 8,
        "pads": {"note": {"first": 81, "column": 1, "row": -10}},
        "stops": {"cc": {"first": 91, "count": 8}},
        "stops_at": "top",
        "scenes": {"cc": [89, 79, 69, 59, 49, 39, 29]},
        "shift": {"cc": 19},
        "page_buttons": {"1": "up", "2": "down", "3": "left", "4": "right"},
    },
}

# the palette's colours (velocity); colour + 2 is a darker shade of it
COLOURS = {
    "red": 5,
    "orange": 9,
    "yellow": 13,
    "lime": 17,
    "green": 21,
    "mint": 29,
    "cyan": 33,
    "sky": 41,
    "blue": 45,
    "purple": 49,
    "magenta": 53,
    "pink": 57,
    "white": 3,
}
LIT, FLASHING, PULSING = 0, 1, 2  # the MIDI channel says how it shines


def light(state, colour):
    """(velocity, channel) of a pad in this state, with the clip's colour."""
    tint = COLOURS.get(colour, COLOURS["green"])
    return {
        "playing": (tint, LIT),
        "partly": (tint, PULSING),
        "starting": (tint, FLASHING),
        "stopping": (COLOURS["red"], FLASHING),
        "error": (COLOURS["red"], LIT),
        "clip": (tint + 2, LIT),
    }.get(state, (0, LIT))


def start(device):
    """Once it is connected: programmer mode."""
    device.sysex(0x00, 0x20, 0x29, 0x02, 0x0D, 0x0E, 0x01)
