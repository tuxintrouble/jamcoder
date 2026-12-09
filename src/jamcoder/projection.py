"""Projection window for the audience (F5): the code around the cursor in a
large font on a canvas, visuals from note events behind it, tempo and bar.

Thin Tk layer over `stage`. It polls the active tab instead of being told
about every edit, so the editor does not know it exists. How it looks comes
from a `stage.Look` (Settings > Projection settings…).
"""

from __future__ import annotations

import os
import time
import tkinter as tk
from dataclasses import replace
from pathlib import Path
from tkinter import font as tkfont

from . import camera, floating, glow, markdown_view, stage
from .theme import DARK, FONT_FAMILY, blend

TICK_MS = 33
RESIZE_REST = 0.2  # seconds without a new size before the picture is scaled again
LINE_FILL = 0.72  # letter height as a part of the line height


def pillow():
    """(Image, ImageOps, ImageTk) if Pillow is installed, else None. With it
    the background can be a JPEG and fits the window exactly; without it Tk
    reads PNG and GIF and scales in whole steps."""
    try:
        from PIL import Image, ImageOps, ImageTk
    except ImportError:
        return None
    return Image, ImageOps, ImageTk


ROWS_MIN, ROWS_MAX, ROWS_DEFAULT = 4, 40, 14
MARGIN = 0.04  # of the window, on every side


class Projection:
    def __init__(
        self, host, theme: dict = DARK, on_close=None, look: stage.Look | None = None
    ) -> None:
        self.host = host
        self.theme = theme
        self.on_close = on_close
        self.rows = ROWS_DEFAULT
        self.fullscreen = False
        self.pixels = 0
        self.mode = 0
        self.visuals = stage.Visuals()
        self.band = stage.NoteBand()
        self._bars: glow.BarImages | None = None  # images of soft bars, made once each
        self._band_items: dict[tuple[int, int], tuple[int, tuple]] = {}  # bar -> (item, look)
        self.lines: list[stage.PublicLine] = []
        self._seen: tuple | None = None  # what the text layer shows
        self._seen_lit: tuple = ()
        self._seen_clock = ""
        self._seen_log: tuple | None = None  # what the log areas show
        self._seen_osc: tuple | None = None  # what the OSC areas show
        self._line_fonts: dict[str, tkfont.Font] = {}  # kept: Tk drops a font nobody holds
        self._blocks: list[tuple] = []  # (tab key, lines, layout) of every code area drawn
        self._osc_wanted = False  # an area shows the OSC stream
        self._audio_wanted = False  # a figure drawn from the sound is up
        self.sound = stage.Sound()
        self._sound_items: dict[str, list[int]] = {}  # what draws the sound, per kind
        self._sound_look: tuple | None = None
        self._area_path = ""  # the picture of an "image" area
        self._area_source = None
        self._area_image = None
        self._area_for: tuple | None = None
        self._md_images: dict[tuple, object] = {}  # pictures of the Markdown area
        self._layout: tuple | None = None  # (left, top, line height, font) of the text
        self._size = (0, 0)
        self._resized = 0.0  # when the window last changed its size
        self._image_late = False  # the picture still has the old size
        self._flash: tuple[int, int] | None = None
        self._had_rings = False
        self._closed = False
        self._failed = False  # an error in a frame was reported
        self._source: tk.PhotoImage | None = None  # the picture as loaded
        self._image: tk.PhotoImage | None = None  # scaled for the window
        self._image_for: tuple | None = None
        self._fitted = None
        self._family_for = ("", FONT_FAMILY)
        self._feed: camera.Feed | None = None  # reads the camera while it is shown
        self._camera_photo = None  # the Tk image the camera's pictures go into
        self._camera_serial = 0
        self._camera_note = ""  # what the camera area says instead of a picture
        self.window = window = tk.Toplevel(host.root, bg=theme["bg"])
        window.title("Projection – JamCoder")
        window.geometry("1280x720")
        window.protocol("WM_DELETE_WINDOW", self.close)
        self.canvas = tk.Canvas(window, bg=theme["bg"], highlightthickness=0, bd=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        for sequence, command in (
            ("<Escape>", self.leave),
            ("<F5>", self.close),
            ("<Key-m>", self.next_mode),
            ("<Key-f>", self.toggle_fullscreen),
            ("<F11>", self.toggle_fullscreen),
            ("<Shift-F5>", self.toggle_fullscreen),
            ("<Double-Button-1>", self.toggle_fullscreen),
            ("<Key-plus>", lambda: self.set_rows(self.rows - 2)),
            ("<Key-minus>", lambda: self.set_rows(self.rows + 2)),
            ("<F12>", lambda: self._record("toggle_sound")),
            ("<Shift-F12>", lambda: self._record("toggle_video")),
        ):
            window.bind(sequence, lambda e, command=command: command())
        self.look = stage.Look()
        self.set_look(look or stage.look_from({"image": theme.get("image")}))
        self._tick()

    # --- settings ---------------------------------------------------------------

    def set_look(self, look: stage.Look) -> None:
        """Take new settings; works while the window is open."""
        if look.image != self.look.image or self._source is None:
            self._source, self._image, self._image_for = None, None, None
            if look.image:
                self._source = self._load(look.image)
        self.look = look
        try:  # needs a compositor; without one the window simply stays opaque
            self.window.attributes("-alpha", look.opacity / 100)
        except tk.TclError:
            pass
        self._seen = None

    def _load(self, path: str):
        """A Pillow image, a Tk image, or None: a broken picture is no picture."""
        pil = pillow()
        try:
            if pil is not None:
                picture = pil[0].open(path)
                picture.load()
                return picture.convert("RGB")
            return tk.PhotoImage(master=self.window, file=path)
        except (OSError, ValueError, SyntaxError, tk.TclError):
            return None

    @property
    def family(self) -> str:
        """The chosen font, or the editor's if there is none or it is not installed."""
        name = self.look.font
        if name and name != self._family_for[0]:
            known = {f.lower() for f in tkfont.families(self.window)}
            self._family_for = (name, name if name.lower() in known else FONT_FAMILY)
        return self._family_for[1] if name else FONT_FAMILY

    @property
    def mode_name(self) -> str:
        return stage.MODES[self.mode]

    def next_mode(self) -> None:
        self.mode = (self.mode + 1) % len(stage.MODES)
        self._seen = None

    def set_rows(self, rows: int) -> None:
        """+ and -: fewer or more lines; with a fixed size, bigger or smaller letters."""
        if self.look.font_size:
            step = 2 if rows < self.rows else -2
            self.look = replace(self.look, font_size=max(6, self.look.font_size + step))
        else:
            self.rows = max(ROWS_MIN, min(ROWS_MAX, rows))
        self._seen = None

    def set_fullscreen(self, on: bool) -> None:
        """The whole screen, without title bar and mouse pointer."""
        self.fullscreen = bool(on)  # the window manager answers later
        self.window.attributes("-fullscreen", self.fullscreen)
        self.canvas.configure(cursor="none" if on else "")

    def toggle_fullscreen(self) -> None:
        self.set_fullscreen(not self.fullscreen)

    def leave(self) -> None:
        """Esc: out of fullscreen first, then close."""
        if self.fullscreen:
            self.set_fullscreen(False)
        else:
            self.close()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._want_osc(False)
        self._want_audio(False)
        self._camera_off()
        # Let go of the pictures here, in the GUI thread: left to the garbage
        # collector they could be freed in another thread, which aborts Tcl.
        self._image = self._source = self._fitted = None
        self._area_source = self._area_image = None
        self._camera_photo = None
        self.window.destroy()
        if self.on_close is not None:
            self.on_close()

    # --- input from the app -------------------------------------------------------

    def _record(self, what: str) -> None:
        """F12 / Shift+F12 here too: one records the projection from it."""
        recorder = getattr(self.host, "recorder", None)
        if recorder is not None:
            getattr(recorder, what)()

    def notes(self, items: list[dict]) -> None:
        now = time.monotonic()
        self.visuals.add(items, now)  # also keeps the player colours for the band
        self.band.add(items, now)

    def audio(self, frame: dict) -> None:
        self.sound.add(frame, time.monotonic())

    def flash(self, first: int, last: int, ms: int = 250) -> None:
        self._flash = (first, last)
        self._seen = None
        self.window.after(ms, self._unflash)

    def _unflash(self) -> None:
        self._flash = None
        self._seen = None

    # --- drawing -------------------------------------------------------------------

    def _tick(self) -> None:
        if self._closed:
            return
        try:
            self.refresh()
        except Exception as exc:  # one bad frame must not freeze the picture
            if self._closed:
                return
            if not self._failed:  # once: this may repeat 30 times a second
                self._failed = True
                self.host.log(f"ide: projection: {exc!r}\n")
        try:
            self.window.after(TICK_MS, self._tick)
        except tk.TclError:
            pass  # the window is gone

    def refresh(self) -> None:
        tab = self.host.tab
        now = time.monotonic()
        text = tab.get_text() if tab is not None else ""
        cursor = tab.follow_line if tab is not None else 1
        edits = tab.edits if tab is not None and tab.show_authors else None
        clock = self.host.status_clock.get() if self.look.clock else ""
        size = (self.canvas.winfo_width(), self.canvas.winfo_height())
        colour = stage.text_colour(self.look, self.theme["fg"], now)
        people = tuple(self.host.session_people(tab)) if tab is not None else ()
        persons = getattr(self.host, "projection_people", None)
        everyone = tuple(persons(tab)) if persons is not None and tab is not None else ()
        if size != self._size:
            self._size, self._resized = size, now
        keys = [p.key for p in everyone] if len(everyone) >= 2 else []
        areas = stage.arrangement(self.look, keys, *size)
        sources = self._code_sources(areas)
        shown = [t for t in dict.fromkeys(sources) if t is not None]
        # each tab's scroll, and the text of those besides the current one
        tabs_seen = tuple(
            (id(t), t.view_lines(), None if t is tab else t.get_text(), t.plain) for t in shown
        )
        lit = tuple((id(t), tuple(t.lit())) for t in shown) if self.look.notes else ()
        self._want_osc(any(a.kind == "osc" for a in areas))
        markdown = self._markdown_key() if any(a.kind == "markdown" for a in areas) else None
        # layers, each drawn again only when its own part changed: notes and
        # the clock change all the time, the text only when someone types
        seen = (text, cursor, size, self.mode, self.rows, self._flash, edits, self.look)
        seen += (everyone, markdown, self._visuals_on(), tabs_seen)
        if seen != self._seen:
            self._seen, self._seen_lit, self._seen_clock = seen, lit, clock
            publics = {
                id(t): stage.public_lines(text if t is tab else t.get_text(), t.highlighter.synths)
                for t in shown
            }
            for t in shown:  # a text file: in the text colour, no syntax colours
                if getattr(t, "plain", False):
                    publics[id(t)] = [line._replace(tokens=[]) for line in publics[id(t)]]
            self._draw_areas(areas, sources, publics, cursor, colour, everyone)
            self._draw_clock(clock, *size)
            self._draw_people(everyone, people, *size)
            self._draw_lit(lit)
            self._seen_log = self._seen_osc = None  # the panels under them were drawn anew
            if self._image_late:  # the window is still being resized: again soon
                self._seen = None
        else:
            if self.look.text == "cycle":  # only the colour moved on
                self.canvas.itemconfigure("text", fill=colour)
            if lit != self._seen_lit:
                self._seen_lit = lit
                self._draw_lit(lit)
            if clock != self._seen_clock:
                self._seen_clock = clock
                self.canvas.itemconfigure("clock", text=clock)
        self._draw_visuals(now, colour, size)
        self._draw_camera(self._camera_place(areas, size))
        logs = [a.box for a in areas if a.kind == "log"]
        log_seen = (getattr(self.host, "log_serial", 0), tuple(logs), self.theme["fg"])
        if log_seen != self._seen_log:
            self._seen_log = log_seen
            self._draw_lines("log", logs, self._log_lines)
        oscs = [a.box for a in areas if a.kind == "osc"]
        osc_seen = (getattr(self.host, "osc_serial", 0), tuple(oscs))
        if osc_seen != self._seen_osc:
            self._seen_osc = osc_seen
            self._draw_lines("osc", oscs, self._osc_lines)

    def _draw_visuals(self, now: float, colour, size: tuple[int, int]) -> None:
        """What is heard, rings or the note band, between the picture and the text."""
        shown = "visuals" in self.mode_name and self.look.visuals != "off"
        from_sound = shown and self.look.figure in stage.AUDIO_FIGURES
        self._want_audio(from_sound)
        if not from_sound and self._sound_items:
            self._forget_sound()
        if from_sound:
            if self._band_items:
                self._forget_band()
            if self._had_rings:
                self.canvas.delete("ring")
                self._had_rings = False
            self._draw_sound(now, colour, *size)
        elif shown:
            rings = self.visuals.rings(now)
            if self.look.figure != "rings":
                if self._had_rings and not self._band_items:  # rings were up: away
                    self.canvas.delete("ring")
                bars = self.band.bars(now, self.look.figure, self.look.band_seconds)
                if bars or self._had_rings:
                    self._draw_bars(bars, colour, *size)
                self._had_rings = bool(bars)
            else:
                if self._band_items:
                    self._forget_band()
                if rings or self._had_rings:
                    self._draw_rings(rings, colour, *size)
                self._had_rings = bool(rings)
        elif self._had_rings:
            self.canvas.delete("ring")
            self._forget_band()
            self._had_rings = False

    # --- areas -------------------------------------------------------------------

    def _code_sources(self, areas) -> list:
        """The tab each code area shows, in order: the one named for it in the
        look (if it is open), else the current one. In a session: the current."""
        current = self.host.tab
        by_name: dict = {}
        for t in getattr(self.host, "tabs", ()):
            by_name.setdefault(t.document.name, t)
        names, out = self.look.code_tabs, []
        for i, area in enumerate(a for a in areas if a.kind == "code"):
            name = names[i] if i < len(names) and area.owner is None else ""
            out.append(by_name.get(name, current) if name else current)
        return out

    def _draw_areas(
        self, areas, sources: list, publics: dict, cursor: int, colour, everyone: tuple
    ) -> None:
        """The picture with its panels, then what each area shows: a code
        area its tab (`sources`, one per code area; `publics` their lines)."""
        canvas = self.canvas
        canvas.delete("code")
        self._blocks, self._layout, self.lines = [], None, []
        self._draw_background(areas)
        by_key = {p.key: p for p in everyone}
        main = True
        codes = iter(sources)
        for area in areas:
            if area.kind == "code":
                source = next(codes, None)
                own = source is self.host.tab
                public = publics.get(id(source), [])
                person = by_key.get(area.owner)
                focuses = [(person.key, person.cursor[0])] if person else [("me", cursor)]
                scroll = None  # in a session an area follows its person
                if person is None and source is not None:
                    scroll = source.view_lines()
                self._draw_code(
                    area.box, public, focuses, colour, everyone if own else (), main,
                    scroll=scroll, own=own, key=id(source),
                )  # fmt: skip
                if person is not None:
                    self._draw_owner(area.box, person)
                main = False
            elif area.kind == "markdown":
                self._draw_markdown(area.box)
            elif area.kind == "image":
                self._draw_area_image(area.box)
        canvas.tag_raise("code")
        canvas.tag_raise("text")  # above every bar and box, also those of later lines
        canvas.tag_raise("cursor")  # the tags at the cursors over the text

    def _draw_owner(self, box: stage.Box, person: stage.Person) -> None:
        """Whose area it is: their short tag at the top right of the panel."""
        x, y, w, h = box
        pad = max(8, int(min(w, h) * 0.03))
        small = tkfont.Font(
            family=self.family, size=-max(10, int(min(w, h) * 0.035)), weight="bold"
        )
        self._line_fonts["owner"] = small
        width = small.measure(person.short) + 12
        height = small.metrics("linespace") + 2
        right, top = x + w - pad, y + pad
        self.canvas.create_rectangle(
            right - width, top, right, top + height, fill=person.colour, width=0,
            tags=("code", "cursor"),
        )  # fmt: skip
        self.canvas.create_text(
            right - width / 2, top + height / 2, text=person.short, fill=self.theme["bg"],
            font=small, tags=("code", "cursor"),
        )  # fmt: skip

    def _markdown_key(self) -> tuple:
        """The Markdown file and when it changed: drawn again once it is saved."""
        path = self.look.area_markdown
        try:
            return (path, os.stat(path).st_mtime_ns) if path else ("", 0)
        except OSError:
            return (path, 0)

    def _draw_markdown(self, box: stage.Box) -> None:
        """A Markdown file in an area: headings, paragraphs, lists, code and
        pictures, wrapped to the panel's width; what does not fit is left out."""
        path = self.look.area_markdown
        try:
            text = Path(path).read_text(encoding="utf-8") if path else ""
        except (OSError, ValueError):
            text = f"# {Path(path).name}\ncannot be read"
        blocks = markdown_view.parse(text, Path(path).expanduser().parent if path else None)
        canvas, theme = self.canvas, self.theme
        x0, y0, width, height = box
        pad = max(12, int(min(width, height) * 0.05))
        left, right, bottom = x0 + pad, x0 + width - pad, y0 + height - pad
        base = max(10, int(min(self._size) * 0.03))
        fonts = self._markdown_fonts(base)
        y = y0 + pad
        for block in blocks:
            if y >= bottom:
                break
            if block.kind == "rule":
                canvas.create_line(left, y + base // 2, right, y + base // 2, fill=theme["scroll"],
                                   width=2, tags="code")  # fmt: skip
                y += base
                continue
            if block.kind == "image":
                y = self._markdown_image(block.path, left, y, right - left, bottom - y) + base // 2
                continue
            indent = base if block.kind == "li" else 0
            if block.kind == "li":
                canvas.create_text(left, y, text="•", anchor="nw", font=fonts["p"],
                                   fill=theme["knob"], tags="code")  # fmt: skip
            size = block.kind if block.kind in ("h1", "h2", "h3") else "p"
            y = self._markdown_words(block, fonts, size, left + indent, right, y, bottom)
            y += base // 2 if block.kind != "code" else 0

    def _markdown_fonts(self, base: int) -> dict:
        family = self.family
        fonts = {
            "h1": tkfont.Font(family=family, size=-int(base * 1.9), weight="bold"),
            "h2": tkfont.Font(family=family, size=-int(base * 1.5), weight="bold"),
            "h3": tkfont.Font(family=family, size=-int(base * 1.2), weight="bold"),
            "p": tkfont.Font(family=family, size=-base),
            "b": tkfont.Font(family=family, size=-base, weight="bold"),
            "i": tkfont.Font(family=family, size=-base, slant="italic"),
            "code": tkfont.Font(family=FONT_FAMILY, size=-int(base * 0.9)),
        }
        self._line_fonts.update({f"md_{k}": f for k, f in fonts.items()})  # kept alive
        return fonts

    def _markdown_words(self, block, fonts, size, left, right, y, bottom) -> float:
        """One block, word by word, wrapped; the y below it."""
        canvas, theme = self.canvas, self.theme
        line_height = fonts[size].metrics("linespace")
        x = left
        for word, style in markdown_view.words(block.runs):
            font = fonts[size] if size != "p" or not style else fonts[style]
            w = font.measure(word.rstrip())
            if x > left and x + w > right:  # wrap
                x, y = left, y + line_height
                word = word.lstrip()
            if y + line_height > bottom:
                return y + line_height
            colour = theme["syntax"].get("string", theme["fg"]) if style == "code" else theme["fg"]
            if size in ("h1", "h2", "h3"):
                colour = theme["knob"]
            canvas.create_text(
                x, y, text=word, anchor="nw", font=font, fill=colour, tags=("code", "text")
            )
            x += font.measure(word)
        return y + line_height

    def _markdown_image(self, path: str, left: int, y: int, width: int, room: int) -> int:
        """A picture of the Markdown, as wide as the panel at most; the y below it."""
        pil = pillow()
        if pil is None or room < 20:
            return y
        key = (path, width, room)
        image = self._md_images.get(key)
        if image is None:
            try:
                picture = pil[0].open(path)
                picture.load()
                picture = pil[1].contain(picture.convert("RGBA"), (width, room))
                image = pil[2].PhotoImage(picture, master=self.window)
            except (OSError, ValueError, SyntaxError):
                return y
            self._md_images = {k: v for k, v in self._md_images.items() if k[0] != path}
            self._md_images[key] = image
        self.canvas.create_image(left, y, image=image, anchor="nw", tags="code")
        return y + image.height()

    def _want_audio(self, wanted: bool) -> None:
        """The analysis runs on the sound server only while it is drawn."""
        if wanted != self._audio_wanted:
            self._audio_wanted = wanted
            watch = getattr(self.host, "watch_audio", None)
            if watch is not None:
                watch(self, wanted)

    def _want_osc(self, wanted: bool) -> None:
        """The OSC stream is sent only while something shows it."""
        if wanted != self._osc_wanted:
            self._osc_wanted = wanted
            watch = getattr(self.host, "watch_osc", None)
            if watch is not None:
                watch(self, wanted)

    def _log_lines(self) -> str:
        return self.host.log_text() if hasattr(self.host, "log_text") else ""

    def _osc_lines(self) -> str:
        return self.host.osc_text() if hasattr(self.host, "osc_text") else ""

    def _draw_lines(self, tag: str, boxes: list, source) -> None:
        """The newest lines of a text (the log, the OSC stream) in each box."""
        canvas, theme = self.canvas, self.theme
        canvas.delete(tag)
        if not boxes:
            return
        text = source()
        pixels = max(10, int(min(self._size) * 0.02))
        font = tkfont.Font(family=self.family, size=-pixels)
        self._line_fonts[tag] = font  # kept: Tk drops a font nobody holds
        line_height = font.metrics("linespace")
        for x, y, w, h in boxes:
            pad = max(12, int(min(w, h) * 0.05))
            rows = max(0, (h - 2 * pad) // line_height)
            columns = max(1, (w - 2 * pad) // max(1, font.measure("0")))
            for row, line in enumerate(stage.log_tail(text, rows, columns)):
                canvas.create_text(
                    x + pad,
                    y + pad + row * line_height,
                    text=line,
                    anchor="nw",
                    font=font,
                    fill=theme["muted"],
                    tags=tag,
                )
        canvas.tag_raise(tag)

    def _draw_clock(self, clock: str, width: int, height: int) -> None:
        if self.look.clock:
            self.canvas.create_text(
                width - max(12, int(min(width, height) * 0.03)),
                height - 4,
                text=clock,
                fill=self.theme["muted"],
                font=(self.family, -max(12, height // 40)),
                anchor="se",
                tags=("code", "clock"),
            )

    def _visuals_on(self) -> bool:
        return "visuals" in self.mode_name and self.look.visuals != "off"

    def _draw_background(self, areas) -> None:
        """The picture over the whole window and the areas as panels floating
        on it: rounded, tinted with the panel colour, the picture blurred
        behind them if asked.

        Without visuals the panels are drawn into the picture with Pillow
        (smooth, and cheap: nothing see-through is mixed again per frame).
        With visuals they run behind the panels: then a panel is a dot
        pattern over them (a Tk stipple, cheap too); true see-through over
        what moves would cost a mix per pixel per frame. The panel style
        "dots" asks for that pattern without visuals too."""
        canvas, look, theme = self.canvas, self.look, self.theme
        canvas.delete("image", "panel")
        width, height = self._size
        boxes = [area.box for area in areas]
        panel = theme["panel"]
        # a camera wallpaper moves: panels over it are dotted, as over visuals
        wallpaper = look.camera == "wallpaper"
        over_visuals = self._visuals_on() or look.panel_style == "dots" or wallpaper
        source = None if wallpaper else self._source  # the camera takes the picture's place
        pil = pillow() if not isinstance(source, tk.PhotoImage) else None
        if source is not None and pil is not None and min(width, height) > 1:
            tint = 0 if over_visuals else look.panel_opacity  # blur stays in the picture
            wanted = ((width, height), look.image_dim, tuple(boxes), tint, look.panel_radius,
                      look.panel_blur, panel)  # fmt: skip
            # scaling is slow: while the window is dragged the old picture stays
            self._image_late = (
                self._image_for != wanted
                and self._image is not None
                and time.monotonic() - self._resized < RESIZE_REST
            )
            if self._image_for != wanted and not self._image_late:
                self._image_for = wanted
                self._fitted = floating.compose(
                    self._source, (width, height), boxes, look, panel, theme["bg"], tint
                )
                self._image = pil[2].PhotoImage(self._fitted, master=self.window)
            if self._image is not None:
                canvas.create_image(0, 0, image=self._image, anchor="nw", tags="image")
            if not over_visuals:
                self._stack()
                return
        elif isinstance(source, tk.PhotoImage):  # Tk alone: the picture in whole steps
            self._draw_plain_picture(width, height)
        dotted = over_visuals or source is not None
        fill = panel if dotted else blend(panel, theme["bg"], 1 - look.panel_opacity / 100)
        for box in boxes:
            canvas.create_polygon(
                *floating.rounded(box, look.panel_radius),
                smooth=True,
                fill=fill,
                outline="",
                stipple=floating.stipple(look.panel_opacity) if dotted else "",
                tags="panel",
            )
        self._stack()

    # --- camera ---------------------------------------------------------------------

    def _camera_place(self, areas, size: tuple[int, int]) -> stage.Box | None:
        """Where the camera's picture goes: the window, the first camera area, or nowhere."""
        look = self.look
        if look.camera == "wallpaper":
            return (0, 0, size[0], size[1])
        if look.camera == "panel":
            for area in areas:
                if area.kind == "camera":
                    x, y, w, h = area.box
                    pad = max(8, int(min(w, h) * 0.03))
                    return (x + pad, y + pad, max(1, w - 2 * pad), max(1, h - 2 * pad))
        return None

    def _camera_off(self) -> None:
        if self._feed is not None:
            self._feed.stop()
            self._feed = None
        self.canvas.delete("camera")
        self._camera_serial = 0

    def _draw_camera(self, place: stage.Box | None) -> None:
        """Start or stop the camera as it is needed, and show its newest
        picture; nothing is drawn when no new one has come."""
        if place is None or min(place[2:]) < 2:
            if self._feed is not None:
                self._camera_off()
            return
        look = self.look
        x, y, w, h = place
        view = camera.View(
            (w, h), look.camera_rotate, look.camera_mirror, look.camera_fit,
            look.camera_zoom, look.camera_tint, look.camera_dim,
        )  # fmt: skip
        if self._feed is None or self._feed.device != look.camera_device:
            self._camera_off()
            self._feed = camera.Feed(look.camera_device, view, look.camera_fps)
            self._feed.start()
        else:
            self._feed.set_view(view, look.camera_fps)
        wallpaper = look.camera == "wallpaper"
        latest = self._feed.latest()
        note = self._feed.error if latest is None or self._feed.error else ""
        canvas = self.canvas
        shown = canvas.find_withtag("camera_picture")
        if latest is not None and (latest[0] != self._camera_serial or not shown):
            self._camera_serial = latest[0]
            self._camera_picture(*latest[1:])
            if not shown:
                tags = ("camera", "camera_picture") + (("image",) if wallpaper else ("code",))
                canvas.create_image(0, 0, image=self._camera_photo, tags=tags)
        canvas.coords("camera_picture", x + w // 2, y + h // 2)
        if note != self._camera_note or (note and not canvas.find_withtag("camera_note")):
            self._camera_note = note
            canvas.delete("camera_note")
            if note:
                canvas.create_text(
                    x + w // 2, y + h // 2, text=note, fill=self.theme["fg"],
                    font=(FONT_FAMILY, 14), tags=("camera", "camera_note", "code"),
                )  # fmt: skip
        if wallpaper:
            canvas.tag_lower("camera_picture")  # under the visuals and the panels
        elif canvas.find_withtag("panel"):
            canvas.tag_raise("camera_picture", "panel")  # on its panel, under the text

    def _camera_picture(self, size: tuple[int, int], rgb: bytes) -> None:
        """The pixels into the Tk image (GUI thread): with Pillow they are
        pasted into the image that is already shown, without it Tk reads a PPM."""
        pil = pillow()
        photo = self._camera_photo
        if pil is not None:
            picture = pil[0].frombuffer("RGB", size, rgb, "raw", "RGB", 0, 1)
            if photo is not None and getattr(photo, "_jam_size", None) == size:
                photo.paste(picture)
                return
            photo = pil[2].PhotoImage(picture, master=self.window)
            photo._jam_size = size
        else:
            if photo is None:
                photo = tk.PhotoImage(master=self.window)
            photo.configure(data=camera.ppm(*size, rgb), format="PPM")
        if photo is not self._camera_photo:
            self._camera_photo = photo
            self.canvas.itemconfigure("camera_picture", image=photo)

    def _stack(self) -> None:
        """From the bottom: the picture, the visuals, the panels, the rest."""
        canvas = self.canvas
        canvas.tag_lower("panel")
        canvas.tag_lower("fx")
        canvas.tag_lower("image")

    def _draw_plain_picture(self, width: int, height: int) -> None:
        """Without Pillow Tk scales a PNG or GIF in whole steps only."""
        wanted = ((width, height), "plain")
        if self._image_for != wanted:
            self._image_for = wanted
            size = (self._source.width(), self._source.height())
            zoom, sub = stage.image_scale(size, (width, height))
            if (zoom, sub) == (1, 1):
                self._image = self._source
            else:  # in one go: zoom() then subsample() makes a huge picture in between
                self._image = scaled = tk.PhotoImage(master=self.window)
                scaled.tk.call(scaled, "copy", self._source, "-zoom", zoom, "-subsample", sub)
        self.canvas.create_image(width // 2, height // 2, image=self._image, tags="image")

    def _draw_area_image(self, box: stage.Box) -> None:
        """An "image" area: its own picture, whole, in the middle of the panel."""
        path = self.look.area_image
        if path != self._area_path:
            self._area_path, self._area_source, self._area_image = path, None, None
            if path:
                self._area_source = self._load(path)
        if self._area_source is None:
            return
        x, y, w, h = box
        pad = max(12, int(min(w, h) * 0.05))
        size = (max(1, w - 2 * pad), max(1, h - 2 * pad))
        pil = pillow()
        if self._area_for != size or self._area_image is None:
            self._area_for = size
            if pil is not None and not isinstance(self._area_source, tk.PhotoImage):
                picture = pil[1].contain(self._area_source, size, pil[0].Resampling.LANCZOS)
                self._area_image = pil[2].PhotoImage(picture, master=self.window)
            else:
                self._area_image = self._area_source
        self.canvas.create_image(x + w // 2, y + h // 2, image=self._area_image, tags="code")

    def _draw_code(
        self,
        box: stage.Box,
        public,
        focuses: list,
        colour: str | None,
        everyone: tuple = (),
        main: bool = True,
        scroll: tuple[int, int] | None = None,
        own: bool = True,
        key: object = None,
    ) -> None:
        """Code in an area: the lines around the focuses (a cursor, or in a
        session one person's), everyone's caret, tag and selection on them.
        With `scroll` (the editor's first and last visible line) the lines
        are those the editor shows. `own`: the current tab's (its cursor and
        flashes show); `key`: whose notes light up here.
        `main`: the area whose lines are `self.lines` (what the tests read)."""

        def pick(rows: int) -> tuple[list, int]:
            if scroll is not None:
                return stage.scrolled(public, *scroll, focuses[0][1] if own else None, rows)
            shown, row, _panes = stage.views(public, focuses, rows)
            return shown, row

        canvas, theme = self.canvas, self.theme
        x0, y0, width, height = box
        pad = max(12, int(min(width, height) * 0.05))
        left, top = x0 + pad, y0 + pad
        usable_w, usable_h = width - 2 * pad, height - 2 * pad
        family = self.family
        wanted = self.rows  # lines in the area
        if self.look.font_size:
            wanted = stage.rows_for(usable_h, int(self.look.font_size / LINE_FILL) + 1)
        lines, current = pick(wanted)
        if main:
            self.lines = lines
        if "code" not in self.mode_name or not lines or usable_w < 20 or usable_h < 20:
            return
        line_height = usable_h / wanted
        if self.look.font_size:
            line_height = self.look.font_size / LINE_FILL
        pixels = max(6, int(line_height * LINE_FILL))
        font = tkfont.Font(family=family, size=-pixels)
        for _ in range(6):  # shrink until the widest line fits (more lines may come in)
            widest = max(font.measure(line.text) for line in lines) or 1
            if widest <= usable_w or pixels <= 6:
                break
            pixels = max(6, int(pixels * usable_w / widest))
            font = tkfont.Font(family=family, size=-pixels)
            # smaller letters keep their line spacing, and more lines fit
            line_height = pixels / LINE_FILL
            rows = stage.rows_for(usable_h, int(line_height) + 1)
            lines, current = pick(max(wanted, rows))
            if main:
                self.lines = lines
        self.pixels = pixels  # letter height as drawn
        layout = (left, top, line_height, font)
        self._blocks.append((key, lines, layout))
        if main:
            self._layout = layout
        for row, line in enumerate(lines):
            y = top + row * line_height
            flashing = (
                own and self._flash is not None and self._flash[0] <= line.number <= self._flash[1]
            )
            if flashing or (row == current and self._source is None):
                canvas.create_rectangle(
                    x0 + pad // 3,
                    y,
                    x0 + width - pad // 3,
                    y + line_height,
                    fill=theme["flash" if flashing else "current_line"],
                    width=0,
                    tags="code",
                )
            for person in everyone:  # what someone has selected: pale, behind
                part = stage.selected_columns(person, line.number, len(line.text))
                if part is not None:
                    canvas.create_rectangle(
                        left + font.measure(line.text[: part[0]]),
                        y + 1,
                        left + font.measure(line.text[: part[1]]),
                        y + line_height - 1,
                        fill=blend(person.colour, theme["bg"], 0.7),
                        width=0,
                        tags="code",
                    )
            self._draw_line(line, left, left + usable_w, y + line_height / 2, font, colour)
        self._draw_cursors(everyone, lines, layout)

    def _draw_line(self, line, left: float, right: float, middle: float, font, colour) -> None:
        """One line of code in its colours; nothing reaches past `right` (the
        next panel): a run that would is cut, with an ellipsis."""
        for start, end, syntax in self._segments(line, colour is None):
            x = left + font.measure(line.text[:start])
            if x >= right:
                break
            piece = line.text[start:end]
            if x + font.measure(piece) > right:
                while piece and x + font.measure(piece + "…") > right:
                    piece = piece[:-1]
                piece += "…"
            self.canvas.create_text(
                x,
                middle,
                text=piece,
                fill=colour or syntax,
                font=font,
                anchor="w",
                tags=("code", "text"),
            )

    def _draw_cursors(self, everyone: tuple, lines: list, layout: tuple) -> None:
        """A caret and the short tag at everyone's cursor, in their colour."""
        if not everyone:
            return
        canvas, theme = self.canvas, self.theme
        left, top, line_height, font = layout
        small = tkfont.Font(
            family=self.family, size=-max(9, int(self.pixels * 0.42)), weight="bold"
        )
        self._cursor_font = small
        rows = {line.number: (row, line.text) for row, line in enumerate(lines)}
        for person in everyone:
            line, col = person.cursor
            if line not in rows:
                continue  # out of the picture
            row, text = rows[line]
            x = left + font.measure(text[: min(col, len(text))])
            y = top + row * line_height
            canvas.create_line(
                x,
                y + 2,
                x,
                y + line_height - 2,
                fill=person.colour,
                width=3,
                tags=("code", "cursor"),
            )
            height = small.metrics("linespace")
            w = small.measure(person.short) + 6
            canvas.create_rectangle(
                x,
                y - height + 4,
                x + w,
                y + 4,
                fill=person.colour,
                width=0,
                tags=("code", "cursor"),
            )
            canvas.create_text(
                x + w / 2,
                y - height / 2 + 4,
                text=person.short,
                fill=theme["bg"],
                font=small,
                tags=("code", "cursor"),
            )

    def _draw_lit(self, lit) -> None:
        """What sounds right now: a box behind each step, under the letters,
        in every code area that shows the line."""
        canvas = self.canvas
        canvas.delete("lit")
        if not self._blocks or not lit:
            return
        spans = dict(lit)  # per tab
        for key, lines, (left, top, line_height, font) in self._blocks:
            rows = {line.number: (row, line.text) for row, line in enumerate(lines)}
            for number, start, end in spans.get(key, ()):
                if number in rows:
                    row, text = rows[number]
                    y = top + row * line_height
                    canvas.create_rectangle(
                        left + font.measure(text[:start]),
                        y + 2,
                        left + font.measure(text[:end]),
                        y + line_height - 2,
                        fill=self.look.note_colour or self.theme["note"],
                        width=0,
                        tags=("code", "lit"),
                    )
        if canvas.find_withtag("text"):
            canvas.tag_lower("lit", "text")

    def _draw_people(self, everyone: tuple, people, width: int, height: int) -> None:
        """Who is in the session (bottom left): each short tag in its colour,
        and the name it stands for."""
        canvas = self.canvas
        canvas.delete("people")
        if not everyone or "code" not in self.mode_name:
            return
        names = dict(people)
        left, top = int(width * MARGIN), int(height * MARGIN)
        font = tkfont.Font(family=self.family, size=-max(12, height // 36))
        bold = tkfont.Font(family=self.family, size=-max(12, height // 36), weight="bold")
        self._people_fonts = (font, bold)
        size, x, y = font.metrics("linespace"), left, height - top // 2 - 4
        for person in everyone:
            w = bold.measure(person.short) + 10
            canvas.create_rectangle(
                x, y - size / 2, x + w, y + size / 2, fill=person.colour, width=0, tags="people"
            )
            canvas.create_text(
                x + w / 2, y, text=person.short, fill=self.theme["bg"], font=bold, tags="people"
            )
            x += w + 6
            name = names.get(person.key, "")
            canvas.create_text(
                x, y, text=name, fill=self.theme["muted"], font=font, anchor="w", tags="people"
            )
            x += font.measure(name) + size
        canvas.tag_raise("people")

    def _segments(self, line: stage.PublicLine, syntax: bool = True) -> list[tuple[int, int, str]]:
        """The line cut into runs of one colour, blanks left out. Without
        syntax colours the whole line is one run."""
        plain = self.theme["fg"]
        if not syntax:
            return [(0, len(line.text), plain)] if line.text.strip() else []
        out, pos = [], 0
        for token in line.tokens:
            if token.start > pos:
                out.append((pos, token.start, plain))
            out.append((token.start, token.end, self.theme["syntax"][token.tag]))
            pos = token.end
        if pos < len(line.text):
            out.append((pos, len(line.text), plain))
        return [s for s in out if line.text[s[0] : s[1]].strip()]

    def _visual_colours(self, colour: str | None) -> list[str]:
        theme = self.theme
        if self.look.visuals == "mono":  # everything in the colour of the text
            return [colour or self.look.text_colour or theme["fg"]]
        return theme.get("visuals") or [theme["knob"]]

    def _bar_images(self) -> glow.BarImages | None:
        """Soft see-through bars need Pillow; without it plain lines are drawn."""
        if self._bars is None:
            modules = pillow()
            if modules is None or glow.pillow() is None:
                return None
            image_tk = modules[2]
            self._bars = glow.BarImages(
                lambda picture: image_tk.PhotoImage(picture, master=self.canvas)
            )
        return self._bars

    def _draw_bars(
        self, bars: list[stage.Bar], colour: str | None, width: int, height: int
    ) -> None:
        """Each bar keeps its canvas item from frame to frame and is only moved;
        an item is made when its note comes, or when the look of it changed."""
        canvas, lanes, look = self.canvas, self.visuals.lanes, self.look
        colours = [look.band_colour] if look.band_colour else self._visual_colours(colour)
        thick = max(3, int(min(width, height) * 0.012))
        images = self._bar_images()
        room = glow.margin(thick, look.band_glow)
        vertical = look.figure != "flow left"
        kept, seen, made = self._band_items, set(), False
        for bar in bars:
            lane = lanes.index(bar.player) if bar.player in lanes else 0
            fill = colours[lane % len(colours)]
            x0, y0, x1, y1 = bar.x0 * width, bar.y0 * height, bar.x1 * width, bar.y1 * height
            length = round(abs(y1 - y0) if vertical else abs(x1 - x0))
            look_of = (fill, length, thick, look.band_glow, look.band_opacity, vertical)
            if images is not None:  # soft and see-through; the canvas cuts the edges
                where = (
                    (x0 - thick / 2 if vertical else min(x0, x1)) - room,
                    (min(y0, y1) if vertical else y0 - thick / 2) - room,
                )
            else:
                where = (x0, y0, x1, y1)
            seen.add(bar.key)
            item, shown = kept.get(bar.key, (None, None))
            if item is not None and shown == look_of:
                canvas.coords(item, *where)
                continue
            if item is not None:
                canvas.delete(item)
            image = images.get(*look_of) if images is not None else None
            if image is not None:
                item = canvas.create_image(*where, image=image, anchor="nw", tags="fx")
            else:  # without Pillow: sharp, and see-through only towards the background
                item = canvas.create_line(
                    *where,
                    fill=blend(fill, self.theme["bg"], 1 - look.band_opacity / 100),
                    width=thick,
                    capstyle="round",
                    tags="fx",
                )
            kept[bar.key] = (item, look_of)
            made = True
        for key in [k for k in kept if k not in seen]:
            canvas.delete(kept.pop(key)[0])
        if made:  # new items start on top: back under the code, over the picture
            self._stack()

    def _draw_sound(self, now: float, colour: str | None, width: int, height: int) -> None:
        """Spectrum (a bar per band), scope (the waveform) or meter (left and
        right). The items stay and are only moved; colours as the rings."""
        canvas, look = self.canvas, self.look
        alive = self.sound.step(now)
        colours = [look.band_colour] if look.band_colour else self._visual_colours(colour)
        fills = [blend(c, self.theme["bg"], 1 - look.band_opacity / 100) for c in colours]
        figure = look.figure
        this_look = (figure, tuple(fills), width, height)
        if this_look != self._sound_look:
            self._forget_sound()
            self._sound_look = this_look
        if not alive:  # silence: nothing stays on the picture
            if self._sound_items:
                self._forget_sound()
            return
        made = False
        if figure == "spectrum":
            bands = self.sound.bands or [0.0] * 16
            room, base, tall = width * 0.8, height * 0.88, height * 0.62
            step = room / len(bands)
            items = self._sound_items.get("bars", [])
            if len(items) != len(bands):
                for item in items:
                    canvas.delete(item)
                items = [
                    canvas.create_rectangle(0, 0, 0, 0, width=0, fill=fills[i % len(fills)],
                                            tags=("fx", "sound"))
                    for i in range(len(bands))
                ]  # fmt: skip
                self._sound_items["bars"], made = items, True
            left = (width - room) / 2
            for i, (item, value) in enumerate(zip(items, bands, strict=True)):
                x = left + i * step
                top = base - max(2.0, value * tall)
                canvas.coords(item, x + step * 0.12, top, x + step * 0.88, base)
        elif figure == "scope":
            wave = self.sound.wave or [0.0] * 64
            points = []
            for i, w in enumerate(wave):
                points += [
                    width * 0.06 + width * 0.88 * i / (len(wave) - 1),
                    height * (0.5 - 0.3 * w),
                ]
            items = self._sound_items.get("line")
            if items is None:
                thick = max(3, int(min(width, height) * 0.008))
                item = canvas.create_line(*points, fill=fills[0], width=thick, smooth=True,
                                          capstyle="round", tags=("fx", "sound"))  # fmt: skip
                self._sound_items["line"], made = [item], True
            else:
                canvas.coords(items[0], *points)
        else:  # meter: left and right side by side, from the bottom
            items = self._sound_items.get("meter")
            if items is None:
                items = [
                    canvas.create_rectangle(0, 0, 0, 0, width=0, fill=fills[i % len(fills)],
                                            tags=("fx", "sound"))
                    for i in range(2)
                ]  # fmt: skip
                self._sound_items["meter"], made = items, True
            wide, base, tall = width * 0.08, height * 0.9, height * 0.8
            for i, (item, value) in enumerate(zip(items, self.sound.level, strict=True)):
                x = width / 2 + (i - 1) * (wide * 1.25) + wide * 0.125
                canvas.coords(item, x, base - max(2.0, value * tall), x + wide, base)
        if made:  # new items start on top: back under the panels and the code
            self._stack()

    def _forget_sound(self) -> None:
        self.canvas.delete("sound")
        self._sound_items.clear()
        self._sound_look = None

    def _forget_band(self) -> None:
        """The band's items are gone (rings or nothing are shown now)."""
        for item, _ in self._band_items.values():
            self.canvas.delete(item)
        self._band_items.clear()

    def _draw_rings(
        self, rings: list[stage.Ring], colour: str | None, width: int, height: int
    ) -> None:
        canvas, theme = self.canvas, self.theme
        canvas.delete("ring")
        colours = self._visual_colours(colour)
        largest = min(width, height) * 0.2
        for ring in rings:
            radius = largest * ring.size
            x, y = ring.x * width, ring.y * height
            canvas.create_oval(
                x - radius,
                y - radius,
                x + radius,
                y + radius,
                outline=blend(colours[ring.colour % len(colours)], theme["bg"], ring.fade),
                width=max(2, int(largest * 0.06 * (1 - ring.fade))),
                tags=("fx", "ring"),
            )
        self._stack()

    def shown_text(self) -> list[str]:
        return [line.text for line in self.lines] if "code" in self.mode_name else []
