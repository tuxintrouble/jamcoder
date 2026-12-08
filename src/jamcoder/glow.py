"""Soft, see-through bars for the note band, drawn with Pillow (no Tk).

A Tk canvas has neither blur nor transparency, but it lays a photo image
with an alpha channel over whatever is below it (the background picture).
So every bar becomes a small RGBA image: the bar itself, a blurred copy of
it behind as the glow, and all of it at the wanted opacity. Bars of the same
colour, size and look are drawn once and kept.
"""

from __future__ import annotations

from collections import OrderedDict

CACHE_SIZE = 400  # bar images kept; a set uses a handful of lengths per player


def pillow():
    """(Image, ImageDraw, ImageFilter) if Pillow is installed, else None."""
    try:
        from PIL import Image, ImageDraw, ImageFilter
    except ImportError:
        return None
    return Image, ImageDraw, ImageFilter


def margin(thick: int, glow: int) -> int:
    """Room around the bar for its glow, in pixels."""
    return int(thick * glow / 100 * 2.5) + 1


def bar_image(colour: str, length: int, thick: int, glow: int, opacity: int, vertical: bool):
    """A bar `length` x `thick` pixels with round ends, with `margin()` room all
    round; glow 0..100, opacity 10..100. None without Pillow."""
    modules = pillow()
    if modules is None:
        return None
    image_module, draw_module, filter_module = modules
    room = margin(thick, glow)
    size = (max(1, length) + 2 * room, thick + 2 * room)
    rgb = tuple(int(colour[i : i + 2], 16) for i in (1, 3, 5))
    bar = image_module.new("RGBA", size, (*rgb, 0))
    draw_module.Draw(bar).rounded_rectangle(
        (room, room, room + max(1, length), room + thick), radius=thick // 2, fill=(*rgb, 255)
    )
    if glow > 0:
        halo = bar.filter(filter_module.GaussianBlur(room / 2))
        halo.putalpha(halo.getchannel("A").point(lambda a: min(255, int(a * 1.6))))
        bar = image_module.alpha_composite(halo, bar)
    if opacity < 100:
        bar.putalpha(bar.getchannel("A").point(lambda a: a * opacity // 100))
    return bar.transpose(image_module.Transpose.ROTATE_90) if vertical else bar


class BarImages:
    """Bar images by look, the least used dropped first. `convert` turns a
    Pillow image into what the canvas needs (ImageTk.PhotoImage)."""

    def __init__(self, convert, size: int = CACHE_SIZE) -> None:
        self.convert = convert
        self.size = size
        self._kept: OrderedDict[tuple, object] = OrderedDict()

    def get(self, colour: str, length: int, thick: int, glow: int, opacity: int, vertical: bool):
        key = (colour, length, thick, glow, opacity, vertical)
        image = self._kept.get(key)
        if image is None:
            picture = bar_image(colour, length, thick, glow, opacity, vertical)
            if picture is None:
                return None
            image = self._kept[key] = self.convert(picture)
            while len(self._kept) > self.size:
                self._kept.popitem(last=False)
        else:
            self._kept.move_to_end(key)
        return image

    def clear(self) -> None:
        self._kept.clear()
