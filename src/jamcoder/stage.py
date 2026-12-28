"""What the projection window shows (no Tk, unit-tested).

Private lines (a comment starting with `#!`, alone or behind code) never
reach the audience.
"""

from __future__ import annotations

import colorsys
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import NamedTuple

from . import camera
from .highlight import START, Token, tokenize_line

PRIVATE = "#!"
MODES = ("code", "picture")  # m in the projection: the picture alone, without code


TEXT_MODES = ("syntax", "mono", "cycle")
LONG_LINES = (
    "shrink",
    "cut",
    "fold",
)  # a line wider than its panel: smaller, cut, or on in the next row
PANEL_STYLES = ("smooth", "dots")  # dots: a dot pattern over the picture
AREA_KINDS = ("code", "empty", "log", "osc", "image", "markdown", "camera")  # what an area shows
# The layout of the projection is a nested list: a list puts its parts side by
# side, a list in it stacks its parts, and so on, turn about. Leaves are kinds.
LAYOUT_PRESETS = {
    "one": ("code",),
    "left | right": ("code", "empty"),
    "top / bottom": (("code", "empty"),),
    "two left, one right": (("code", "empty"), "empty"),
    "one left, two right": ("code", ("empty", "empty")),
    "two top, one bottom": ((("code", "empty"), "empty"),),
    "one top, two bottom": (("code", ("empty", "empty")),),
    "four": (("code", "empty"), ("empty", "empty")),
    "three side by side": ("code", "empty", "empty"),
    "three stacked": (("code", "empty", "empty"),),
    "one left, three right": ("code", ("empty", "empty", "empty")),
    "six": (("code", "empty"), ("empty", "empty"), ("empty", "empty")),
}
_COLOUR = re.compile(r"#[0-9a-fA-F]{6}\Z")


@dataclass(frozen=True)
class Look:
    """How the projection looks; kept in the settings under "projection"."""

    text: str = "syntax"  # syntax colours, one colour, or one colour that keeps changing
    text_colour: str = ""  # for "mono"; "" = the theme's text colour
    cycle_seconds: float = 12.0  # for "cycle": once round the colour wheel
    # background picture (PNG or GIF; with Pillow also JPEG and others);
    # "" = JamCoder's own wallpaper (on dark themes), NO_IMAGE = none
    image: str = ""
    opacity: int = 100  # of the whole window, per cent
    notes: bool = True  # light up what plays, as in the editor
    clock: bool = True  # tempo and bar in the corner
    cursor: bool = True  # the cursor's line and a caret, as in the editor
    follow_launch: bool = True  # show the block a pad (or a scene) starts
    follow_controls: bool = False  # show the line whose value a knob or fader moves
    note_colour: str = ""  # behind what plays; "" = the theme's
    font: str = ""  # family; "" = the editor's
    font_size: int = 0  # letter height in pixels; 0 = from the number of lines (+ -)
    long_lines: str = "shrink"  # LONG_LINES
    image_dim: int = 0  # per cent of the background colour laid over the picture
    panels: tuple = ("code",)  # the layout as nested tuples of kinds, see LAYOUT_PRESETS
    # the first column's share of the width, the first row's of the height,
    # in per cent; the other parts share the rest. 0: all parts the same
    split_across: int = 0
    split_down: int = 0
    area_markdown: str = ""  # the file a "markdown" area shows
    area_image: str = ""  # the picture an "image" area shows; a folder: a slide show
    area_fit: str = "cover"  # camera.FITS: fill the panel (cut, round corners) or whole
    # The areas float over the background picture as panels with round corners:
    panel_opacity: int = 60  # per cent of the panel colour over the picture
    panel_radius: int = 18  # corner radius in pixels
    panel_blur: int = 0  # frosted glass: the picture blurred behind the panel (Pillow)
    panel_style: str = "smooth"  # or "dots", see PANEL_STYLES
    # A camera or video (camera.py): the wallpaper when image is CAMERA, else in
    # the first "camera" area of the layout; never both
    camera_device: int = 0  # OpenCV's number of the camera
    camera_rotate: int = 0  # degrees clockwise, camera.ROTATIONS
    camera_mirror: bool = False
    camera_fit: str = "cover"  # camera.FITS
    camera_zoom: int = 100  # per cent
    camera_tint: str = ""  # "#rrggbb": in shades of this colour; "" = its own colours
    camera_dim: int = 0  # per cent towards black
    camera_fps: int = 15  # pictures a second at most: fewer spare the CPU
    camera_video: str = ""  # a video file in the camera's place; "" = the camera
    camera_loop: bool = True  # the video again from the start; else its last picture stays
    # Look.image "slides:<folder>": its pictures in turn, in time with the music
    logo: str = "top right"  # where our papers carry name and mark, LOGO_CORNERS
    logo_size: int = 12  # per cent of the window's height
    logo_front: bool = False  # over the panels, on every background
    slide_bars: int = 4  # a new picture every so many bars
    slide_fade: float = 1.0  # beats the change takes; 0 = a cut
    # per code area, in layout order: the name of the tab it shows; "" = the current one
    code_tabs: tuple[str, ...] = ()
    theme: str = ""  # a theme of its own (its name); "" = the editor's

    def as_dict(self) -> dict:
        return asdict(self)


def look_from(data) -> Look:
    """A Look from stored settings; anything odd falls back to the default."""
    data = data if isinstance(data, dict) else {}
    default = Look()

    def number(key: str, low: float, high: float) -> float:
        try:
            return max(low, min(high, float(data.get(key, getattr(default, key)))))
        except (TypeError, ValueError):
            return getattr(default, key)

    colour = str(data.get("text_colour") or "")
    note = str(data.get("note_colour") or "")
    panels = clean_layout(data.get("panels"))
    if isinstance(panels, str):  # one kind alone: a layout of one area
        panels = (panels,)
    if panels is None:  # settings of earlier versions
        panels = default.panels
        areas = [k if k in AREA_KINDS else "empty" for k in data.get("areas") or ()]
        areas = (areas + ["empty"] * 4)[:4]
        if data.get("layout") == "halves":
            panels = tuple(areas[:2])
        elif data.get("layout") == "quarters":
            panels = (tuple(areas[:2]), tuple(areas[2:]))
        elif data.get("log") in ("bottom", "right"):
            panels = ("code", "log")
    image = str(data.get("image") or "")
    if data.get("camera") == "wallpaper":  # settings of earlier versions
        image = CAMERA
    elif data.get("camera") == "off" and "camera" in leaves(panels):
        panels = with_kinds(panels, [k if k != "camera" else "empty" for k in leaves(panels)])
    return Look(
        theme=str(data.get("theme") or "").strip(),
        text=data.get("text") if data.get("text") in TEXT_MODES else default.text,
        text_colour=colour if _COLOUR.match(colour) else "",
        cycle_seconds=number("cycle_seconds", 1, 600),
        panels=panels,
        area_markdown=str(data.get("area_markdown") or ""),
        area_image=str(data.get("area_image") or ""),
        area_fit=fit if (fit := data.get("area_fit")) in camera.FITS else "cover",
        panel_opacity=int(number("panel_opacity", 0, 100)),
        panel_radius=int(number("panel_radius", 0, 60)),
        split_across=split_share(data.get("split_across")),
        split_down=split_share(data.get("split_down")),
        panel_blur=int(number("panel_blur", 0, 30)),
        panel_style=style if (style := data.get("panel_style")) in PANEL_STYLES else "smooth",
        image=image,
        image_dim=int(number("image_dim", 0, 95)),
        opacity=int(number("opacity", 20, 100)),
        notes=bool(data.get("notes", default.notes)),
        cursor=bool(data.get("cursor", default.cursor)),
        follow_launch=bool(data.get("follow_launch", default.follow_launch)),
        follow_controls=bool(data.get("follow_controls", default.follow_controls)),
        clock=bool(data.get("clock", default.clock)),
        note_colour=note if _COLOUR.match(note) else "",
        font=str(data.get("font") or "").strip(),
        font_size=int(number("font_size", 0, 400)),
        long_lines=data.get("long_lines") if data.get("long_lines") in LONG_LINES else "shrink",
        camera_device=int(number("camera_device", 0, 63)),
        camera_rotate=rotate
        if (rotate := _int(data.get("camera_rotate"))) in camera.ROTATIONS
        else 0,
        camera_mirror=bool(data.get("camera_mirror", False)),
        camera_fit=fit if (fit := data.get("camera_fit")) in camera.FITS else "cover",
        camera_zoom=int(number("camera_zoom", camera.ZOOM_MIN, camera.ZOOM_MAX)),
        camera_tint=tint if _COLOUR.match(tint := str(data.get("camera_tint") or "")) else "",
        camera_dim=int(number("camera_dim", 0, 95)),
        camera_fps=int(number("camera_fps", camera.FPS_MIN, camera.FPS_MAX)),
        camera_video=str(data.get("camera_video") or "").strip(),
        camera_loop=bool(data.get("camera_loop", True)),
        logo=data.get("logo") if data.get("logo") in LOGO_CORNERS else default.logo,
        slide_bars=int(number("slide_bars", 1, 64)),
        logo_size=int(number("logo_size", LOGO_SIZES[0], LOGO_SIZES[1])),
        logo_front=bool(data.get("logo_front", default.logo_front)),
        slide_fade=number("slide_fade", 0, 16),
        code_tabs=_names(data.get("code_tabs")),
    )


def _names(value) -> tuple[str, ...]:
    """Tab names per code area: strings, at most eight, no trailing "" ."""
    if not isinstance(value, (list, tuple)):
        return ()
    names = [str(v).strip() if isinstance(v, str) else "" for v in list(value)[:8]]
    while names and not names[-1]:
        names.pop()
    return tuple(names)


def _int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


NO_IMAGE = "none"  # Look.image: no picture, only the background colour
OURS = "jamcoder:"  # Look.image "jamcoder:neon": one of our own papers
WALLPAPERS = ("pressed", "printed", "pressed orange", "neon", "edge", "wave")
WITH_LOGO = ("pressed", "edge")  # name and mark go into a corner (Look.logo)
LOGO_CORNERS = ("top right", "top left", "bottom right", "bottom left", "none")
LOGO_SIZES = (4, 40)  # per cent of the height, smallest and largest


CAMERA = "camera:"  # Look.image: the camera or video is the wallpaper
SLIDES = "slides:"  # Look.image "slides:/a/folder": a slide show of its pictures
SLIDE_TYPES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp")
BAR_SECONDS_OFFLINE = 2.0  # without a clock: a bar at 120 bpm


def slide_files(folder: str) -> list[str]:
    """The pictures in `folder`, by name; [] if there is none or no folder."""
    try:
        files = [p for p in Path(folder).expanduser().iterdir() if p.is_file()]
    except OSError:
        return []
    return sorted(str(p) for p in files if p.suffix.lower() in SLIDE_TYPES)


def slide_index(bar: int, count: int, every: int) -> int:
    """Which picture shows in `bar` (1-based): the next one every `every` bars."""
    if count <= 0:
        return 0
    return (max(1, bar) - 1) // max(1, every) % count


def slide_bar(clock: dict, now: float) -> int:
    """The bar from Renardo's clock, or counted from the time without one."""
    bar = clock.get("bar") if isinstance(clock, dict) else None
    if isinstance(bar, int) and bar >= 1:
        return bar
    return int(now / BAR_SECONDS_OFFLINE) + 1


def fade_seconds(beats: float, bpm) -> float:
    try:
        bpm = float(bpm)
    except (TypeError, ValueError):
        bpm = 120.0
    return max(0.0, beats) * 60.0 / (bpm if bpm > 0 else 120.0)


def wallpaper_file(name: str) -> str:
    """The file of one of our papers in the assets (scripts/make_wallpaper.py)."""
    return f"wallpaper_{name.replace(' ', '_')}.jpg"


def background_picture(image: str, background: str, assets) -> tuple[str, bool]:
    """The picture to show, and whether our logo goes into its corner.

    "" is our first paper, but only on a dark theme: it is dark itself."""
    if image in (NO_IMAGE, CAMERA) or image.startswith(SLIDES):  # the projection picks
        return "", False
    if image and not image.startswith(OURS):
        return image, False
    name = image[len(OURS) :] if image else WALLPAPERS[0]
    if not image and not is_dark(background):
        return "", False
    name = name if name in WALLPAPERS else WALLPAPERS[0]
    return str(Path(assets) / wallpaper_file(name)), name in WITH_LOGO


def own_picture(image: str) -> str:
    """A Look.image that is a picture file of one's own, else ""."""
    if not image or image in (NO_IMAGE, CAMERA) or image.startswith((OURS, SLIDES)):
        return ""
    return image if Path(image).is_file() else ""


def camera_place(look) -> str:
    """Where the camera or video shows: "wallpaper", "panel" or "off"."""
    if look.image == CAMERA:
        return "wallpaper"
    return "panel" if "camera" in leaves(look.panels) else "off"


def is_dark(colour: str) -> bool:
    try:
        red, green, blue = (int(colour[i : i + 2], 16) for i in (1, 3, 5))
    except (ValueError, TypeError, IndexError):
        return True
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue < 110


def cycle_colour(now: float, seconds: float) -> str:
    """A bright colour that goes once round the colour wheel in `seconds`."""
    red, green, blue = colorsys.hsv_to_rgb((now / max(seconds, 0.001)) % 1.0, 0.55, 1.0)
    return f"#{round(red * 255):02x}{round(green * 255):02x}{round(blue * 255):02x}"


def text_colour(look: Look, plain: str, now: float) -> str | None:
    """The one colour of the text, or None for syntax colours."""
    if look.text == "mono":
        return look.text_colour or plain
    if look.text == "cycle":
        return cycle_colour(now, look.cycle_seconds)
    return None


def image_scale(image: tuple[int, int], window: tuple[int, int], limit: int = 8) -> tuple[int, int]:
    """(zoom, subsample) so that the picture covers the window.

    Tk can only scale by whole numbers, so this is the smallest fraction
    zoom/subsample (both up to `limit`) that still fills the window.
    """
    if min(*image, *window) <= 0:
        return 1, 1
    need = max(window[0] / image[0], window[1] / image[1])
    best = (limit, 1)
    for sub in range(1, limit + 1):
        for zoom in range(1, limit + 1):
            if zoom / sub >= need and zoom / sub < best[0] / best[1]:
                best = (zoom, sub)
    return best


def cued_lines(players, cued) -> frozenset[int]:
    """The lines of the players heard in the headphones only (`cued`: their
    names); the projection shows them dimmed: the hall does not hear them."""
    return frozenset(n for p in players if p.name in cued for n in range(p.line, p.end_line + 1))


CUE_DIM = 0.6  # how far a cued line fades towards the background


class PublicLine(NamedTuple):
    number: int  # line number in the editor, 1-based
    text: str
    tokens: list[Token]


def public_lines(text: str, synths=frozenset(), tokenize=None) -> list[PublicLine]:
    """All lines the audience may see, with their syntax tokens; `tokenize`:
    another language's (.scd), else Python's."""
    tokenize = tokenize or tokenize_line
    out = []
    state = START
    for number, line in enumerate(text.split("\n"), start=1):
        tokens, state = tokenize(line, state, synths)
        comment = tokens[-1] if tokens and tokens[-1].tag == "comment" else None
        if comment is not None and line[comment.start :].startswith(PRIVATE):
            continue
        out.append(PublicLine(number, line, tokens))
    return out


def window(lines: list[PublicLine], cursor_line: int, rows: int) -> tuple[list[PublicLine], int]:
    """`rows` lines around the cursor and the index of the cursor's row in them.

    The cursor's row is the nearest public line at or above the cursor.
    """
    if not lines or rows < 1:
        return [], 0
    current = 0
    for i, line in enumerate(lines):
        if line.number <= cursor_line:
            current = i
    first = max(0, min(current - rows // 2, len(lines) - rows))
    return lines[first : first + rows], current - first


def scrolled(
    lines: list[PublicLine], top: int, bottom: int, cursor: int | None, rows: int
) -> tuple[list[PublicLine], int]:
    """`rows` lines as the editor is scrolled: from its top line (`top`, 1-based;
    `bottom` its last visible line). The cursor, while it is in the editor's
    view, stays in the panel even if that shows fewer lines. Returns the lines
    and the cursor's row in them, -1 if it is not among them (scrolled away,
    or `cursor` None). Near the end the panel stays full."""
    if not lines or rows < 1:
        return [], -1
    first = next((i for i, line in enumerate(lines) if line.number >= top), len(lines) - 1)
    row = -1
    if cursor is not None and top <= cursor <= max(top, bottom):
        row = 0  # the nearest public line at or above the cursor
        for i, line in enumerate(lines):
            if line.number <= cursor:
                row = i
        if row >= first + rows:
            first = row - rows + 1
        first = min(first, row)
    first = max(0, min(first, len(lines) - rows))
    shown = lines[first : first + rows]
    return shown, (row - first if 0 <= row - first < len(shown) else -1)


class Person(NamedTuple):
    """Someone in a session, as the projection shows them."""

    key: int
    short: str  # the tag at the cursor
    colour: str
    cursor: tuple[int, int]  # (line, column)
    selection: tuple[tuple[int, int], tuple[int, int]] | None = None


def selected_columns(person: Person, line: int, length: int) -> tuple[int, int] | None:
    """The part of a line (start, end column) that `person` has selected."""
    return columns_in(person.selection, line, length)


def columns_in(selection, line: int, length: int) -> tuple[int, int] | None:
    """The part of a line (start, end column) inside a selection
    ((line, column), (line, column)), or None."""
    if selection is None:
        return None
    (first, start), (last, end) = selection
    if not first <= line <= last:
        return None
    start = start if line == first else 0
    end = end if line == last else length
    return (start, end) if end > start else None


class Pane(NamedTuple):
    """Rows of the projection that follow some people: `first` and `count`
    index the list `views` returns, `owners` are their keys."""

    first: int
    count: int
    owners: tuple


MAX_PANES = 4


def _row_of(lines: list[PublicLine], line: int) -> int:
    """The index of the nearest public line at or above `line`."""
    row = 0
    for i, public in enumerate(lines):
        if public.number <= line:
            row = i
    return row


def _groups(rows_at: list[tuple[int, object]], room: int) -> list[list[tuple[int, object]]]:
    """Focuses (row, key), in order, grouped so each group spans less than `room`."""
    groups: list[list[tuple[int, object]]] = []
    for row, key in sorted(rows_at, key=lambda f: f[0]):
        if groups and row - groups[-1][0][0] <= room - 2:
            groups[-1].append((row, key))
        else:
            groups.append([(row, key)])
    return groups


def views(
    lines: list[PublicLine], focuses: list[tuple[object, int]], rows: int
) -> tuple[list[PublicLine], int, list[Pane]]:
    """The lines to show for several people at once: (lines, the first
    focus's row in them, panes). One pane while everyone fits into `rows`
    lines; else the rows are shared out among up to MAX_PANES panes, each
    around a group of people that are close together. Panes never overlap,
    so every line is shown once. Without focuses: like `window` at line 1."""
    if not lines or rows < 1:
        return [], 0, []
    focuses = focuses or [(None, 1)]
    rows_at = [(_row_of(lines, line), key) for key, line in focuses]
    groups = _groups(rows_at, rows)
    count = 1
    while count < min(len(groups), MAX_PANES):
        count += 1
        groups = _groups(rows_at, rows // count)
        if len(groups) <= count:
            break
    while len(groups) > MAX_PANES:  # too many apart: the nearest ones share a pane
        gaps = [groups[i + 1][0][0] - groups[i][-1][0] for i in range(len(groups) - 1)]
        i = gaps.index(min(gaps))
        groups[i : i + 2] = [groups[i] + groups[i + 1]]
    if len(groups) == 1 or len(lines) <= rows:
        shown, current = window(lines, focuses[0][1], rows)
        keys = tuple(key for _, key in sorted(rows_at, key=lambda f: f[0]))
        return shown, current, [Pane(0, len(shown), keys)]
    shown: list[PublicLine] = []
    panes: list[Pane] = []
    end = 0  # the first line a pane may start at
    for i, group in enumerate(groups):
        size = rows // len(groups) + (1 if i < rows % len(groups) else 0)
        middle = (group[0][0] + group[-1][0]) // 2
        first = max(end, min(middle - size // 2, len(lines) - size))
        part = lines[first : first + size]
        panes.append(Pane(len(shown), len(part), tuple(key for _, key in group)))
        shown.extend(part)
        end = first + len(part)
    own = rows_at[0][0]
    current = next((i for i, line in enumerate(shown) if line is lines[own]), 0)
    return shown, current, panes


def dim_stipple(dim: int) -> str:
    """Without Pillow the picture is dimmed with a dot pattern in the background colour."""
    for limit, name in ((6, ""), (18, "gray12"), (37, "gray25"), (62, "gray50")):
        if dim < limit:
            return name
    return "gray75"


def rows_for(height: int, line_height: int) -> int:
    return max(1, height // max(1, line_height))


Box = tuple[int, int, int, int]  # left, top, width, height in pixels


class Area(NamedTuple):
    """One area of the projection: what it shows, where, and for whom."""

    kind: str  # one of AREA_KINDS
    box: Box
    owner: object = None  # in a session: whose code a "code" area follows


def clean_layout(value, depth: int = 0):
    """A layout from settings (nested lists of kinds) as nested tuples; an
    unknown kind becomes "empty"; None if it is no layout at all."""
    if isinstance(value, str):
        return value if value in AREA_KINDS else "empty"
    if not isinstance(value, (list, tuple)) or not value or depth > 4:
        return None
    parts = [clean_layout(part, depth + 1) for part in list(value)[:6]]
    parts = [part for part in parts if part is not None]
    return tuple(parts) if parts else None


def parse_layout(text: str):
    """ "[[code, log], osc]" as nested tuples; None if it does not parse."""
    import re as _re

    quoted = _re.sub(r"[A-Za-z_]+", lambda m: repr(m.group()), text.strip())
    try:
        import ast as _ast

        value = _ast.literal_eval(quoted)
    except (ValueError, SyntaxError):
        return None
    if isinstance(value, str):
        value = [value]
    return clean_layout(value)


def format_layout(layout) -> str:
    """The other way round: nested tuples as "[[code, log], osc]"."""
    if isinstance(layout, str):
        return layout
    return "[" + ", ".join(format_layout(part) for part in layout) + "]"


def leaves(layout) -> list[str]:
    """The kinds of a layout, in reading order (left to right, top down)."""
    if isinstance(layout, str):
        return [layout]
    return [kind for part in layout for kind in leaves(part)]


def with_kinds(layout, kinds: list[str]):
    """The same shape with its leaves set to `kinds`, in order."""
    queue = list(kinds)

    def fill(part):
        if isinstance(part, str):
            return queue.pop(0) if queue else "empty"
        return tuple(fill(p) for p in part)

    return fill(layout)


SPLIT_RANGE = (10, 90)  # a first part's share in per cent, smallest and largest


def split_share(value) -> int:
    """A stored share: 0 (even) or a per cent within SPLIT_RANGE."""
    try:
        share = round(float(value))
    except (TypeError, ValueError):
        return 0
    return 0 if share <= 0 else max(SPLIT_RANGE[0], min(SPLIT_RANGE[1], share))


def split_directions(layout) -> tuple[bool, bool]:
    """Whether a layout has parts side by side, and parts stacked."""
    found = [False, False]

    def walk(part, side_by_side: bool) -> None:
        if isinstance(part, str):
            return
        if len(part) > 1:
            found[0 if side_by_side else 1] = True
        for child in part:
            walk(child, not side_by_side)

    walk(layout, True)
    return found[0], found[1]


def shares(count: int, first: int) -> list[float]:
    """How `count` parts share a length: the first `first` per cent (0:
    all the same), the others the rest in equal parts."""
    if count < 2 or not first:
        return [1 / max(1, count)] * max(1, count)
    rest = (1 - first / 100) / (count - 1)
    return [first / 100] + [rest] * (count - 1)


def layout_boxes(
    layout, width: int, height: int, across: int = 0, down: int = 0
) -> list[tuple[str, Box]]:
    """(kind, box) of every leaf: a margin round the picture, a gap between
    the parts; side by side at the top level, stacked one level down, and so
    on, turn about. `across` / `down`: the first column's / row's share in
    per cent (0: even), at every split of that direction."""
    gap = max(8, round(min(width, height) * 0.03))
    out: list[tuple[str, Box]] = []

    def split(part, box: Box, side_by_side: bool) -> None:
        if isinstance(part, str):
            out.append((part, box))
            return
        x, y, w, h = box
        count = len(part)
        start, length = (x, w) if side_by_side else (y, h)
        free = length - gap * (count - 1)
        edge = float(start)
        for child, share in zip(part, shares(count, across if side_by_side else down), strict=True):
            begin, edge = round(edge), edge + free * share
            end = round(edge)
            inner = (begin, y, end - begin, h) if side_by_side else (x, begin, w, end - begin)
            split(child, inner, not side_by_side)
            edge += gap

    split(layout, (gap, gap, width - 2 * gap, height - 2 * gap), True)
    return out


def arrangement(look: Look, people: list, width: int, height: int) -> list[Area]:
    """The areas to draw (empty ones are left out: no panel, no background).
    Alone: the chosen layout, with a code area always (the first leaf if
    none is chosen). In a session everyone gets a code area of their own:
    two side by side, three or four in quarters (four at most); an area left
    over shows the first other thing chosen in the layout."""
    if len(people) < 2:
        placed = layout_boxes(look.panels, width, height, look.split_across, look.split_down)
        if not any(kind == "code" for kind, _ in placed):
            placed[0] = ("code", placed[0][1])
        return [Area(kind, box) for kind, box in placed if kind != "empty"]
    followed = list(people)[:4]
    shape = ("code", "code") if len(followed) == 2 else (("code", "code"), ("code", "code"))
    boxes = [box for _, box in layout_boxes(shape, width, height)]
    others = [k for k in leaves(look.panels) if k not in ("code", "empty")] + ["empty"] * 4
    out = [Area("code", box, key) for key, box in zip(followed, boxes, strict=False)]
    rest = zip(others, boxes[len(followed) :], strict=False)
    out += [Area(kind, box) for kind, box in rest if kind != "empty"]
    return out


def fold(
    text: str, measure: Callable[[str], float], width: float, indent: float
) -> list[tuple[int, int]]:
    """A line in pieces (start, end) that each fit `width`, the second and
    later ones after `indent`: broken after a blank or a comma where one is
    near the end of a piece, else where the width ends. One piece if it fits."""
    if not text or measure(text) <= width:
        return [(0, len(text))]
    pieces, start = [], 0
    while start < len(text):
        room = width - (indent if pieces else 0)
        end = start + 1
        while end < len(text) and measure(text[start : end + 1]) <= room:
            end += 1
        if end < len(text):
            cut = max(text.rfind(" ", start, end), text.rfind(",", start, end))
            if cut + 1 > start + (end - start) // 2:  # a break near the end, not one far back
                end = cut + 1
        pieces.append((start, end))
        start = end
        while pieces and start < len(text) and text[start] == " ":  # no blank to open a row
            start += 1
            pieces[-1] = (pieces[-1][0], start)
    return pieces


def log_tail(text: str, rows: int, columns: int) -> list[str]:
    """The last `rows` lines of the log, each cut to `columns` characters."""
    lines = [line for line in text.splitlines() if line.strip()]
    tail = lines[-rows:] if rows > 0 else []
    return [line if len(line) <= columns else line[: max(0, columns - 1)] + "…" for line in tail]


@dataclass(frozen=True)
class Focus:
    """Where something happened that the audience should see: a block a pad
    started ("launch") or a line a control moved ("controls"); `editor` is
    the editor's state then (tab, cursor line, lines in view)."""

    tab: object
    line: int
    kind: str
    editor: tuple


def focus_line(look: Look, focus: Focus | None, tab: object, editor: tuple) -> int | None:
    """The line the projection shows instead of the editor's, or None: the
    kind is switched on, the code is that tab's, and the editor has not moved
    since (a cursor move or a scroll gives the projection back to it)."""
    if focus is None or focus.tab is not tab or focus.editor != editor:
        return None
    wanted = look.follow_launch if focus.kind == "launch" else look.follow_controls
    return focus.line if wanted else None
