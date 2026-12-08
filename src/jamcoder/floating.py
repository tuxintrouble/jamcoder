"""The floating panels of the projection (no Tk): the background picture with
see-through, rounded areas drawn into it once, and the corner points Tk
needs for a rounded shape when there is no picture or no Pillow.

Drawn into the picture, a panel costs time only when the layout or the
window size changes; a see-through Tk image over the picture would be
mixed again whenever something moves beneath it.
"""

from __future__ import annotations


def rounded(box: tuple[int, int, int, int], radius: int) -> list[float]:
    """Points for `canvas.create_polygon(..., smooth=True)`: a rectangle
    with round corners (each corner point doubled keeps the sides straight)."""
    x, y, w, h = box
    r = max(0, min(radius, w // 2, h // 2))
    x1, y1 = x + w, y + h
    return [
        x + r, y, x + r, y, x1 - r, y, x1 - r, y, x1, y, x1, y + r, x1, y + r,
        x1, y1 - r, x1, y1 - r, x1, y1, x1 - r, y1, x1 - r, y1, x + r, y1, x + r, y1,
        x, y1, x, y1 - r, x, y1 - r, x, y + r, x, y + r, x, y,
    ]  # fmt: skip


def _rgb(colour: str) -> tuple[int, int, int]:
    return tuple(int(colour[i : i + 2], 16) for i in (1, 3, 5))


def stipple(opacity: int) -> str:
    """A Tk dot pattern that covers about as much as `opacity` per cent."""
    for limit, name in ((20, "gray12"), (40, "gray25"), (65, "gray50")):
        if opacity < limit:
            return name
    return "gray75"


def compose(
    picture,
    size: tuple[int, int],
    boxes,
    look,
    panel: str,
    background: str,
    tint: int | None = None,
):
    """The picture filling `size` (cut to fit), dimmed by `look.image_dim`, and
    a panel per box: the picture behind it blurred by `look.panel_blur`,
    tinted with `panel` by `tint` per cent (default `look.panel_opacity`),
    with round corners."""
    tint = look.panel_opacity if tint is None else tint
    from PIL import Image, ImageDraw, ImageFilter, ImageOps

    out = ImageOps.fit(picture, size, Image.Resampling.LANCZOS).convert("RGB")
    if look.image_dim:
        out = Image.blend(out, Image.new("RGB", size, _rgb(background)), look.image_dim / 100)
    for x, y, w, h in boxes:
        if w < 2 or h < 2:
            continue
        region = out.crop((x, y, x + w, y + h))
        if not look.panel_blur and not tint:
            continue  # nothing to change there
        if look.panel_blur:
            region = region.filter(ImageFilter.GaussianBlur(look.panel_blur))
        if tint:
            region = Image.blend(region, Image.new("RGB", (w, h), _rgb(panel)), tint / 100)
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            (0, 0, w - 1, h - 1), radius=min(look.panel_radius, w // 2, h // 2), fill=255
        )
        out.paste(region, (x, y), mask)
    return out
