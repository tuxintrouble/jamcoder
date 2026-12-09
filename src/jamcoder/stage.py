"""What the projection window shows (no Tk, unit-tested).

Private lines (a comment starting with `#!`, alone or behind code) never
reach the audience. Visuals are made from note events only: every note is a
ring in its player's lane that grows and fades, or a bar that runs through
the picture (the note band: length = how long it sounds, across = pitch).
"""

from __future__ import annotations

import colorsys
import math
import re
import zlib
from dataclasses import asdict, dataclass
from typing import NamedTuple

from . import camera
from .highlight import START, Token, tokenize_line

PRIVATE = "#!"
RING_SECONDS = 0.6
LANE_SECONDS = 30.0  # a player silent this long gives its lane back
MODES = ("code + visuals", "code", "visuals")


TEXT_MODES = ("syntax", "mono", "cycle")
VISUAL_MODES = ("colour", "mono", "off")
PANEL_STYLES = ("smooth", "dots")  # dots: the pattern panels have over visuals, always
AUDIO_FIGURES = ("spectrum", "scope", "meter")  # drawn from what is heard
FIGURES = (*AUDIO_FIGURES, "rings", "flow left", "flow up", "flow down")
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
}
BAND_SECONDS = 4.0  # how long a note takes through the picture
BAND_DEFAULT_SEC = 0.25  # a note without a length (older agent, offline)
BAND_MIN_RANGE = 12.0  # semitones the pitch axis spans at least
BAND_UNPITCHED = 0.15  # share of the width for players without pitch (drums)
BAND_GAP = 0.02  # each bar ends this much (of the way through) before its note does
_COLOUR = re.compile(r"#[0-9a-fA-F]{6}\Z")


@dataclass(frozen=True)
class Look:
    """How the projection looks; kept in the settings under "projection"."""

    text: str = "syntax"  # syntax colours, one colour, or one colour that keeps changing
    text_colour: str = ""  # for "mono"; "" = the theme's text colour
    cycle_seconds: float = 12.0  # for "cycle": once round the colour wheel
    visuals: str = "colour"  # rings per player in colour, in the text colour, or none
    image: str = ""  # background picture (PNG or GIF; with Pillow also JPEG and others)
    opacity: int = 100  # of the whole window, per cent
    notes: bool = True  # light up what plays, as in the editor
    clock: bool = True  # tempo and bar in the corner
    note_colour: str = ""  # behind what plays; "" = the theme's
    font: str = ""  # family; "" = the editor's
    font_size: int = 0  # letter height in pixels; 0 = from the number of lines (+ -)
    image_dim: int = 0  # per cent of the background colour laid over the picture
    figure: str = "spectrum"  # from the sound (AUDIO_FIGURES), rings, or the note band
    band_seconds: float = BAND_SECONDS  # how long a note takes through the picture
    band_colour: str = ""  # one colour for all notes; "" = a colour per player
    # Soft edges and see-through bars need Pillow and cost: Tk mixes every such
    # pixel itself (60 bars in full HD: about 13 ms a frame instead of 1.5 ms).
    band_glow: int = 0  # soft edges, 0 = sharp
    band_opacity: int = 100  # per cent; below 100 the picture behind shows through
    panels: tuple = ("code",)  # the layout as nested tuples of kinds, see LAYOUT_PRESETS
    area_markdown: str = ""  # the file a "markdown" area shows
    area_image: str = ""  # the picture an "image" area shows
    # The areas float over the background picture as panels with round corners:
    panel_opacity: int = 60  # per cent of the panel colour over the picture
    panel_radius: int = 18  # corner radius in pixels
    panel_blur: int = 0  # frosted glass: the picture blurred behind the panel (Pillow)
    panel_style: str = "smooth"  # or "dots", see PANEL_STYLES
    # A camera (camera.py): as the wallpaper, or in the "camera" areas; never both
    camera: str = "off"  # camera.MODES
    camera_device: int = 0  # OpenCV's number of the camera
    camera_rotate: int = 0  # degrees clockwise, camera.ROTATIONS
    camera_mirror: bool = False
    camera_fit: str = "cover"  # camera.FITS
    camera_zoom: int = 100  # per cent
    camera_tint: str = ""  # "#rrggbb": in shades of this colour; "" = its own colours
    camera_dim: int = 0  # per cent towards black
    camera_fps: int = 15  # pictures a second at most: fewer spare the CPU
    # per code area, in layout order: the name of the tab it shows; "" = the current one
    code_tabs: tuple[str, ...] = ()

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
    band = str(data.get("band_colour") or "")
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
    return Look(
        text=data.get("text") if data.get("text") in TEXT_MODES else default.text,
        text_colour=colour if _COLOUR.match(colour) else "",
        cycle_seconds=number("cycle_seconds", 1, 600),
        visuals=data.get("visuals") if data.get("visuals") in VISUAL_MODES else default.visuals,
        figure=data.get("figure") if data.get("figure") in FIGURES else default.figure,
        band_seconds=number("band_seconds", 0.5, 30),
        band_colour=band if _COLOUR.match(band) else "",
        band_glow=int(number("band_glow", 0, 100)),
        band_opacity=int(number("band_opacity", 10, 100)),
        panels=panels,
        area_markdown=str(data.get("area_markdown") or ""),
        area_image=str(data.get("area_image") or ""),
        panel_opacity=int(number("panel_opacity", 0, 100)),
        panel_radius=int(number("panel_radius", 0, 60)),
        panel_blur=int(number("panel_blur", 0, 30)),
        panel_style=style if (style := data.get("panel_style")) in PANEL_STYLES else "smooth",
        image=str(data.get("image") or ""),
        image_dim=int(number("image_dim", 0, 95)),
        opacity=int(number("opacity", 20, 100)),
        notes=bool(data.get("notes", default.notes)),
        clock=bool(data.get("clock", default.clock)),
        note_colour=note if _COLOUR.match(note) else "",
        font=str(data.get("font") or "").strip(),
        font_size=int(number("font_size", 0, 400)),
        camera=data.get("camera") if data.get("camera") in camera.MODES else "off",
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


class PublicLine(NamedTuple):
    number: int  # line number in the editor, 1-based
    text: str
    tokens: list[Token]


def public_lines(text: str, synths=frozenset()) -> list[PublicLine]:
    """All lines the audience may see, with their syntax tokens."""
    out = []
    state = START
    for number, line in enumerate(text.split("\n"), start=1):
        tokens, state = tokenize_line(line, state, synths)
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
    if person.selection is None:
        return None
    (first, start), (last, end) = person.selection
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


class Ring(NamedTuple):
    x: float  # 0..1 across the window
    y: float  # 0..1 down the window
    size: float  # 0..1, grows with age
    fade: float  # 0 fresh .. 1 gone
    colour: int  # index into the theme's visual colours


class Visuals:
    """Rings from note events. Times are seconds from any monotonic clock."""

    def __init__(self, max_notes: int = 200) -> None:
        self.max_notes = max_notes
        self.lanes: list[str] = []
        self._notes: list[tuple[float, str, int]] = []  # (time, player, n)
        self._heard: dict[str, float] = {}  # player -> time of its last note

    def add(self, items: list[dict], now: float) -> None:
        for item in items:
            player = str(item.get("player") or "")
            if not player:
                continue
            if player not in self.lanes:
                self.lanes.append(player)
            self._heard[player] = now
            self._notes.append((now, player, int(item.get("n") or 0)))
        del self._notes[: -self.max_notes]

    def rings(self, now: float) -> list[Ring]:
        self._notes = [note for note in self._notes if now - note[0] < RING_SECONDS]
        if any(now - t >= LANE_SECONDS for t in self._heard.values()):
            self._heard = {p: t for p, t in self._heard.items() if now - t < LANE_SECONDS}
            self.lanes = [p for p in self.lanes if p in self._heard]
        out = []
        for time, player, n in self._notes:
            lane = self.lanes.index(player)
            age = max(0.0, (now - time) / RING_SECONDS)
            out.append(
                Ring(
                    x=(lane + 0.5) / len(self.lanes),
                    y=0.25 + 0.5 * ((n * 5 + zlib.crc32(player.encode())) % 8) / 7,
                    size=0.15 + 0.85 * age,
                    fade=age,
                    colour=lane,
                )
            )
        return out

    @property
    def active(self) -> bool:
        return bool(self._notes)


class Bar(NamedTuple):
    """A note of the band, from its start to its end, in 0..1 of the picture."""

    x0: float
    y0: float
    x1: float
    y1: float
    player: str
    key: tuple[int, int] = (0, 0)  # (note, tone of a chord): the same bar in every frame


class NoteBand:
    """Notes as bars that run through the picture. Times are seconds from any
    monotonic clock. Across the flow: pitch (low left or at the bottom);
    players without pitch get a strip of their own at the low edge."""

    def __init__(self, seconds: float = BAND_SECONDS, max_notes: int = 600) -> None:
        self.seconds = seconds
        self.max_notes = max_notes
        self._notes: list[tuple[float, str, tuple[float, ...], float, int]] = []
        self._serial = 0
        self._drums: list[str] = []  # players without pitch, in order of their first note

    def add(self, items: list[dict], now: float) -> None:
        for item in items:
            player = str(item.get("player") or "")
            if not player:
                continue
            pitch = tuple(float(p) for p in item.get("pitch") or ())
            try:
                sec = float(item.get("sec") or BAND_DEFAULT_SEC)
            except (TypeError, ValueError):
                sec = BAND_DEFAULT_SEC
            if not pitch and player not in self._drums:
                self._drums.append(player)
            self._serial += 1
            self._notes.append((now, player, pitch, max(sec, 0.02), self._serial))
        del self._notes[: -self.max_notes]

    def _pitch_range(self) -> tuple[float, float]:
        pitches = [p for note in self._notes for p in note[2]]
        if not pitches:
            return 60.0 - BAND_MIN_RANGE / 2, 60.0 + BAND_MIN_RANGE / 2
        low, high = min(pitches), max(pitches)
        if high - low < BAND_MIN_RANGE:
            middle = (low + high) / 2
            low, high = middle - BAND_MIN_RANGE / 2, middle + BAND_MIN_RANGE / 2
        return low - 1, high + 1

    def bars(
        self, now: float, figure: str = "flow left", seconds: float | None = None
    ) -> list[Bar]:
        """Each note from its start to its end. Bars reach past the edges while
        they come in and go out (the canvas cuts them), so a note keeps its
        length all the way through."""
        if seconds is not None:
            self.seconds = max(0.1, float(seconds))
        # a note is gone once its end has left the picture
        self._notes = [n for n in self._notes if (now - n[0] - n[3]) < self.seconds]
        drums = [p for p in self._drums if any(n[1] == p and not n[2] for n in self._notes)]
        self._drums = drums
        low, high = self._pitch_range()
        out = []
        for start, player, pitch, sec, serial in self._notes:
            head = (now - start) / self.seconds  # how far the start has come, 0..1
            length = sec / self.seconds
            # shorter by a gap, so that notes one after the other stand apart
            tail = head - max(length - BAND_GAP, length * 0.4)
            if pitch:
                acrosses = [
                    BAND_UNPITCHED + (1 - BAND_UNPITCHED) * (p - low) / (high - low) for p in pitch
                ]
            else:
                acrosses = [BAND_UNPITCHED * (drums.index(player) + 0.5) / len(drums)]
            out.extend(
                _place(head, tail, across, figure, player)._replace(key=(serial, tone))
                for tone, across in enumerate(acrosses)
            )
        return out


def _place(head: float, tail: float, across: float, figure: str, player: str) -> Bar:
    """From flow coordinates (along 0..1 from the entry edge, across 0..1 from
    low to high) to the picture."""
    if figure == "flow up":  # in at the bottom, low notes left
        return Bar(across, 1 - head, across, 1 - tail, player)
    if figure == "flow down":  # in at the top
        return Bar(across, head, across, tail, player)
    return Bar(1 - head, 1 - across, 1 - tail, 1 - across, player)  # in at the right, low below


SOUND_FLOOR_DB = -60.0  # quieter than this is nothing
SOUND_BAND_GAIN_DB = 12.0  # a band carries a part of the sound only
SOUND_FALL = 1.5  # how fast a bar sinks, in its full height per second
SOUND_STALE = 0.5  # seconds without a frame: all sinks to nothing


def loudness(value: float, gain_db: float = 0.0) -> float:
    """A level (linear, 1 = full scale) as 0..1 on a decibel scale."""
    try:
        db = 20 * math.log10(max(float(value), 1e-6)) + gain_db
    except (TypeError, ValueError):
        return 0.0
    return min(1.0, max(0.0, (db - SOUND_FLOOR_DB) / -SOUND_FLOOR_DB))


class Sound:
    """The latest `audio` frames, ready to draw: bars jump up at once and
    sink slowly; without frames everything sinks to nothing."""

    def __init__(self) -> None:
        self.bands: list[float] = []
        self.level = [0.0, 0.0]
        self.wave: list[float] = []
        self._target: tuple[list[float], list[float]] = ([], [0.0, 0.0])
        self._raw_wave: list[float] = []
        self._frame_at: float | None = None
        self._at: float | None = None

    def add(self, frame: dict, now: float) -> None:
        try:
            bands = [loudness(v, SOUND_BAND_GAIN_DB) for v in frame.get("bands") or ()]
            level = [loudness(v) for v in (frame.get("level") or [0.0, 0.0])[:2]]
            wave = [float(v) for v in frame.get("wave") or ()]
        except (TypeError, ValueError):
            return
        self._target = (bands, level + [0.0] * (2 - len(level)))
        self._raw_wave = wave
        self._frame_at = now

    def step(self, now: float) -> bool:
        """Move on to `now`; False once nothing is left to show."""
        dt = 0.0 if self._at is None else max(0.0, now - self._at)
        self._at = now
        stale = self._frame_at is None or now - self._frame_at > SOUND_STALE
        bands, level = ([], [0.0, 0.0]) if stale else self._target
        fall = SOUND_FALL * dt
        size = max(len(bands), len(self.bands))
        old = self.bands + [0.0] * (size - len(self.bands))
        new = bands + [0.0] * (size - len(bands))
        self.bands = [max(n, o - fall) for n, o in zip(new, old, strict=True)]
        self.level = [max(n, o - fall) for n, o in zip(level, self.level, strict=True)]
        if stale:
            self.wave = [w * max(0.0, 1 - 4 * dt) for w in self.wave]
        else:  # as loud as the picture allows, but noise stays small
            top = max((abs(w) for w in self._raw_wave), default=0.0)
            self.wave = [w / max(top, 0.05) for w in self._raw_wave]
        return any(v > 0.002 for v in [*self.bands, *self.level]) or any(
            abs(w) > 0.002 for w in self.wave
        )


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


def layout_boxes(layout, width: int, height: int) -> list[tuple[str, Box]]:
    """(kind, box) of every leaf: a margin round the picture, a gap between
    the parts; side by side at the top level, stacked one level down, and so
    on, turn about."""
    gap = max(8, round(min(width, height) * 0.03))
    out: list[tuple[str, Box]] = []

    def split(part, box: Box, across: bool) -> None:
        if isinstance(part, str):
            out.append((part, box))
            return
        x, y, w, h = box
        count = len(part)
        if across:
            size = (w - gap * (count - 1)) / count
            for i, child in enumerate(part):
                left = round(x + i * (size + gap))
                split(child, (left, y, round(x + (i + 1) * size + i * gap) - left, h), False)
        else:
            size = (h - gap * (count - 1)) / count
            for i, child in enumerate(part):
                top = round(y + i * (size + gap))
                split(child, (x, top, w, round(y + (i + 1) * size + i * gap) - top), True)

    split(layout, (gap, gap, width - 2 * gap, height - 2 * gap), True)
    return out


def arrangement(look: Look, people: list, width: int, height: int) -> list[Area]:
    """The areas to draw (empty ones are left out: no panel, no background).
    Alone: the chosen layout, with a code area always (the first leaf if
    none is chosen). In a session everyone gets a code area of their own:
    two side by side, three or four in quarters (four at most); an area left
    over shows the first other thing chosen in the layout."""
    if len(people) < 2:
        placed = layout_boxes(look.panels, width, height)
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


def log_tail(text: str, rows: int, columns: int) -> list[str]:
    """The last `rows` lines of the log, each cut to `columns` characters."""
    lines = [line for line in text.splitlines() if line.strip()]
    tail = lines[-rows:] if rows > 0 else []
    return [line if len(line) <= columns else line[: max(0, columns - 1)] + "…" for line in tail]
