"""Draw the JamCoder icon (a speaker in square brackets) as PNG files.

Run with the project venv; needs Pillow:  .venv/bin/python scripts/make_icon.py
The PNGs in src/jamcoder/assets/ are checked in, the IDE only loads them.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ASSETS = Path(__file__).resolve().parent.parent / "src" / "jamcoder" / "assets"
SIZES = (16, 24, 32, 48, 64, 128, 256)
UNITS = 130  # the drawing is laid out on 130 x 130
BACK, LIGHT, AMBER = "#1e1f24", "#e6e6e6", "#f0a030"
OVERSAMPLE = 8

BRACKETS = (
    [(38, 34), (25, 34), (25, 96), (38, 96)],
    [(92, 34), (105, 34), (105, 96), (92, 96)],
)
SPEAKER = [(43, 58), (53, 58), (67, 46), (67, 84), (53, 72), (43, 72)]
WAVE = ((77, 53), (86, 65), (77, 77))  # quadratic curve: start, control, end


def curve(start, control, end, steps=24):
    points = []
    for i in range(steps + 1):
        t = i / steps
        points.append(
            tuple(
                (1 - t) ** 2 * a + 2 * (1 - t) * t * b + t**2 * c
                for a, b, c in zip(start, control, end, strict=True)
            )
        )
    return points


def draw(size: int, back: bool = True) -> Image.Image:
    big = size * OVERSAMPLE
    scale = big / UNITS
    # small sizes get heavier lines, or they vanish
    weight = 1.0 if size >= 48 else 1.35 if size >= 24 else 1.7
    image = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    pen = ImageDraw.Draw(image)

    def line(points, colour, width):
        points = [(x * scale, y * scale) for x, y in points]
        width = max(1, round(width * weight * scale))
        pen.line(points, fill=colour, width=width, joint="curve")
        for x, y in points:  # round ends and corners
            pen.ellipse((x - width / 2, y - width / 2, x + width / 2, y + width / 2), fill=colour)

    if back:
        pen.rounded_rectangle((0, 0, big - 1, big - 1), radius=28 * scale, fill=BACK)
    for bracket in BRACKETS:
        line(bracket, LIGHT, 7)
    pen.polygon([(x * scale, y * scale) for x, y in SPEAKER], fill=AMBER)
    line([*SPEAKER, SPEAKER[0]], AMBER, 4)
    line(curve(*WAVE), AMBER, 5)
    return image.resize((size, size), Image.Resampling.LANCZOS)


BANNER = Path(__file__).resolve().parent.parent / "docs" / "images" / "banner.png"
FONTS = Path("/usr/share/fonts/truetype/dejavu")


def banner(scale: int = 2) -> Image.Image:
    """Logo, name and one line, laid out like the splash screen (splash.py);
    for the top of the README."""
    width, height = 520 * scale, 220 * scale
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    pen = ImageDraw.Draw(image)
    pen.rounded_rectangle((0, 0, width - 1, height - 1), radius=26 * scale, fill="#000000")
    mark = draw(128 * scale, back=False)
    image.alpha_composite(mark, (32 * scale, (height - mark.height) // 2))
    title = ImageFont.truetype(str(FONTS / "DejaVuSans-Bold.ttf"), 46 * scale)
    line = ImageFont.truetype(str(FONTS / "DejaVuSans.ttf"), 17 * scale)
    left = 178 * scale
    pen.text((left, 84 * scale), "JamCoder", font=title, fill="#f0f0f0", anchor="lm")
    pen.text(
        (left + 3 * scale, 128 * scale),
        "live coding for Renardo",
        font=line,
        fill="#9a9da6",
        anchor="lm",
    )
    pen.rectangle((left + 3 * scale, 152 * scale, left + 47 * scale, 156 * scale), fill=AMBER)
    return image


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    if FONTS.exists():
        banner().save(BANNER)
        print(f"wrote {BANNER}")
    for size in SIZES:
        draw(size).save(ASSETS / f"icon_{size}.png")
    draw(256, back=False).save(ASSETS / "mark_256.png")  # for the splash screen
    print(f"wrote {len(SIZES) + 1} files to {ASSETS}")


if __name__ == "__main__":
    main()
