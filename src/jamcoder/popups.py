"""Small floating windows: the completion list and the search palettes."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from dataclasses import dataclass

from .highlight import START, tokenize_line
from .language import Item
from .snippets import search
from .theme import DARK, FONT_FAMILY, UI_FONT_SIZE, blend

MAX_ROWS = 10


def fit_on_screen(
    x: int, y: int, size: tuple[int, int], above: int, screen: tuple[int, int]
) -> tuple[int, int]:
    """Top-left corner for a popup wanted at (x, y), just below a line whose top
    is `above`: moved left at the right edge, put above the line at the bottom."""
    width, height = size
    x = max(0, min(x, screen[0] - width))
    if y + height > screen[1]:
        y = max(0, above - height - 2)
    return x, y


def place_popup(window: tk.Toplevel, x: int, y: int, above: int) -> None:
    """Show `window` at (x, y) or, where that would leave the screen, nearby."""
    window.wm_geometry(f"+{x}+{y}")  # where it is wanted, so it does not show at 0,0
    window.update_idletasks()
    size = (window.winfo_reqwidth(), window.winfo_reqheight())
    screen = (window.winfo_screenwidth(), window.winfo_screenheight())
    fitted = fit_on_screen(x, y, size, above, screen)
    if fitted != (x, y):
        window.wm_geometry(f"+{fitted[0]}+{fitted[1]}")


def _listbox(parent: tk.Misc, theme: dict, font, **options) -> tk.Listbox:
    return tk.Listbox(
        parent,
        bg=theme["panel"],
        fg=theme["fg"],
        selectbackground=theme["select"],
        selectforeground=theme["fg"],
        font=font,
        borderwidth=0,
        highlightthickness=1,
        highlightbackground=theme["scroll"],
        activestyle="none",
        exportselection=False,
        **options,
    )


def _select(box: tk.Listbox, row: int) -> None:
    box.selection_clear(0, "end")
    if box.size():
        row = max(0, min(box.size() - 1, row))
        box.selection_set(row)
        box.see(row)


def _selected(box: tk.Listbox) -> int | None:
    rows = box.curselection()
    return rows[0] if rows else None


class CompletionPopup:
    """List under the cursor. It never takes the focus: the editor keeps the
    keyboard and forwards Up, Down, Tab and Enter while the list is open."""

    def __init__(self, text: tk.Text, theme: dict = DARK) -> None:
        self.text = text
        self.theme = theme
        self.items: list[Item] = []
        self.start = "insert"
        self.window: tk.Toplevel | None = None
        self.box: tk.Listbox | None = None

    @property
    def visible(self) -> bool:
        return self.window is not None

    def show(self, start: str, items: list[Item]) -> None:
        """Open or refresh the list for the prefix that begins at index `start`."""
        box_at = self.text.bbox(start)
        if box_at is None and items:  # a line typed just now is not laid out yet
            self.text.update_idletasks()
            box_at = self.text.bbox(start)
        if not items or box_at is None:
            self.hide()
            return
        self.items, self.start = items, start
        if self.window is None:
            self.window = tk.Toplevel(self.text)
            self.window.wm_overrideredirect(True)
            self.box = _listbox(self.window, self.theme, self.text.cget("font"))
            self.box.pack()
            self.box.bind("<ButtonRelease-1>", lambda e: self.text.event_generate("<<Accept>>"))
        width = max(len(i.label) for i in items)
        rows = [f"{i.label:<{width}}  {i.detail}" if i.detail else i.label for i in items]
        self.box.delete(0, "end")
        self.box.insert("end", *rows)
        self.box.configure(
            height=min(MAX_ROWS, len(rows)), width=min(70, max(len(r) for r in rows) + 1)
        )
        _select(self.box, 0)
        top = self.text.winfo_rooty() + box_at[1]
        place_popup(self.window, self.text.winfo_rootx() + box_at[0], top + box_at[3] + 2, top)
        self.window.lift()

    def hide(self) -> None:
        if self.window is not None:
            self.window.destroy()
            self.window = self.box = None
            self.items = []

    def move(self, step: int) -> None:
        if self.box is not None:
            _select(self.box, ((_selected(self.box) or 0) + step) % len(self.items))

    @property
    def selected(self) -> Item | None:
        row = _selected(self.box) if self.box is not None else None
        return self.items[row] if row is not None else None


ROLL_SIZE = (320, 70)


class HelpPopup:
    """A few lines of help under the cursor; gone with the next key or click."""

    def __init__(self, text: tk.Text, theme: dict = DARK) -> None:
        self.text = text
        self.theme = theme
        self.window: tk.Toplevel | None = None
        self.shown = ""

    def show(self, index: str, message: str, bars: list | None = None) -> None:
        """`bars` are rectangles for a 320x70 picture under the text (piano roll)."""
        self.hide()
        box = self.text.bbox(index)
        if not message or box is None:
            return
        self.shown = message
        self.window = tk.Toplevel(self.text, bg=self.theme["panel"])
        self.window.wm_overrideredirect(True)
        if bars:
            self.picture = tk.Canvas(
                self.window,
                width=ROLL_SIZE[0],
                height=ROLL_SIZE[1],
                bg=self.theme["bg"],
                highlightthickness=0,
            )
            self.picture.pack(side=tk.BOTTOM, padx=8, pady=(0, 8), anchor="w")
            for x0, y0, x1, y1 in bars:
                self.picture.create_rectangle(x0, y0, x1, y1, fill=self.theme["knob"], width=0)
        tk.Label(
            self.window,
            text=message,
            bg=self.theme["panel"],
            fg=self.theme["fg"],
            font=(FONT_FAMILY, UI_FONT_SIZE),
            justify="left",
            wraplength=560,
            padx=8,
            pady=5,
            highlightthickness=1,
            highlightbackground=self.theme["scroll"],
        ).pack()
        top = self.text.winfo_rooty() + box[1]
        place_popup(self.window, self.text.winfo_rootx() + box[0], top + box[3] + 4, top)

    def hide(self) -> None:
        if self.window is not None:
            self.window.destroy()
            self.window = None
            self.shown = ""


class Palette:
    """Search field over a list of (label, value); Enter calls `on_pick(value)`.

    `actions` are further keys for the chosen entry, {keysym: function(value)};
    the palette closes first. `hint` is a line below the list that names them.
    `preview(value)` gives code shown below the list for the chosen entry."""

    def __init__(
        self,
        parent: tk.Misc,
        title: str,
        entries: list[tuple[str, object]],
        on_pick: Callable[[object], None],
        theme: dict = DARK,
        actions: dict[str, Callable[[object], None]] | None = None,
        hint: str = "",
        preview: Callable[[object], str] | None = None,
    ) -> None:
        self.entries = entries
        self.preview = preview
        self.code: tk.Text | None = None
        # wide enough for the longest entry, within reason
        columns = max(60, min(90, max((len(label) for label, _ in entries), default=0) + 2))
        self.on_pick = on_pick
        self.shown: list[tuple[str, object]] = []
        font = (FONT_FAMILY, UI_FONT_SIZE + 1)
        self.window = window = tk.Toplevel(parent, bg=theme["panel"], padx=8, pady=8)
        window.title(title)
        window.transient(parent)
        self.query = tk.StringVar()
        self.entry = tk.Entry(
            window,
            textvariable=self.query,
            bg=theme["bg"],
            fg=theme["fg"],
            insertbackground=theme["fg"],
            font=font,
            borderwidth=0,
            highlightthickness=1,
            highlightbackground=theme["scroll"],
            highlightcolor=theme["select"],
            width=columns,
        )
        self.entry.pack(fill=tk.X, pady=(0, 6), ipady=3)
        self.box = _listbox(window, theme, font, height=12, width=columns)
        self.box.pack(fill=tk.BOTH, expand=True)
        if preview is not None:
            self.code = tk.Text(
                window,
                height=6,
                width=columns,
                bg=theme["bg"],
                fg=theme["fg"],
                font=font,
                borderwidth=0,
                highlightthickness=0,
                padx=6,
                pady=4,
                wrap="none",
                takefocus=False,
                cursor="arrow",
            )
            for tag, colour in theme.get("syntax", {}).items():
                self.code.tag_configure(tag, foreground=colour)
            self.code.pack(fill=tk.X, pady=(6, 0))
            self.box.bind("<<ListboxSelect>>", lambda e: self._show_preview())
        self.query.trace_add("write", lambda *a: self.refresh())
        self.entry.bind("<Down>", lambda e: self.move(1))
        self.entry.bind("<Up>", lambda e: self.move(-1))
        self.entry.bind("<Return>", lambda e: self.accept())
        self.entry.bind("<Escape>", lambda e: self.close())
        self.box.bind("<ButtonRelease-1>", lambda e: self.accept())
        # the list may end up with the keyboard instead of the field: it works there, too
        self.box.bind("<Return>", lambda e: self.accept())
        self.box.bind("<Escape>", lambda e: self.close())
        self.box.bind("<Key>", self._type_in_list)
        for key, action in (actions or {}).items():
            for widget in (self.entry, self.box):
                widget.bind(f"<{key}>", lambda e, action=action: self.accept(action))
        if hint:
            tk.Label(
                window, text=hint, bg=theme["panel"], fg=theme["muted"], font=font, anchor="w"
            ).pack(fill=tk.X, pady=(6, 0))
        window.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh()
        parent.update_idletasks()
        x = parent.winfo_rootx() + max(0, (parent.winfo_width() - window.winfo_reqwidth()) // 2)
        window.geometry(f"+{x}+{parent.winfo_rooty() + 60}")
        window.lift()
        self.entry.focus_force()  # focus_set alone leaves the keyboard in the editor
        window.after(80, self._take_focus)

    def _take_focus(self) -> None:
        try:
            if self.window is not None and self.window.focus_get() is None:
                self.entry.focus_force()
        except (KeyError, tk.TclError):
            pass

    def _type_in_list(self, event) -> str | None:
        """A letter typed while the list has the keyboard goes to the field."""
        if event.char and event.char.isprintable() and not event.state & 0x4:
            self.entry.focus_set()
            self.entry.insert("end", event.char)
            return "break"
        if event.keysym == "BackSpace":
            self.entry.focus_set()
            self.entry.delete(max(0, len(self.query.get()) - 1), "end")
            return "break"
        return None

    def refresh(self) -> None:
        self.shown = search(self.query.get(), self.entries)
        self.box.delete(0, "end")
        self.box.insert("end", *[label for label, _ in self.shown])
        _select(self.box, 0)
        self._show_preview()

    def move(self, step: int) -> str:
        if self.shown:
            _select(self.box, ((_selected(self.box) or 0) + step) % len(self.shown))
            self._show_preview()
        return "break"

    def _show_preview(self) -> None:
        if self.code is None or self.preview is None:
            return
        row = _selected(self.box)
        text = self.preview(self.shown[row][1]) if row is not None and self.shown else ""
        self.code.configure(state="normal")
        self.code.delete("1.0", "end")
        self.code.insert("1.0", text)
        state = START
        for number, line in enumerate(text.split("\n"), 1):
            tokens, state = tokenize_line(line, state)
            for token in tokens:
                self.code.tag_add(token.tag, f"{number}.{token.start}", f"{number}.{token.end}")
        self.code.configure(state="disabled")

    def accept(self, action: Callable[[object], None] | None = None) -> str:
        row = _selected(self.box)
        value = self.shown[row][1] if row is not None and self.shown else None
        self.close()
        if value is not None:
            (action or self.on_pick)(value)
        return "break"

    def close(self) -> str:
        if self.window is not None:
            self.window.destroy()
            self.window = None
        return "break"


NOTE_STEP = 1.5  # the note heights: pixels per semitone
NOTE_MAX = 24  # … and the tallest they get: a wider range moves closer together
NOTE_DASH = 2  # a note's stroke
NOTE_GAP = 2  # between the strokes and the line


@dataclass(frozen=True)
class NoteMark:
    """A note to draw: its number in the text and how high it sounds."""

    line: int
    start: int  # columns of the number
    end: int
    semitones: float  # over degree 0
    chord: tuple[int, int] | None = None  # columns of its chord on this line
    current: bool = False  # the number at the cursor
    kind: str = "note"  # "input": typed, before an operation (pale); "result": what plays


def _merged(boxes: list, pale: str) -> tuple:
    """Boxes of one band as a single box, each stroke where its box was; a
    pale stroke (`pale`: typed) that a note played covers is left out."""
    left = min(b[0] for b in boxes)
    right = max(b[0] + b[1] for b in boxes)
    inset = 1
    strokes = [
        (semitones, colour, x - left + inset, x - left + width - inset)
        for x, width, _y, items, _ground in boxes
        for semitones, colour in items
    ]
    played = [s for s in strokes if s[1] != pale]
    strokes = [
        s for s in strokes
        if s[1] != pale or not any(p[0] == s[0] and p[2] < s[3] and s[2] < p[3] for p in played)
    ]  # fmt: skip
    return left, right - left, boxes[0][2], strokes, boxes[0][4]


class NoteHeights:
    """While a note list is typed: a short stroke floats over each number,
    as high as the note is, as on a piano roll; a chord's notes stand stacked
    over the chord. Over the line or under it, where less code is in the way,
    until the list is done. Each stroke (or stack) is a small canvas in the
    editor's own colour: Tk has no see-through widgets. It never takes the
    focus."""

    def __init__(self, text: tk.Text, theme: dict = DARK) -> None:
        self.text = text
        self.theme = theme
        self.canvases: list[tk.Canvas] = []
        self.marks: list[NoteMark] = []
        self.above = True  # over the line, else under it

    @property
    def visible(self) -> bool:
        return bool(self.canvases)

    def show(
        self, line: int, marks: list[NoteMark], row: list | None = None, random: bool = False,
        place: str = "layer", row_span: tuple[int, int] = (0, 0),
    ) -> None:  # fmt: skip
        """Draw the marks of `line` (the cursor's); the others, of a list over
        several lines, only count for the range. `row`: what an expression
        plays, a list of semitones per step (None: no note): as a layer over
        the notes typed, spread over the list, or behind the line (`place`;
        `row_span`: the list's columns);
        `random` adds a ~."""
        semis = [m.semitones for m in marks] + [s for step in row or () if step for s in step]
        top, bottom = max(12, max(semis, default=0)), min(0, min(semis, default=0))
        groups: dict = {}  # a chord's columns, or a number's: its marks and where on screen
        for mark in marks:
            if mark.line != line:
                continue
            span = mark.chord or (mark.start, mark.end)
            first = self.text.bbox(f"{line}.{span[0]}")
            last = self.text.bbox(f"{line}.{span[1] - 1}")
            if first and last:  # in view
                left, right = first[0], last[0] + last[2]
                if right - left > first[2]:  # `-3`, a chord: one character wide, in the
                    width = first[2]  # middle; a long stroke would read as a long note
                    left, right = (
                        round((left + right - width) / 2),
                        round((left + right + width) / 2),
                    )
                groups.setdefault(span, ((left, *first[1:]), right, []))[2].append(mark)
        if not groups:
            self.hide()
            return
        self.marks = marks
        cell = next(iter(groups.values()))[0]  # a character's box on the line
        step = min(NOTE_STEP, NOTE_MAX / (top - bottom))
        height = round((top - bottom) * step) + NOTE_DASH
        self.above = self._over(line, cell, height + NOTE_GAP)
        over = cell[1] - height - NOTE_GAP
        under = cell[1] + cell[3] + NOTE_GAP
        theme = self.theme
        colours = {
            "note": theme["muted"],
            "input": blend(theme["muted"], theme["bg"], 0.55),
            "result": theme["muted"],
        }
        current = blend(theme["muted"], theme["fg"], 0.6)
        boxes = []  # (x, width, y, [(semitones, colour)]) a canvas each
        for first, right, here in groups.values():
            played = {m.semitones for m in here if m.kind == "result"}
            here = [m for m in here if m.kind != "input" or m.semitones not in played]  # covered
            strokes = [(m.semitones, current if m.current and m.kind == "note" else colours[m.kind])
                       for m in sorted(here, key=lambda m: m.kind != "input")]  # fmt: skip
            boxes.append((first[0], right - first[0], over if self.above else under, strokes,
                          theme["bg"]))  # fmt: skip
        texts = []
        ground = theme["bg"]
        if row:
            width = cell[2] or 8
            step_x = width * 1.5
            if place == "layer":  # in the band of the notes typed, across the list
                spot = self.text.bbox(f"{line}.{row_span[0]}") or cell
                x = spot[0]
                end = self.text.bbox(f"{line}.{max(row_span[0], row_span[1] - 1)}") or spot
                span = end[0] + end[2] - x
                step_x = span / len(row)
                width = max(3, min(width, step_x * 0.8))
                x += (step_x - width) / 2
                y = over if self.above else under
            else:
                end = self.text.bbox(f"{line}.end")
                x = end[0] + 2 * width if end else None
                y = cell[1] + (cell[3] - height) // 2  # on the line itself
                ground = theme["current_line"]  # the cursor's line is lit
            if x is not None:
                for k, notes in enumerate(row):
                    if notes:
                        boxes.append((x + k * step_x, width, y,
                                      [(s, colours["result"]) for s in notes], ground))  # fmt: skip
                if random:
                    texts.append((x + len(row) * step_x, y, "~", ground))
        if row and place == "layer":  # one canvas: what plays must not cover what was typed
            boxes = [_merged(boxes, colours["input"])]
        self._place(boxes, texts, height, top, step)

    def _place(self, boxes: list, texts: list, height: int, top: float, step: float) -> None:
        """A small canvas in the colour of the text under it for each box
        (Tk has no see-through widgets), the strokes in it."""
        theme = self.theme
        wanted = len(boxes) + len(texts)
        while len(self.canvases) > wanted:
            self.canvases.pop().destroy()
        while len(self.canvases) < wanted:
            canvas = tk.Canvas(self.text, highlightthickness=0, borderwidth=0)
            canvas.bind("<Button-1>", lambda e: self.hide())  # the code under it
            self.canvases.append(canvas)
        for canvas, (x, width, y, strokes, ground) in zip(self.canvases, boxes, strict=False):
            width = max(2, round(width))
            canvas.configure(bg=ground, width=width, height=height)
            canvas.delete("all")
            inset = 1 if width > 4 else 0
            for semitones, colour, *span in strokes:  # a span: only that part of the box
                left, right = span if span else (inset, width - inset)
                top_y = (top - semitones) * step
                canvas.create_rectangle(left, top_y, right, top_y + NOTE_DASH, fill=colour, width=0)
            canvas.place(x=x, y=y, bordermode="outside")  # as bbox counts: padding included
            tk.Misc.lift(canvas)
        small = (FONT_FAMILY, 9)
        for canvas, (x, y, text, ground) in zip(self.canvases[len(boxes) :], texts, strict=True):
            canvas.configure(bg=ground, width=12, height=height)
            canvas.delete("all")
            canvas.create_text(6, height / 2, text=text, fill=theme["muted"], font=small)
            canvas.place(x=x, y=y, bordermode="outside")
            tk.Misc.lift(canvas)

    def _over(self, line: int, row: tuple, height: int) -> bool:
        """Over the line or under it: where it fits, then where more lines
        are empty; over it if that is the same."""
        fits_over = row[1] >= height
        fits_under = self.text.winfo_height() - row[1] - row[3] >= height
        if fits_over != fits_under:
            return fits_over
        last = int(self.text.index("end-1c").split(".")[0])
        need = -(-height // max(1, row[3]))

        def empty(step: int) -> int:
            for n in range(1, need + 1):
                k = line + n * step
                if k < 1 or (k <= last and self.text.get(f"{k}.0", f"{k}.end").strip()):
                    return n - 1
            return need

        return empty(-1) >= empty(1)

    def hide(self) -> None:
        for canvas in self.canvases:
            canvas.destroy()
        self.canvases, self.marks = [], []
