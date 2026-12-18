"""Rounded, smoothed corners for ttk widgets (buttons, fields, check boxes).

Tk's canvas draws without anti-aliasing on Linux, so a rounded corner drawn
there has steps. Here a small picture of a rounded box is worked out pixel by
pixel, 4 × 4 samples each, in the theme's colours; ttk stretches it as a
"9-slice": the corners stay, the edges and the middle grow. Pictures cannot
be see-through in Tk, so the corners are mixed with the colour behind
(`outside`, mostly the panel).

`pixels` is plain arithmetic (tested without Tk); `install` makes the ttk
elements and layouts.
"""

from __future__ import annotations

import itertools

from . import theme as _theme
from .theme import blend

RADIUS = 4  # px of a corner
SIZE = 2 * RADIUS + 6  # the picture; the middle stretches
SAMPLES = 4  # per pixel and side


def _inside(x: float, y: float, left: float, top: float, right: float, bottom: float,
            radius: float) -> bool:  # fmt: skip
    if not (left <= x <= right and top <= y <= bottom):
        return False
    dx = max(left + radius - x, 0.0, x - (right - radius))
    dy = max(top + radius - y, 0.0, y - (bottom - radius))
    return dx * dx + dy * dy <= radius * radius


def _mix(parts: list[tuple[str, float]]) -> str:
    """Colours weighted by their shares (which add up to 1)."""
    rgb = [0.0, 0.0, 0.0]
    for colour, share in parts:
        for k, at in enumerate((1, 3, 5)):
            rgb[k] += int(colour[at : at + 2], 16) * share
    return "#" + "".join(f"{min(255, round(v)):02x}" for v in rgb)


def pixels(
    size: int, radius: float, fill: str, border: str, outside: str, line: float = 1.0
) -> list[list[str]]:
    """Rows of "#rrggbb": a rounded box `size` square with a `line` px wide
    border, on `outside`."""
    offsets = [(i + 0.5) / SAMPLES for i in range(SAMPLES)]
    total = SAMPLES * SAMPLES
    inner_radius = max(radius - line, 0.0)
    rows = []
    for py in range(size):
        row = []
        for px in range(size):
            outer = inner = 0
            for ox, oy in itertools.product(offsets, offsets):
                x, y = px + ox, py + oy
                if _inside(x, y, 0, 0, size, size, radius):
                    outer += 1
                    if _inside(x, y, line, line, size - line, size - line, inner_radius):
                        inner += 1
            shares = [(outside, 1 - outer / total), (border, (outer - inner) / total),
                      (fill, inner / total)]  # fmt: skip
            row.append(_mix(shares))
        rows.append(row)
    return rows


def check_mark(rows: list[list[str]], ink: str) -> None:
    """A tick drawn into `rows` (a check box's picture), smoothed."""
    size = len(rows)
    a = (size * 0.27, size * 0.52)
    b = (size * 0.43, size * 0.68)
    c = (size * 0.74, size * 0.33)
    half = max(1.0, size / 12)
    offsets = [(i + 0.5) / SAMPLES for i in range(SAMPLES)]
    for py, px in itertools.product(range(size), range(size)):
        hits = sum(
            min(_to_segment(px + ox, py + oy, a, b), _to_segment(px + ox, py + oy, b, c)) <= half
            for ox, oy in itertools.product(offsets, offsets)
        )
        if hits:
            rows[py][px] = blend(rows[py][px], ink, hits / (SAMPLES * SAMPLES))


def _to_segment(x, y, a, b) -> float:
    (ax, ay), (bx, by) = a, b
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
    return ((x - ax - t * dx) ** 2 + (y - ay - t * dy) ** 2) ** 0.5


# --- Tk ----------------------------------------------------------------------------

_made = itertools.count(1)


def _image(root, rows):
    import tkinter as tk

    image = tk.PhotoImage(master=root, width=len(rows[0]), height=len(rows))
    image.put(" ".join("{" + " ".join(row) + "}" for row in rows))
    return image


def install(style, root, theme: dict, prefix: str = "") -> list:
    """Rounded buttons, fields and check boxes for the styles `prefix` + T…;
    returns the pictures, which must be kept (Tk drops a picture no one holds)."""
    panel, bg, fg = theme["panel"], theme["bg"], theme["fg"]
    raised = blend(panel, fg, 0.12)
    rim = blend(panel, fg, 0.38)
    knob, select, flash = theme["knob"], theme["select"], theme["flash"]
    kept: list = []
    n = next(_made)

    size, radius = _theme.px(SIZE), _theme.px(RADIUS)

    def picture(fill, border, outside=panel, tick=None):
        rows = pixels(size, radius, fill, border, outside, max(1.0, _theme.px(1)))
        if tick:
            check_mark(rows, tick)
        image = _image(root, rows)
        kept.append(image)
        return image

    def element(name, normal, states, border=radius + 1):
        style.element_create(name, "image", normal, *states, border=border, sticky="nsew")

    # buttons: a face and a rim; lit rim under the mouse, flash when pressed
    for kind, face, hot in (("", raised, select), ("Accent.", select, blend(select, fg, 0.15))):
        name = f"jc{n}{kind}Button.border"
        element(name, picture(face, rim if not kind else select), [
            ("pressed", picture(flash, flash)),
            ("active", picture(hot, knob)),
            ("disabled", picture(blend(panel, fg, 0.05), blend(panel, fg, 0.2))),
        ])  # fmt: skip
        style.layout(f"{prefix}{kind}TButton", [(name, {"sticky": "nswe", "children": [
            ("Button.padding", {"sticky": "nswe", "children": [
                ("Button.label", {"sticky": "nswe"})]})]})])  # fmt: skip
    # fields: the editor's background, the rim lit while typing
    field = f"jc{n}Field.field"
    edge = theme["scroll"]
    element(field, picture(bg, edge), [("focus", picture(bg, knob))])
    style.layout(f"{prefix}TEntry", [(field, {"sticky": "nswe", "children": [
        ("Entry.padding", {"sticky": "nswe", "children": [
            ("Entry.textarea", {"sticky": "nswe"})]})]})])  # fmt: skip
    for kind, arrows in (
        ("TCombobox", [("Combobox.downarrow", {"side": "right", "sticky": "ns"})]),
        ("TSpinbox", [("Spinbox.uparrow", {"side": "top", "sticky": "e"}),
                      ("Spinbox.downarrow", {"side": "bottom", "sticky": "e"})]),
    ):  # fmt: skip
        part = kind[1:]
        style.layout(f"{prefix}{kind}", [(field, {"sticky": "nswe", "children": [
            *[(name, {**opts}) for name, opts in arrows],
            (f"{part}.padding", {"sticky": "nswe", "children": [
                (f"{part}.textarea", {"sticky": "nswe"})]})]})])  # fmt: skip
    # the arrows inside the field: on its colour, no box of their own
    for kind in ("TCombobox", "TSpinbox"):
        plain = {k: bg for k in ("background", "bordercolor", "lightcolor", "darkcolor")}
        style.configure(prefix + kind, **plain)
        style.map(prefix + kind, background=[("active", bg)], arrowcolor=[("active", knob)])
    # check boxes: a rounded square, filled with the knob colour and a tick when on
    box = f"jc{n}Check.indicator"
    on = picture(knob, knob, tick=panel)
    style.element_create(
        box,
        "image",
        picture(bg, edge),
        ("selected", on),
        ("active", picture(bg, rim)),
        sticky="w",
        width=size + _theme.px(7),
    )  # fmt: skip: room before the label
    style.layout(f"{prefix}TCheckbutton", [("Checkbutton.padding", {"sticky": "nswe", "children": [
        (box, {"side": "left", "sticky": ""}),
        ("Checkbutton.label", {"side": "left", "sticky": "nswe"})]})])  # fmt: skip
    return kept
