"""How the launcher's pads look on screen (the launcher view and the
mixer use it): colours mixed with the background, a pad's state as fill
and text colour, the blink rate."""

from __future__ import annotations

from . import track_colours

BLINK_MS = 250
PAD_CHARS = 9

# the launcher's colour names (launcher.COLOURS) on screen
COLOURS = track_colours.PALETTE
DEFAULT_COLOUR = "green"


def mix(colour: str, back: str, amount: float) -> str:
    """`amount` of `colour` over `back`, both #rrggbb."""
    a = [int(colour[i : i + 2], 16) for i in (1, 3, 5)]
    b = [int(back[i : i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(
        f"{round(x * amount + y * (1 - amount)):02x}" for x, y in zip(a, b, strict=True)
    )


def pad_look(state: str, colour: str, back: str, error: str, phase: bool) -> tuple[str, str]:
    """(background, text colour) of a pad, as on the device: its colour lit
    while it plays, at 75 % while only some of its players play, half bright
    when it just sits there, blinking while it waits for the bar or stops.
    `phase`: the blink's half."""
    tint = COLOURS.get(colour) or COLOURS[DEFAULT_COLOUR]
    if state == "error":
        return error, "#000000"
    if state == "playing":
        return tint, "#000000"
    if state == "partly":
        return mix(tint, back, 0.75), "#000000"
    if state == "starting":
        return (tint if phase else mix(tint, back, 0.25)), "#000000"
    if state == "stopping":
        return (mix(tint, back, 0.55) if phase else back), "#000000"
    if state == "clip":
        return mix(tint, back, 0.45), "#000000"
    return back, "#606060"
