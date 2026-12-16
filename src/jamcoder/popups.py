"""Small floating windows: the completion list and the search palettes."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from fractions import Fraction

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


NOTE_ROW = 14  # the note keyboard's rows, in pixels
NOTE_KEY_W = 16  # its keys
NOTE_W = 104
BLACK_KEYS = (1, 3, 6, 8, 10)


class NoteKeys:
    """Note completion: a small keyboard on its side beside the cursor, a
    key per semitone with the degree Renardo plays there. The notes of the
    list so far are marked with their places in it; Up and Down choose a
    key, Enter writes its degree. Like the completion list it never takes
    the focus, and it is drawn in its colours."""

    def __init__(self, text: tk.Text, theme: dict = DARK) -> None:
        self.text = text
        self.theme = theme
        self.window: tk.Toplevel | None = None
        self.canvas: tk.Canvas | None = None
        self.rows: list = []  # the degree of each row, top first
        self.row = 0  # the chosen one
        self.steps: list = [0, 2, 4, 5, 7, 9, 11]

    @property
    def visible(self) -> bool:
        return self.window is not None

    @property
    def selected(self):
        return self.rows[self.row] if self.visible and self.rows else None

    def show(self, notes, steps: list, root: float = 0.0, octave: int = 5) -> None:
        """Open or redraw it for `notes` (note_complete.Notes) in a scale."""
        from . import piano_edit as pe
        from .note_complete import number

        place = self.text.bbox("insert")
        if place is None:
            self.text.update_idletasks()
            place = self.text.bbox("insert")
        if place is None or not steps:
            self.hide()
            return
        self.steps = steps
        semis = [round(pe.semitone(d, steps)) for d in notes.used]
        typed = number(notes.typed) if notes.typed not in ("", "-") else None
        if typed is not None:
            semis.append(round(pe.semitone(typed, steps)))
        top = max(12, max(semis, default=0)) + 2
        bottom = min(0, min(semis, default=0)) - 2
        before = self.selected
        self.rows = [pe.degree_at(s, steps) for s in range(top, bottom - 1, -1)]
        want = typed if typed is not None else (
            before if before is not None else (notes.used[-1] if notes.used else Fraction(0))
        )  # fmt: skip
        nearest = min(range(len(self.rows)), key=lambda k: abs(self.rows[k] - want))
        self.row = nearest
        if self.window is None:
            self.window = tk.Toplevel(self.text)
            self.window.wm_overrideredirect(True)
            self.canvas = tk.Canvas(
                self.window, bg=self.theme["panel"], highlightthickness=1,
                highlightbackground=self.theme["scroll"], borderwidth=0,
            )  # fmt: skip
            self.canvas.pack()
        self._notes, self._root, self._octave = notes, root, octave
        self._draw()
        height = len(self.rows) * NOTE_ROW + 2
        x = self.text.winfo_rootx() + place[0] + 16  # the bbox at a line end is wide
        middle = self.text.winfo_rooty() + place[1] + place[3] // 2
        y = middle - (self.row * NOTE_ROW + NOTE_ROW // 2)  # the chosen key beside the line
        screen = self.window.winfo_screenheight()
        y = max(0, min(y, screen - height))
        self.window.wm_geometry(f"+{x}+{y}")
        self.window.lift()

    def _draw(self) -> None:
        from . import piano_edit as pe

        canvas, theme, notes = self.canvas, self.theme, self._notes
        canvas.delete("all")
        canvas.configure(width=NOTE_W, height=len(self.rows) * NOTE_ROW)
        places: dict = {}
        for k, degree in enumerate(notes.used, 1):
            places.setdefault(degree, []).append(str(k))
        white = blend(theme["panel"], theme["fg"], 0.22)
        faded = blend(theme["panel"], theme["fg"], 0.1)
        black = theme["bg"]
        small = (FONT_FAMILY, 8)
        size = len(self.steps)
        for k, degree in enumerate(self.rows):
            y = k * NOTE_ROW
            whole = degree.denominator == 1
            semis = round(self._root + pe.semitone(degree, self.steps)) % 12
            if k == self.row:
                canvas.create_rectangle(0, y, NOTE_W, y + NOTE_ROW, fill=theme["select"], width=0)
            key = white if whole else faded
            canvas.create_rectangle(1, y, 1 + NOTE_KEY_W, y + NOTE_ROW, fill=key, width=0)
            if semis in BLACK_KEYS:
                canvas.create_rectangle(1, y + 1, 1 + NOTE_KEY_W * 0.6, y + NOTE_ROW - 1,
                                        fill=black, width=0)  # fmt: skip
            used = degree in places
            colour = theme["fg"] if whole or used else theme["muted"]
            font = (FONT_FAMILY, 9, "bold") if used else (FONT_FAMILY, 9)
            canvas.create_text(NOTE_KEY_W + 6, y + NOTE_ROW / 2, anchor="w", font=font,
                               text=pe.degree_text(degree), fill=colour)  # fmt: skip
            if whole and degree % size == 0:  # the root: its note, quietly
                name = pe.note_name_at(pe.semitone(degree, self.steps), self._root, self._octave)
                canvas.create_text(NOTE_W - 3, y + NOTE_ROW / 2, anchor="e", font=small,
                                   text=name, fill=theme["muted"])  # fmt: skip
            if used:  # where in the list, 1 the first; a chord's own with a dot
                mark = ",".join(places[degree][-3:])
                if degree in notes.chord:
                    mark = "•" + mark
                canvas.create_text(NOTE_KEY_W + 32, y + NOTE_ROW / 2, anchor="w", font=small,
                                   text=mark, fill=theme["muted"])  # fmt: skip

    def move(self, step: int) -> None:
        """Up (-1) or down (1) a key; Up is higher."""
        if self.visible and self.rows:
            self.row = max(0, min(len(self.rows) - 1, self.row + step))
            self._draw()

    def hide(self) -> None:
        if self.window is not None:
            self.window.destroy()
            self.window = self.canvas = None
