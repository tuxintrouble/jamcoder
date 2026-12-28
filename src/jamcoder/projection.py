"""Projection window for the audience (F5): the code around the cursor in a
large font on a canvas over a picture, a camera or a video, tempo and bar.

Thin Tk layer over `stage`. It polls the active tab instead of being told
about every edit, so the editor does not know it exists. How it looks comes
from a `stage.Look` (Tools > Projection settings…).
"""

from __future__ import annotations

import os
import time
import tkinter as tk
from dataclasses import replace
from pathlib import Path
from tkinter import font as tkfont

from . import camera, floating, icon, markdown_view, stage, videocopy
from .theme import DARK, FONT_FAMILY, blend
from .theme import load as load_theme
from .tkindex import position
from .visuals_view import GAP, beat_width, card_height

TICK_MS = 33
FONTS_MAX = 64  # fonts kept; a frame uses a handful
WIDTHS_MAX = 20000  # measured widths kept per font; a set has a few thousand pieces
WALLPAPER_LOGO = icon.ASSETS / "wallpaper_logo.png"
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


class _Font(tkfont.Font):
    """A font that remembers what it measured: each measure asks Tk, and
    fitting the code measures every line many times a frame."""

    def __init__(self, **options) -> None:
        super().__init__(**options)
        self._widths: dict[str, int] = {}

    def measure(self, text: str, displayof=None) -> int:
        width = self._widths.get(text)
        if width is None:
            if len(self._widths) >= WIDTHS_MAX:
                self._widths.clear()
            width = self._widths[text] = super().measure(text, displayof)
        return width


def _room(cards) -> float:
    """What the cards below a line take, in line heights."""
    return sum(card_height(c.picture.want, False, 100) / 100 + 0.2 for c in cards if not c.behind)


def _by_line(cards) -> dict[int, list]:
    out: dict[int, list] = {}
    for card in cards:
        out.setdefault(card.at, []).append(card)
    return out


def _fitting(pick, rows: int, cards: dict[int, list]) -> tuple[list, int]:
    """What `pick` gives for as many rows as, with the cards at these lines,
    fill no more than `rows`."""
    found = pick(rows)
    for fewer in range(rows - 1, 0, -1) if cards else ():
        if len(found[0]) + sum(_room(cards.get(n.number, ())) for n in found[0]) <= rows:
            break
        found = pick(fewer)
    return found


def _folded(lines, current, pick, cards, room, font, width, indent) -> tuple:
    """(lines, current, folds) with the folded lines (number: pieces) and as
    many lines as fit in `room` rows, with their folds and cards."""

    def folds_of(lines: list) -> dict:
        out = {}
        for line in lines:
            pieces = stage.fold(line.text, font.measure, width, indent)
            if len(pieces) > 1:
                out[line.number] = pieces
        return out

    def rows(lines: list, folds: dict) -> float:
        return sum(len(folds.get(n.number, (0,))) + _room(cards.get(n.number, ())) for n in lines)

    folds, shown = folds_of(lines), len(lines)
    while shown > 1 and rows(lines, folds) > room:
        shown -= 1
        lines, current = pick(shown)
        folds = folds_of(lines)
    return lines, current, folds


class Projection:
    def __init__(
        self, host, theme: dict = DARK, on_close=None, look: stage.Look | None = None
    ) -> None:
        self.host = host
        self.theme = self.editor_theme = theme  # the projection may have a theme of its own
        self.on_close = on_close
        self.rows = ROWS_DEFAULT
        self.fullscreen = False
        self.pixels = 0
        self.mode = 0
        self.lines: list[stage.PublicLine] = []
        self._seen: tuple | None = None  # what the text layer shows
        self._seen_lit: tuple = ()
        self._seen_clock = ""
        self._seen_log: tuple | None = None  # what the log areas show
        self._seen_osc: tuple | None = None  # what the OSC areas show
        self._line_fonts: dict[str, tkfont.Font] = {}  # kept: Tk drops a font nobody holds
        self._owned: set = set()  # in a session: whose name stands at their panel
        self._names: dict = {}  # … and the names
        self._blocks: list[tuple] = []  # (tab key, lines, layout) of every code area drawn
        self._cards: dict[tuple, tuple] = {}  # (area, picture): (its drawing, canvas item)
        self._cards_kept: set[tuple] = set()  # … those the drawing under way has used
        self._visuals: dict[int, tuple] = {}  # tab id: the editor's cards (visuals_view.Shown)
        self._osc_wanted = False  # an area shows the OSC stream
        self._area_path = ""  # the picture of an "image" area
        self._area_source = None
        self._area_image = None
        self._area_for: tuple | None = None
        self._area_slides: list[str] = []  # a folder in the "image" area: its pictures
        self._area_file = ""  # the one shown
        self._area_at: int | None = None
        self._area_frame = None  # Pillow: what the area shows now, for a fade
        self._area_fade: tuple | None = None
        self._md_images: dict[tuple, object] = {}  # pictures of the Markdown area
        # (left, tops, line height, font, right, folds, indent) of the text
        self._layout: tuple | None = None
        self._size = (0, 0)
        self._resized = 0.0  # when the window last changed its size
        self._image_late = False  # the picture still has the old size
        self._flash: tuple[int, int] | None = None
        self._cued: dict[int, frozenset[int]] = {}  # tab id: its cued players' lines
        self._closed = False
        self._failed = False  # an error in a frame was reported
        self._source: tk.PhotoImage | None = None  # the picture as loaded
        self._picture: str | None = None  # its path; "" = none
        self._logo = None  # Pillow: name and mark for the corner of our own paper
        self._ours = False  # the picture is one of our papers with the logo
        self._front_logo = None  # (key, PhotoImage) of the logo over everything
        self._slides: list[str] = []  # the slide show's pictures
        self._slide_at: int | None = None  # the one shown
        self._fade: tuple | None = None  # (old picture, start, seconds) while fading
        self._image: tk.PhotoImage | None = None  # scaled for the window
        self._image_for: tuple | None = None
        self._fitted = None
        self._family_for = ("", FONT_FAMILY)
        self._feed: camera.Feed | None = None  # reads the camera while it is shown
        self._camera_photo = None  # the Tk image the camera's pictures go into
        self._fonts: dict[tuple, _Font] = {}  # by their options: made once, not each frame
        self._publics: dict[tuple, list] = {}  # tokenized texts, see _public
        self._camera_round = False  # cut to the panel's round corners
        self._copies: videocopy.Copies | None = None  # light copies of videos
        self._video_for: tuple | None = None  # (asked, the file to play, ask again after)
        self._camera_mask = None  # ((size, radius), mask)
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
            ("<F5>", lambda: self.host.projection_key()),  # twice: closes
            ("<Key-m>", self.next_mode),
            ("<Key-f>", self.toggle_fullscreen),
            ("<F11>", self.toggle_fullscreen),
            ("<Shift-F5>", self.toggle_fullscreen),
            ("<Double-Button-1>", self.toggle_fullscreen),
            ("<Key-plus>", lambda: self.set_rows(self.rows - 2)),
            ("<Key-minus>", lambda: self.set_rows(self.rows + 2)),
            ("<Shift-F12>", lambda: self.host.toggle_record_window()),
        ):
            window.bind(sequence, lambda e, command=command: command())
        self.look = stage.Look()
        self.set_look(look or stage.look_from({"image": theme.get("image")}))
        self._tick()

    # --- settings ---------------------------------------------------------------

    def set_look(self, look: stage.Look) -> None:
        """Take new settings; works while the window is open."""
        self._take_theme(look.theme)
        self._drop_cards()  # they come back in its colours
        path, ours = stage.background_picture(look.image, self.theme["bg"], icon.ASSETS)
        slides = look.image.startswith(stage.SLIDES)
        if look.image != self.look.image or not slides:
            self._slides = stage.slide_files(look.image[len(stage.SLIDES) :]) if slides else []
            self._slide_at, self._fade = None, None
        if look.area_image != self.look.area_image or not self._area_slides:
            folder = look.area_image
            self._area_slides = stage.slide_files(folder) if os.path.isdir(folder) else []
            self._area_at, self._area_fade = None, None
        self.look = look
        if not slides:
            self._show_picture(path, ours)
        else:
            self._want_logo()
        try:  # needs a compositor; without one the window simply stays opaque
            self.window.attributes("-alpha", look.opacity / 100)
        except tk.TclError:
            pass
        self._focus: int | None = None  # a launch or a control move shown, not the cursor
        self._seen = None

    def _take_theme(self, name: str) -> None:
        """The look's own theme, or the editor's; on a change all is drawn anew."""
        theme = self.editor_theme
        if name:
            try:
                theme = load_theme(name, getattr(self.host, "theme_dir", None))
            except (OSError, ValueError, KeyError, TypeError):
                theme = self.editor_theme
        if theme == self.theme:
            return
        self.theme = theme
        self.window.configure(bg=theme["bg"])
        self.canvas.configure(bg=theme["bg"])
        self._publics.clear()
        self._picture = None  # our paper depends on the background colour
        self._seen = self._seen_log = self._seen_osc = None
        self._seen_clock = ""

    def _show_picture(self, path: str, ours: bool = False) -> None:
        if path != self._picture or (path and self._source is None):
            self._source, self._image, self._image_for = None, None, None
            self._picture = path
            if path:
                self._source = self._load(path)
        self._ours = ours
        self._want_logo()

    def _want_logo(self) -> None:
        """Our name and mark: in our paper's corner (put in by Pillow, wherever
        the cut falls), or in front of everything on any background."""
        look = self.look
        wanted = look.logo != "none" and (look.logo_front or self._ours)
        if wanted and self._logo is None:
            logo = self._load(str(WALLPAPER_LOGO), alpha=True)
            self._logo = logo if not isinstance(logo, tk.PhotoImage) else None
        elif not wanted:
            self._logo = None

    # --- slide show ---------------------------------------------------------------

    def _next_slide(self, now: float) -> None:
        """A new picture when its bar has come; the old one kept for the fade."""
        self._next_area_slide(now)
        if not self._slides:
            if self.look.image.startswith(stage.SLIDES) and self._picture:
                self._show_picture("")  # the folder is empty or gone
            return
        clock = getattr(self.host, "_clock_state", None) or {}
        bar = stage.slide_bar(clock, now)
        index = stage.slide_index(bar, len(self._slides), self.look.slide_bars)
        if index == self._slide_at:
            return
        first = self._slide_at is None
        self._slide_at = index
        old = self._fitted if self._image is not None else None
        seconds = stage.fade_seconds(self.look.slide_fade, clock.get("bpm"))
        self._show_picture(self._slides[index])
        self._seen = None  # drawn anew with the new picture
        if not first and old is not None and seconds > 0 and pillow() is not None:
            self._fade = (old, now, seconds)

    def _next_area_slide(self, now: float) -> None:
        if not self._area_slides:
            return
        clock = getattr(self.host, "_clock_state", None) or {}
        bar = stage.slide_bar(clock, now)
        index = stage.slide_index(bar, len(self._area_slides), self.look.slide_bars)
        if index == self._area_at:
            return
        first = self._area_at is None
        self._area_at = index
        old = self._area_frame
        self._area_file = self._area_slides[index]
        self._area_image = None  # made again for the new picture
        self._seen = None
        seconds = stage.fade_seconds(self.look.slide_fade, clock.get("bpm"))
        if not first and old is not None and seconds > 0:
            self._area_fade = (old, now, seconds)

    def _area_fade_step(self, now: float) -> None:
        if self._area_fade is None:
            return
        old, start, seconds = self._area_fade
        new, image = self._area_frame, self._area_image
        if new is None or image is None or new is old or new.size != old.size:
            if new is not None and new is not old:
                self._area_fade = None
            return
        amount = (now - start) / seconds
        if amount >= 1:
            self._area_fade = None
            image.paste(new)
            return
        image.paste(pillow()[0].blend(old, new, max(0.0, amount)))

    def _fade_step(self, now: float) -> None:
        """Mix the old picture into the new one, a step every frame of the fade."""
        if self._fade is None:
            return
        old, start, seconds = self._fade
        new, image = self._fitted, self._image
        if new is None or image is None or new is old or new.size != old.size:
            if new is not None and new is not old:
                self._fade = None  # another size: no fade, the new one stands
            return
        amount = (now - start) / seconds
        if amount >= 1:
            self._fade = None
            image.paste(new)
            return
        image.paste(pillow()[0].blend(old, new, max(0.0, amount)))

    def _load(self, path: str, alpha: bool = False):
        """A Pillow image, a Tk image, or None: a broken picture is no picture."""
        pil = pillow()
        try:
            if pil is not None:
                picture = pil[0].open(path)
                picture.load()
                return picture.convert("RGBA" if alpha else "RGB")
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
        self._camera_off()
        self._drop_cards()
        # Let go of the pictures here, in the GUI thread: left to the garbage
        # collector they could be freed in another thread, which aborts Tcl.
        self._image = self._source = self._fitted = self._logo = self._fade = None
        self._area_source = self._area_image = self._area_frame = self._area_fade = None
        self._camera_photo = None
        self._fonts.clear()  # Tk fonts too are freed here, in the GUI thread
        self.window.destroy()
        if self.on_close is not None:
            self.on_close()

    def _drop_cards(self, kept=frozenset()) -> None:
        for key in [key for key in self._cards if key not in kept]:
            drawing, item = self._cards.pop(key)
            self.canvas.delete(item)
            drawing.card.drop_twin(drawing)

    def _public(self, text: str, synths, tokenize=None) -> list:
        """The tokenized lines of a text; a cursor move keeps the text, so the
        last few are kept (one per tab shown). Nobody may change them.
        `tokenize`: the tab's language's (.scd), else Python's."""
        key = (text, frozenset(synths), tokenize)
        if key not in self._publics:
            if len(self._publics) >= 8:
                self._publics.clear()
            self._publics[key] = stage.public_lines(text, synths, tokenize)
        return self._publics[key]

    def _font(self, **options) -> _Font:
        """The font with these options, made the first time it is asked for."""
        key = tuple(sorted(options.items()))
        if key not in self._fonts:
            if len(self._fonts) >= FONTS_MAX:  # resizing the window makes new sizes
                self._fonts.clear()
            self._fonts[key] = _Font(**options)
        return self._fonts[key]

    # --- input from the app -------------------------------------------------------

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
            self.canvas.tag_raise("logo")  # whatever was drawn last: a logo in front stays on top
        except Exception as exc:  # one bad frame must not freeze the picture
            if self._closed:
                return
            if not self._failed:  # once: this may repeat 30 times a second
                self._failed = True
                self.host.log(f"caw: projection: {exc!r}\n")
        try:
            self.window.after(TICK_MS, self._tick)
        except tk.TclError:
            pass  # the window is gone

    def refresh(self) -> None:
        tab = self.host.tab
        now = time.monotonic()
        self._next_slide(now)
        text = tab.get_text() if tab is not None else ""
        cursor = tab.follow_line if tab is not None else 1
        # a pad's block or a control's line, until the editor moves (settings: follows)
        self._focus = None
        if tab is not None and not tab.show_authors:
            editor = getattr(self.host, "projection_editor", None)
            if editor is not None:
                self._focus = stage.focus_line(
                    self.look, getattr(self.host, "stage_focus", None), tab, editor(tab)
                )
        # the caret: (line, column) of the current tab's cursor, when nobody else's show
        caret = tab._cursor() if tab is not None and self.look.cursor else None
        selection = None  # what is selected in the editor, shown as there
        if tab is not None and tab.text.tag_ranges("sel"):
            selection = (position(tab.text, "sel.first"), position(tab.text, "sel.last"))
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
        cued_names = getattr(self.host, "cued_names", set())
        self._cued = {id(t): stage.cued_lines(t.players, cued_names) for t in shown}
        self._want_osc(any(a.kind == "osc" for a in areas))
        markdown = self._markdown_key() if any(a.kind == "markdown" for a in areas) else None
        # layers, each drawn again only when its own part changed: notes and
        # the clock change all the time, the text only when someone types
        seen = (
            text,
            cursor,
            caret,
            selection,
            size,
            self.mode,
            self.rows,
            self._focus,
            self._flash,
            edits,
            self.look,
        )
        self._visuals = {id(t): t.cards.shown() for t in shown}
        seen += (tuple(self._visuals.items()),)
        seen += (everyone, markdown, tabs_seen, tuple(self._cued.items()))
        if seen != self._seen:
            self._seen, self._seen_lit, self._seen_clock = seen, lit, clock
            publics = {
                id(t): self._public(
                    text if t is tab else t.get_text(), t.highlighter.synths, t.highlighter.tokenize
                )
                for t in shown
            }
            for t in shown:  # a text file: in the text colour, no syntax colours
                if getattr(t, "plain", False):
                    publics[id(t)] = [line._replace(tokens=[]) for line in publics[id(t)]]
            self._names = dict(people)
            self._draw_areas(areas, sources, publics, cursor, colour, everyone, caret, selection)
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
        self._draw_camera(self._camera_place(areas, size))
        self._fade_step(now)
        self._area_fade_step(now)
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
        self,
        areas,
        sources: list,
        publics: dict,
        cursor: int,
        colour,
        everyone: tuple,
        caret: tuple[int, int] | None = None,
        selection=None,
    ) -> None:
        """The picture with its panels, then what each area shows: a code
        area its tab (`sources`, one per code area; `publics` their lines)."""
        canvas = self.canvas
        canvas.delete("code")
        self._cards_kept = set()
        self._blocks, self._layout, self.lines = [], None, []
        self._owned = set()  # whose name stands at their panel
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
                if person is None and own and self._focus is not None:
                    focuses = [("me", self._focus)]  # a launch or a control: there
                elif person is None and source is not None:
                    scroll = source.view_lines()
                self._draw_code(
                    area.box, public, focuses, colour, everyone if own else (), main,
                    scroll=scroll, own=own, key=id(source),
                    caret=caret if own and person is None and not everyone else None,
                    selection=selection if own and person is None and not everyone else None,
                )  # fmt: skip
                if person is not None:
                    self._draw_owner(area.box, person)
                main = False
            elif area.kind == "markdown":
                self._draw_markdown(area.box)
            elif area.kind == "image":
                self._draw_area_image(area.box)
        self._drop_cards(self._cards_kept)
        canvas.tag_raise("code")
        canvas.tag_raise("text")  # above every bar and box, also those of later lines
        canvas.tag_raise("cursor")  # the tags at the cursors over the text
        canvas.tag_raise("logo")  # a logo in front: over everything

    def _draw_owner(self, box: stage.Box, person: stage.Person) -> None:
        """Whose area it is: their short tag in their colour and their name,
        at the top left of the panel, in the margin over the code."""
        x, y, w, h = box
        pad = max(12, int(min(w, h) * 0.05))  # as the code's (_draw_code)
        pixels = max(9, min(int(pad * 0.6), int(min(w, h) * 0.035)))
        font = self._font(family=self.family, size=-pixels)
        bold = self._font(family=self.family, size=-pixels, weight="bold")
        self._line_fonts["owner"], self._line_fonts["owner_bold"] = font, bold
        size = font.metrics("linespace")
        left, middle = x + pad, y + pad / 2
        width = bold.measure(person.short) + 10
        tags = ("code", "cursor", "owner")
        self.canvas.create_rectangle(
            left, middle - size / 2, left + width, middle + size / 2, fill=person.colour,
            width=0, tags=tags,
        )  # fmt: skip
        self.canvas.create_text(
            left + width / 2, middle, text=person.short, fill=self.theme["bg"], font=bold,
            tags=tags,
        )  # fmt: skip
        name = self._names.get(person.key, "")
        if name:
            self.canvas.create_text(
                left + width + 6, middle, text=name, fill=self.theme["muted"], font=font,
                anchor="w", tags=tags,
            )  # fmt: skip
        self._owned.add(person.key)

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
            "h1": self._font(family=family, size=-int(base * 1.9), weight="bold"),
            "h2": self._font(family=family, size=-int(base * 1.5), weight="bold"),
            "h3": self._font(family=family, size=-int(base * 1.2), weight="bold"),
            "p": self._font(family=family, size=-base),
            "b": self._font(family=family, size=-base, weight="bold"),
            "i": self._font(family=family, size=-base, slant="italic"),
            "code": self._font(family=FONT_FAMILY, size=-int(base * 0.9)),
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
        pixels = self.look.font_size or max(10, int(min(self._size) * 0.02))
        font = self._font(family=self.family, size=-pixels)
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

    def _draw_background(self, areas) -> None:
        """The picture over the whole window and the areas as panels floating
        on it: rounded, tinted with the panel colour, the picture blurred
        behind them if asked.

        The panels are drawn into the picture with Pillow (smooth, and cheap:
        nothing see-through is mixed again per frame). Over a camera
        wallpaper, which moves, a panel is a dot pattern (a Tk stipple, cheap
        too); true see-through over what moves would cost a mix per pixel per
        frame. The panel style "dots" asks for that pattern always."""
        canvas, look, theme = self.canvas, self.look, self.theme
        canvas.delete("image", "panel")
        self._draw_front_logo()
        width, height = self._size
        boxes = [area.box for area in areas]
        panel = theme["panel"]
        # a camera wallpaper moves: panels over it are dotted
        wallpaper = stage.camera_place(look) == "wallpaper"
        dots = look.panel_style == "dots" or wallpaper
        source = None if wallpaper else self._source  # the camera takes the picture's place
        pil = pillow() if not isinstance(source, tk.PhotoImage) else None
        if source is not None and pil is not None and min(width, height) > 1:
            tint = 0 if dots else look.panel_opacity  # blur stays in the picture
            wanted = ((width, height), look.image_dim, tuple(boxes), tint, look.panel_radius,
                      look.panel_blur, panel, self._picture, look.logo,
                      look.logo_size, look.logo_front, self._logo is not None)  # fmt: skip
            # scaling is slow: while the window is dragged the old picture stays
            self._image_late = (
                self._image_for != wanted
                and self._image is not None
                and time.monotonic() - self._resized < RESIZE_REST
            )
            if self._image_for != wanted and not self._image_late:
                self._image_for = wanted
                self._fitted = floating.compose(
                    self._source,
                    (width, height),
                    boxes,
                    look,
                    panel,
                    theme["bg"],
                    tint,
                    logo=self._logo,
                )
                self._image = pil[2].PhotoImage(self._fitted, master=self.window)
            if self._image is not None:
                canvas.create_image(0, 0, image=self._image, anchor="nw", tags="image")
            if not dots:
                self._stack()
                return
        elif isinstance(source, tk.PhotoImage):  # Tk alone: the picture in whole steps
            self._draw_plain_picture(width, height)
        dotted = dots or source is not None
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
        place = stage.camera_place(look)
        if place == "wallpaper":
            return (0, 0, size[0], size[1])
        if place == "panel":
            for area in areas:
                if area.kind == "camera":
                    x, y, w, h = area.box
                    if look.camera_fit == "cover" and pillow() is not None:
                        return area.box  # the whole panel, its corners cut round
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
        source = look.camera_device
        if look.camera_video:  # a light copy once ffmpeg has made it
            if self._copies is None:
                self._copies = videocopy.Copies()
            need = videocopy.needed_height((w, h), look.camera_rotate)
            key = (look.camera_video, need, look.camera_fps)
            now = time.monotonic()
            if self._video_for is None or self._video_for[0] != key or now > self._video_for[2]:
                path = self._copies.path(*key)
                self._video_for = (key, path, now + 1.0)  # the cache is asked once a second
            source = self._video_for[1]
        if self._feed is None or (self._feed.source, self._feed.loop) != (source, look.camera_loop):
            self._camera_off()
            self._feed = camera.Feed(source, view, look.camera_fps, loop=look.camera_loop)
            self._feed.start()
        else:
            self._feed.set_view(view, look.camera_fps)
        wallpaper = stage.camera_place(look) == "wallpaper"
        self._camera_round = not wallpaper and look.camera_fit == "cover"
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
            canvas.tag_lower("camera_picture")  # under the panels
        elif canvas.find_withtag("panel"):
            canvas.tag_raise("camera_picture", "panel")  # on its panel, under the text

    def _camera_picture(self, size: tuple[int, int], rgb: bytes) -> None:
        """The pixels into the Tk image (GUI thread): with Pillow they are
        pasted into the image that is already shown, without it Tk reads a PPM."""
        pil = pillow()
        photo = self._camera_photo
        if pil is not None:
            picture = pil[0].frombuffer("RGB", size, rgb, "raw", "RGB", 0, 1)
            if self._camera_round:  # in a panel it fills: the panel's round corners
                key = (size, self.look.panel_radius)
                if self._camera_mask is None or self._camera_mask[0] != key:
                    self._camera_mask = (key, floating.round_mask(size, self.look.panel_radius))
                picture = picture.convert("RGBA")
                picture.putalpha(self._camera_mask[1])
            if photo is not None and getattr(photo, "_jam_size", None) == (size, picture.mode):
                photo.paste(picture)
                return
            photo = pil[2].PhotoImage(picture, master=self.window)
            photo._jam_size = (size, picture.mode)
        else:
            if photo is None:
                photo = tk.PhotoImage(master=self.window)
            photo.configure(data=camera.ppm(*size, rgb), format="PPM")
        if photo is not self._camera_photo:
            self._camera_photo = photo
            self.canvas.itemconfigure("camera_picture", image=photo)

    def _stack(self) -> None:
        """From the bottom: the picture, the panels, the rest; a logo in
        front over all."""
        canvas = self.canvas
        canvas.tag_lower("panel")
        canvas.tag_lower("image")
        canvas.tag_raise("logo")

    def _draw_front_logo(self) -> None:
        canvas, look = self.canvas, self.look
        canvas.delete("logo")
        pil = pillow()
        if not look.logo_front or self._logo is None or pil is None:
            self._front_logo = None
            return
        key = (self._size, look.logo, look.logo_size)
        if self._front_logo is None or self._front_logo[0] != key:
            small, place = floating.sized_logo(self._logo, self._size, look.logo, look.logo_size)
            photo = pil[2].PhotoImage(small, master=self.window)
            self._front_logo = (key, photo, place)
        _, photo, (x, y) = self._front_logo
        canvas.create_image(x, y, image=photo, anchor="nw", tags="logo")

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
        """An "image" area: its own picture, whole, in the middle of the panel;
        a folder there is a slide show like the wallpaper's."""
        path = self._area_file if self._area_slides else self.look.area_image
        if path != self._area_path:
            self._area_path, self._area_source, self._area_image = path, None, None
            if path:
                self._area_source = self._load(path)
        if self._area_source is None:
            return
        x, y, w, h = box
        pil = pillow() if not isinstance(self._area_source, tk.PhotoImage) else None
        cover = pil is not None and self.look.area_fit == "cover"
        pad = 0 if cover else max(12, int(min(w, h) * 0.05))
        size = (max(1, w - 2 * pad), max(1, h - 2 * pad))
        wanted = (size, cover, self.look.panel_radius)
        if self._area_for != wanted or self._area_image is None:
            self._area_for = wanted
            if pil is not None:
                if cover:  # the whole panel, cut to fit, in the panel's shape
                    frame = pil[1].fit(self._area_source, size, pil[0].Resampling.LANCZOS)
                    frame = frame.convert("RGBA")
                    frame.putalpha(floating.round_mask(size, self.look.panel_radius))
                else:
                    picture = pil[1].contain(self._area_source, size, pil[0].Resampling.LANCZOS)
                    # the whole place, see-through around the picture: two of
                    # them can be mixed for a fade whatever their shapes
                    frame = pil[0].new("RGBA", size, (0, 0, 0, 0))
                    frame.paste(picture, ((size[0] - picture.width) // 2,
                                          (size[1] - picture.height) // 2))  # fmt: skip
                self._area_frame = frame
                self._area_image = pil[2].PhotoImage(frame, master=self.window)
            else:
                self._area_frame = None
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
        caret: tuple[int, int] | None = None,
        selection=None,
    ) -> None:
        """Code in an area: the lines around the focuses (a cursor, or in a
        session one person's), everyone's caret, tag and selection on them.
        With `scroll` (the editor's first and last visible line) the lines
        are those the editor shows. `own`: the current tab's (its cursor and
        flashes show); `key`: whose notes light up here.
        `main`: the area whose lines are `self.lines` (what the tests read).
        The editor's cards stand at their lines too and take room as there: the
        area then shows fewer lines."""
        cards = _by_line(self._visuals.get(key, ()))

        def raw(rows: int) -> tuple[list, int]:
            if scroll is not None:
                return stage.scrolled(public, *scroll, focuses[0][1] if own else None, rows)
            shown, row, _panes = stage.views(public, focuses, rows)
            return shown, row

        def pick(rows: int) -> tuple[list, int]:
            return _fitting(raw, rows, cards)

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
        font = self._font(family=family, size=-pixels)
        # shrink: smaller letters; cut: _draw_line ends a line at the edge;
        # fold: on in the next row, indented
        mode = self.look.long_lines
        indent = font.measure("    ") if mode == "fold" else 0
        folds: dict = {}
        if mode == "shrink":
            lines, current, pixels, font, line_height = self._shrunk(
                lines, current, pick, pixels, font, line_height, (usable_w, usable_h), wanted
            )
        elif mode == "fold":  # folded lines take more rows: fewer lines fit
            room = max(1, int(usable_h // line_height))
            lines, current, folds = _folded(
                lines, current, pick, cards, room, font, usable_w, indent
            )
        if main:
            self.lines = lines
        self.pixels = pixels  # letter height as drawn
        right = left + usable_w
        heights = [len(folds.get(line.number, (0,))) for line in lines]
        rooms = [_room(cards.get(line.number, ())) for line in lines]
        tops = [
            top + line_height * (sum(heights[:row]) + sum(rooms[:row])) for row in range(len(lines))
        ]
        layout = (left, tops, line_height, font, right, folds, indent)
        self._blocks.append((key, lines, layout))
        if main:
            self._layout = layout
        for row, line in enumerate(lines):
            y = tops[row]
            flashing = (
                own and self._flash is not None and self._flash[0] <= line.number <= self._flash[1]
            )
            if flashing or (row == current and self.look.cursor):
                canvas.create_rectangle(
                    x0 + pad // 3,
                    y,
                    x0 + width - pad // 3,
                    y + line_height * heights[row],
                    fill=theme["flash" if flashing else "current_line"],
                    width=0,
                    tags="code",
                )
            self._draw_selections(line, y, layout, selection, everyone)
            dim = line.number in self._cued.get(key, ())
            self._draw_rows(line, layout, y, colour, dim)
            if line.number in cards:
                self._cards_at(cards[line.number], line, layout, y, top + usable_h)
        self._draw_cursors(everyone, lines, layout)
        self._draw_caret(caret, lines, layout)

    def _shrunk(self, lines, current, pick, pixels, font, line_height, room, wanted) -> tuple:
        """Smaller letters until the widest line fits the panel's width (`room`:
        width and height); smaller letters keep their line spacing, and more
        lines come in. (lines, current, pixels, font, line height)."""
        usable_w, usable_h = room
        for _ in range(6):
            widest = max(font.measure(line.text) for line in lines) or 1
            if widest <= usable_w or pixels <= 6:
                break
            pixels = max(6, int(pixels * usable_w / widest))
            font = self._font(family=self.family, size=-pixels)
            line_height = pixels / LINE_FILL
            rows = stage.rows_for(usable_h, int(line_height) + 1)
            lines, current = pick(max(wanted, rows))
        return lines, current, pixels, font, line_height

    def _draw_rows(self, line, layout: tuple, y: float, colour, dim: bool) -> None:
        """A line on its rows: one, or a row per piece of a folded line."""
        left, _tops, line_height, font, right, _folds, indent = layout
        for i, piece in enumerate(self._pieces(layout, line)):
            middle = y + line_height * (i + 0.5)
            start = left + (indent if i else 0)
            self._draw_line(line, start, right, middle, font, colour, dim, piece)

    def _cards_at(self, cards: list, line, layout: tuple, y: float, bottom: float) -> None:
        """A line's cards, after its last row (a folded line's too)."""
        left, _tops, line_height, font, right, _folds, indent = layout
        pieces = self._pieces(layout, line)
        first = pieces[-1][0]
        end = left + (indent if len(pieces) > 1 else 0) + font.measure(line.text[first:])
        area = (left, y + line_height * (len(pieces) - 1), right, bottom)
        self._draw_cards(cards, area, end, line_height, font)

    def _draw_cards(self, cards: list, area: tuple, end: float, line_height: float, font) -> None:
        """A line's cards, below it or behind its `end`. `area`: left and top
        of the line, right and bottom of the panel; what does not fit in is
        narrower, or left out."""
        left, y, right, bottom = area
        char = font.measure("0")
        below, behind = y + line_height, end + 2 * char
        for shown in cards:
            picture = shown.picture
            height = card_height(picture.want, shown.behind, line_height)
            x, top = (behind, y + 2) if shown.behind else (left, below + GAP)
            beat = beat_width(picture.want, shown.behind, char)
            beat = min(beat, (right - x) / picture.span)
            if beat * picture.span < 4 * char or top + height > bottom + 1:
                continue
            key = (len(self._blocks), picture)
            if key not in self._cards:
                drawing = picture.twin(self.canvas, self.theme)
                item = self.canvas.create_window(x, top, anchor="nw", window=drawing.canvas)
                self._cards[key] = (drawing, item)
            drawing, item = self._cards[key]
            self._cards_kept.add(key)
            self.canvas.coords(item, x, top)
            drawing.show(height, beat, shown.colour, shown.playing, shown.motion)
            if shown.behind:
                behind += round(picture.span * beat) + char
            else:
                below += line_height * _room((shown,))

    def _draw_selections(self, line, y: float, layout: tuple, selection, everyone) -> None:
        """Behind a line: one's own selection as in the editor, and what
        others in a session have selected, pale in their colour; never past
        the panel's edge (cut), on each row of a folded line."""
        line_height = layout[2]
        marks = [(selection, self.theme["select"])]
        marks += [(p.selection, blend(p.colour, self.theme["bg"], 0.7)) for p in everyone]
        for chosen, fill in marks:
            part = stage.columns_in(chosen, line.number, len(line.text))
            if part is None:
                continue
            for x0, x1, top in self._spans(layout, line, y, *part):
                self.canvas.create_rectangle(
                    x0,
                    top + 1,
                    x1,
                    top + line_height - 1,
                    fill=fill,
                    width=0,
                    tags=("code", "selection") if chosen is selection else "code",
                )

    def _pieces(self, layout: tuple, line) -> list[tuple[int, int]]:
        """The rows a line takes: its folds, else the whole line in one."""
        return layout[5].get(line.number) or [(0, len(line.text))]

    def _spans(self, layout: tuple, line, y: float, start: int, end: int) -> list[tuple]:
        """(left, right, top) of columns `start`..`end` of a line drawn at
        `y`, a piece per row it folds into, none past the panel's edge."""
        left, _tops, line_height, font, right, _folds, indent = layout
        out = []
        for i, (first, last) in enumerate(self._pieces(layout, line)):
            a, b = max(start, first), min(end, last)
            if a >= b:
                continue
            x = left + (indent if i else 0)
            x0 = x + font.measure(line.text[first:a])
            if x0 < right:
                x1 = min(right, x + font.measure(line.text[first:b]))
                out.append((x0, x1, y + i * line_height))
        return out

    def _at(self, layout: tuple, line, y: float, col: int) -> tuple[float, float] | None:
        """(x, top) of column `col` of a line drawn at `y`; None if it lies
        in the part cut off."""
        left, _tops, line_height, font, right, _folds, indent = layout
        col = min(col, len(line.text))
        pieces = self._pieces(layout, line)
        for i, (first, last) in enumerate(pieces):
            if first <= col < last or i == len(pieces) - 1:
                x = left + (indent if i else 0) + font.measure(line.text[first:col])
                return None if x > right else (x, y + i * line_height)
        return None

    def _draw_caret(self, caret, lines: list, layout: tuple) -> None:
        """One's own cursor, a bar as in the editor (in a session everyone's
        come with their tags instead)."""
        if caret is None:
            return
        tops, line_height = layout[1], layout[2]
        for row, line in enumerate(lines):
            if line.number == caret[0]:
                spot = self._at(layout, line, tops[row], caret[1])
                if spot is None:  # in the part cut off
                    return
                x, y = spot
                width = max(2, int(line_height / 14))
                self.canvas.create_line(
                    x, y + 2, x, y + line_height - 2,
                    fill=self.theme["fg"], width=width, tags=("code", "cursor", "caret"),
                )  # fmt: skip
                return

    def _draw_line(
        self, line, left: float, right: float, middle: float, font, colour, dim: bool = False,
        part: tuple[int, int] | None = None,
    ) -> None:  # fmt: skip
        """One line of code in its colours, or the `part` of it on one row of
        a folded line (drawn from `left`); nothing reaches past `right` (the
        next panel): a run that would is cut, with an ellipsis. `dim`: a cued
        player's, faded towards the background."""
        first, last = part or (0, len(line.text))
        for start, end, syntax in self._segments(line, colour is None):
            start, end = max(start, first), min(end, last)
            if start >= end or not line.text[start:end].strip():
                continue
            x = left + font.measure(line.text[first:start])
            if x >= right:
                break
            piece = line.text[start:end].rstrip()  # blanks at the end take no room
            if x + font.measure(piece) > right:
                while piece and x + font.measure(piece + "…") > right:
                    piece = piece[:-1]
                piece += "…"
            fill = colour or syntax
            if dim and fill.startswith("#") and len(fill) == 7:
                fill = blend(fill, self.theme["bg"], stage.CUE_DIM)
            self.canvas.create_text(
                x,
                middle,
                text=piece,
                fill=fill,
                font=font,
                anchor="w",
                tags=("code", "text"),
            )

    def _draw_cursors(self, everyone: tuple, lines: list, layout: tuple) -> None:
        """A caret and the short tag at everyone's cursor, in their colour."""
        if not everyone:
            return
        canvas, theme = self.canvas, self.theme
        tops, line_height = layout[1], layout[2]
        small = self._font(family=self.family, size=-max(9, int(self.pixels * 0.42)), weight="bold")
        self._cursor_font = small
        rows = {line.number: (row, line) for row, line in enumerate(lines)}
        for person in everyone:
            number, col = person.cursor
            if number not in rows:
                continue  # out of the picture
            row, line = rows[number]
            spot = self._at(layout, line, tops[row], col)
            if spot is None:  # in the part cut off
                continue
            x, y = spot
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
        for key, lines, layout in self._blocks:
            tops, line_height = layout[1], layout[2]
            rows = {line.number: (row, line) for row, line in enumerate(lines)}
            for number, start, end in spans.get(key, ()):
                if number in rows:
                    row, line = rows[number]
                    for x0, x1, y in self._spans(layout, line, tops[row], start, end):
                        canvas.create_rectangle(
                            x0,
                            y + 2,
                            x1,
                            y + line_height - 2,
                            fill=self.look.note_colour or self.theme["note"],
                            width=0,
                            tags=("code", "lit"),
                        )
        if canvas.find_withtag("text"):
            canvas.tag_lower("lit", "text")

    def _draw_people(self, everyone: tuple, people, width: int, height: int) -> None:
        """Who is in the session and has no panel of their own (bottom left):
        each short tag in its colour, and the name it stands for. The others'
        stand at their panels (_draw_owner)."""
        canvas = self.canvas
        canvas.delete("people")
        if not everyone or "code" not in self.mode_name:
            return
        names = dict(people)
        left, top = int(width * MARGIN), int(height * MARGIN)
        font = self._font(family=self.family, size=-max(12, height // 36))
        bold = self._font(family=self.family, size=-max(12, height // 36), weight="bold")
        self._people_fonts = (font, bold)
        size, x, y = font.metrics("linespace"), left, height - top // 2 - 4
        for person in everyone:
            if person.key in self._owned:
                continue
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

    def shown_text(self) -> list[str]:
        return [line.text for line in self.lines] if "code" in self.mode_name else []
