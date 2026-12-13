"""Make the projection's default wallpaper (needs Pillow and DejaVu Sans Bold).

    .venv/bin/python scripts/make_wallpaper.py

Writes into src/jamcoder/assets/:
- wallpaper_<name>.jpg  anthracite sandpaper with the JamCoder mark, one per
                        name in stage.WALLPAPERS
- wallpaper_logo.png    mark and name as on the splash, see-through: the
                        projection puts it into the top left corner of some
                        of them, whatever part of the paper the window cuts out
"""

from __future__ import annotations

import math
import random
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ASSETS = Path(__file__).resolve().parent.parent / "src" / "jamcoder" / "assets"
W, H = 1920, 1080
PAPER = (40, 42, 46)  # anthracite
LIGHT, MUTED, AMBER = (240, 240, 240), (154, 157, 166), (240, 160, 48)  # as in splash.py
FONT = "DejaVuSans-Bold.ttf"
FONT_REGULAR = "DejaVuSans.ttf"


def grain(seed: int = 1) -> Image.Image:
    """Grey noise around 128: fine grain, a coarser cloud, single grits."""
    random.seed(seed)
    fine = Image.effect_noise((W, H), 40).filter(ImageFilter.GaussianBlur(0.6))
    coarse = Image.effect_noise((W // 3, H // 3), 18).resize((W, H), Image.Resampling.BICUBIC)
    noise = ImageChops.blend(fine, coarse, 0.35)
    specks = Image.new("L", (W, H), 128)
    draw = ImageDraw.Draw(specks)
    for _ in range(int(W * H * 0.012)):
        x, y = random.randrange(W), random.randrange(H)
        r = random.choice((0.6, 1, 1, 1.5))
        draw.ellipse((x - r, y - r, x + r, y + r), fill=random.choice((190, 70, 160, 90)))
    specks = specks.filter(ImageFilter.GaussianBlur(0.5))
    return ImageChops.blend(noise, specks, 0.5)


def grainy(img: Image.Image, noise: Image.Image, amount: float = 0.45) -> Image.Image:
    up = noise.point(lambda v: int(max(0, v - 128) * amount))
    down = noise.point(lambda v: int(max(0, 128 - v) * amount))
    img = ImageChops.add(img, Image.merge("RGB", (up, up, up)))
    return ImageChops.subtract(img, Image.merge("RGB", (down, down, down)))


def vignette(img: Image.Image, strength: float = 0.45) -> Image.Image:
    mask = Image.radial_gradient("L").resize((W, H), Image.Resampling.BICUBIC)
    mask = mask.point(lambda v: int(min(255, v * strength * 1.2)))
    return Image.composite(Image.new("RGB", (W, H), (8, 8, 10)), img, mask)


def mark(size: int, brackets=(230, 230, 230), speaker=AMBER) -> Image.Image:
    """The mark of icon.svg (viewBox 130) without its tile, see-through."""
    big = size * 2  # drawn twice as large and shrunk: smooth edges
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    s = big / 130

    def at(x, y):
        return (x * s, y * s)

    def dot(point, width, colour):
        x, y = point
        draw.ellipse((x - width / 2, y - width / 2, x + width / 2, y + width / 2), fill=colour)

    w = int(7 * s)
    for points in (
        ()
        if brackets is None
        else (
            ((38, 34), (25, 34), (25, 96), (38, 96)),
            ((92, 34), (105, 34), (105, 96), (92, 96)),
        )
    ):
        draw.line([at(*p) for p in points], fill=brackets, width=w, joint="curve")
        dot(at(*points[0]), w, brackets)
        dot(at(*points[-1]), w, brackets)
    if speaker is None:
        return img.resize((size, size), Image.Resampling.LANCZOS)
    cone = [at(43, 58), at(53, 58), at(67, 46), at(67, 84), at(53, 72), at(43, 72)]
    draw.polygon(cone, fill=speaker, outline=speaker, width=int(4 * s))
    arc = []  # the quadratic curve M77 53 q9 12 0 24
    for i in range(31):
        t = i / 30
        x = (1 - t) ** 2 * 77 + 2 * (1 - t) * t * 86 + t * t * 77
        y = (1 - t) ** 2 * 53 + 2 * (1 - t) * t * 65 + t * t * 77
        arc.append(at(x, y))
    aw = int(5 * s)
    draw.line(arc, fill=speaker, width=aw, joint="curve")
    dot(arc[0], aw, speaker)
    dot(arc[-1], aw, speaker)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def pressed(img: Image.Image, shape: Image.Image, depth=5, light=40, dark=60) -> Image.Image:
    """`shape` pressed into the paper: a lit lower edge, a shaded upper one."""
    alpha = shape.getchannel("A").filter(ImageFilter.GaussianBlur(depth / 2))
    full = Image.new("L", (W, H), 0)
    full.paste(alpha, ((W - shape.width) // 2, (H - shape.height) // 2))
    shifted = ImageChops.offset(full, depth, depth)
    lit = ImageChops.subtract(shifted, full)
    shade = ImageChops.subtract(full, shifted)
    white, black = Image.new("RGB", (W, H), (255, 255, 255)), Image.new("RGB", (W, H), 0)
    img = Image.composite(white, img, lit.point(lambda v: v * light // 100))
    img = Image.composite(black, img, shade.point(lambda v: v * dark // 100))
    return Image.composite(black, img, full.point(lambda v: v * 10 // 255))


GREY = (230, 230, 230)


def paper() -> Image.Image:
    return vignette(Image.new("RGB", (W, H), PAPER))


def centred(img: Image.Image, layer: Image.Image, alpha: float = 1.0, dx: int = 0) -> None:
    if alpha < 1:
        layer = layer.copy()
        layer.putalpha(layer.getchannel("A").point(lambda v: int(v * alpha)))
    img.paste(layer, ((W - layer.width) // 2 + dx, (H - layer.height) // 2), layer)


def outline(size: int, width: float) -> Image.Image:
    """The mark as thin lines: drawn whole, minus itself shrunk inwards."""
    solid = mark(size, AMBER, AMBER).getchannel("A")
    inner = solid.filter(ImageFilter.MinFilter(int(width) * 2 + 1))
    lines = Image.new("RGBA", (size, size), AMBER)
    lines.putalpha(ImageChops.subtract(solid, inner))
    return lines


def wave(img: Image.Image, y0: float, amp: float = 60) -> None:
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    points = []
    for x in range(0, W + 4, 4):
        envelope = math.sin(math.pi * x / W) ** 1.5
        y = y0 + amp * envelope * (math.sin(x / 23) * 0.6 + math.sin(x / 61 + 1) * 0.4)
        points.append((x, y))
    ImageDraw.Draw(layer).line(points, fill=AMBER + (200,), width=3)
    glow = layer.filter(ImageFilter.GaussianBlur(10))
    img.paste(glow, (0, 0), glow)
    img.paste(layer, (0, 0), layer)


def pressed_paper() -> Image.Image:
    return pressed(paper(), mark(560, GREY, GREY))


def printed_paper() -> Image.Image:
    img = paper()
    centred(img, mark(520, (150, 150, 150), AMBER), 0.7)
    return img


def pressed_orange_paper() -> Image.Image:
    img = pressed(paper(), mark(560, GREY, None))
    speaker = mark(560, None, AMBER)
    centred(img, speaker.filter(ImageFilter.GaussianBlur(14)), 0.5)
    centred(img, speaker, 0.9)
    return img


def neon_paper() -> Image.Image:
    img = paper()
    lines = outline(600, 2.5)
    centred(img, lines.filter(ImageFilter.GaussianBlur(10)))
    centred(img, lines.filter(ImageFilter.GaussianBlur(4)), 0.8)
    centred(img, lines, 0.9)
    return img


def edge_paper() -> Image.Image:
    img = paper()
    big = mark(1500, (255, 255, 255), None)
    big.putalpha(big.getchannel("A").point(lambda v: v * 14 // 255))
    speaker = mark(1500, None, AMBER)
    speaker.putalpha(speaker.getchannel("A").point(lambda v: v * 40 // 255))
    for layer in (big, speaker):
        img.paste(layer, (W - 900, (H - 1500) // 2), layer)
    return img


def wave_paper() -> Image.Image:
    img = paper()
    wave(img, H * 0.62)
    small = mark(150, (200, 200, 200), AMBER)
    small.putalpha(small.getchannel("A").point(lambda v: int(v * 0.8)))
    img.paste(small, (W - 200, H - 190), small)
    return img


PAPERS = {  # the names are stage.WALLPAPERS
    "pressed": pressed_paper,
    "printed": printed_paper,
    "pressed orange": pressed_orange_paper,
    "neon": neon_paper,
    "edge": edge_paper,
    "wave": wave_paper,
}


def logo(scale: int = 2) -> Image.Image:
    """Mark, name and line as on the splash (splash.py), `scale` times its size."""
    s = scale
    title = ImageFont.truetype(FONT, 46 * s)
    sub = ImageFont.truetype(FONT_REGULAR, 17 * s)
    # the lockup of make_icon.py: a mark of 172, the brackets from the top
    # of the name (19 above its line, at 0.235 of the mark) to the foot of
    # the amber line, 38 between brackets (0.834 of the mark) and text
    width = 181 * s + int(max(title.getlength("JamCoder"), sub.getlength(SUBLINE))) + 8 * s
    img = Image.new("RGBA", (width, 172 * s), (0, 0, 0, 0))
    img.paste(m := mark(172 * s), (0, 0), m)
    draw = ImageDraw.Draw(img)
    draw.text((181 * s, 59 * s), "JamCoder", font=title, fill=LIGHT, anchor="lm")
    draw.text((178 * s, 103 * s), SUBLINE, font=sub, fill=MUTED, anchor="lm")
    draw.rectangle((178 * s, 127 * s, 178 * s + 44 * s, 131 * s), fill=AMBER)
    return img


SUBLINE = "live coding audio workstation"


def main() -> int:
    noise = grain()
    for name, make in PAPERS.items():
        path = ASSETS / f"wallpaper_{name.replace(' ', '_')}.jpg"
        grainy(make(), noise).save(path, quality=88, optimize=True)
        print(path, path.stat().st_size // 1024, "KiB")
    path = ASSETS / "wallpaper_logo.png"
    logo().save(path, optimize=True)
    print(path, path.stat().st_size // 1024, "KiB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
