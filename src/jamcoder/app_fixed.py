"""The fixed controls (Shift+F7) in the app: pages of controls, each a
parameter of some player, read from the set's `jcctl.page(…)` lines
(fixed.py). They do not follow the cursor.

A move writes the number into that player's line (the one of the block it
ran last, else its first) and a running player hears it at once, as from
the player view. A device in the mode *controls* moves them too (mapped.py).
"""

from __future__ import annotations

from . import fixed
from . import player_params as pp
from .editor import EditorTab
from .fixed_panel import FixedPanel
from .param_picker import Picker


class FixedViewPart:
    """Mixed into `App` (the fixed controls); uses its tabs, backend and the
    player view's helpers."""

    fixed_view: FixedPanel | None = None
    _fx_first: int = 0  # the first column a device works, 0-based (a page has fixed.ROW)
    _fx_screen: int | None = None  # the page on screen; None: the device's
    _fx_sent: tuple | None = None  # the page the devices have

    def _close_fixed_view(self) -> None:
        if self.fixed_view is not None:
            self._unplace_view(self.fixed_view)
            self.fixed_view = None

    def _open_fixed_view(self) -> None:
        self._view_mode = "controls"
        self.fixed_view = FixedPanel(
            self._view_parent(), self.theme, self._fx_move, self._fx_turn, self.view_tab
        )
        self.fixed_view.on_learn = self._fx_learn
        self.fixed_view.on_remove = self._fx_remove
        self.fixed_view.on_swap = self._fx_swap
        self.fixed_view.on_fill = self._fx_fill
        self.fixed_view.on_go = self._fx_go
        self.fixed_view.on_new = self._fx_new
        self.attach_master(self.fixed_view)
        self._place_view(self.fixed_view)
        self.fixed_refresh()

    @property
    def _fx_page(self) -> int:
        """The page a device works (where its first column is), 0-based."""
        return self._fx_first // fixed.ROW

    @_fx_page.setter
    def _fx_page(self, page: int) -> None:
        self._fx_first = page * fixed.ROW

    def _fx_grow(self) -> bool:
        """Settings: every page side by side (a frame shows the device), or one."""
        return self.settings.get("controls_layout", "grow") != "pages"

    def _fx_step(self) -> int:
        """Settings: a device's page buttons move a page, or a column."""
        return 1 if self.settings.get("controls_step") == "column" else fixed.ROW

    # --- what the code says -------------------------------------------------------------

    @staticmethod
    def _fx_pages(tab: EditorTab | None) -> dict[int, fixed.Page]:
        return fixed.parse(tab.get_text()) if tab is not None else {}

    def _fx_count(self, pages: dict[int, fixed.Page]) -> int:
        """Pages to turn through: the code's, and one made with "+" (shown)."""
        return max(max(pages, default=1), self._fx_page + 1, self._fx_shown() + 1)

    def _fx_shown(self) -> int:
        """The page on screen, 0-based."""
        return self._fx_page if self._fx_screen is None else self._fx_screen

    def _fx_call(self, tab: EditorTab, name: str):
        """The statement of player `name` a control writes into: in the block
        it ran last, else its first; None if the text has none."""
        text, language = tab.get_text(), tab.language
        lines = [p.line for p in language.players(text) if p.name == name]
        if not lines:
            return None
        ran = self._clips(tab).get(name)
        line = next((n for n in lines if ran is not None and n >= ran), lines[0])
        return language.player_call(text, line)

    def _fx_param(self, tab: EditorTab, call, name: str) -> pp.Param:
        layout = self._pv_layout(tab, call.synth)
        known = {p.name: p for p in (*layout.synth, *layout.effects)}
        return known.get(name) or self._pv_strip(tab, name)

    def _fx_places(self, tab: EditorTab | None, number: int) -> list:
        """The 16 entries of page `number` (0-based) for the view and the devices."""
        if tab is None:
            return [None] * (2 * fixed.ROW)
        page = self._fx_pages(tab).get(number + 1) or fixed.Page(number + 1)
        colours = self.track_hex(tab)
        out: list = []
        for item in (*page.knobs, *page.faders):
            found = fixed.target(item)
            if found is None:
                out.append(None)
                continue
            player, name = found
            call = self._fx_call(tab, player)
            if call is None:
                param = self._pv_strip(tab, name)
                out.append((player, param, None, False, "", colours.get(player, ""), False))
                continue
            param = self._fx_param(tab, call, name)
            value, movable = pp.current(call, param)
            kind = "" if movable else self._fx_kind(tab, call, name)
            out.append((player, param, value, movable, kind, colours.get(player, ""), True))
        return out

    @staticmethod
    def _fx_kind(tab: EditorTab, call, name: str) -> str:
        line, start, end = call.values[name][1]
        return pp.kind(tab.text.get(f"{line}.0", f"{line}.end")[start:end])

    # --- showing and the devices --------------------------------------------------------

    def _fx_window(self, tab: EditorTab | None) -> list:
        """The 16 entries the device's controls stand for: its knobs, then its
        faders, from its first column on (across a page's end)."""
        pages: dict[int, list] = {}
        knobs, faders = [], []
        for column in range(self._fx_first, self._fx_first + fixed.ROW):
            number = column // fixed.ROW
            if number not in pages:
                pages[number] = self._fx_places(tab, number)
            knobs.append(pages[number][column % fixed.ROW])
            faders.append(pages[number][fixed.ROW + column % fixed.ROW])
        return knobs + faders

    def fixed_refresh(self) -> None:
        """The view as the code is now; the devices learn where each control stands."""
        tab = self.tab
        try:
            self._fx_send(self._fx_window(tab))
        except Exception as exc:  # the devices must not stop the view
            self.log(f"caw: controls page: {exc!r}")
        if self.fixed_view is not None:
            count = self._fx_count(self._fx_pages(tab))
            colour = self._device_in("controls")
            window = (self._fx_first, fixed.ROW, colour) if colour else None
            if self._fx_grow():
                every = [(n, self._fx_places(tab, n)) for n in range(count)]
                self.fixed_view.show(
                    (0, count), every[0][1], (None, colour), more=every[1:], window=window
                )
                return
            shown = self._fx_shown()
            aligned = self._fx_first % fixed.ROW == 0  # else the frame says where it is
            self.fixed_view.show(
                (shown, count),
                self._fx_places(tab, shown),
                (self._fx_page if colour else None, colour),
                window=None if aligned else window,
            )

    def _fx_send(self, entries: list) -> None:
        """Soft takeover of a device in the mode *controls*: where each control stands."""

        def unit(entry):
            if entry is None or not entry[3] or not entry[6] or entry[2] is None:
                return None
            return entry[1].unit(entry[2])

        values = {
            "knob": [unit(e) for e in entries[: fixed.ROW]],
            "fader": [unit(e) for e in entries[fixed.ROW :]],
        }
        sent = (self._fx_first, repr(values))
        if sent != self._fx_sent:
            self._fx_sent = sent
            self.backend.instrument_page("", values, mode="controls", page=self._fx_first + 1)

    def _fx_turn(self, step: int) -> None:
        """◀ ▶ or the wheel on screen: only the screen turns."""
        self._fx_go(self._fx_shown() + step)

    def _fx_go(self, page: int) -> None:
        """A dot or `→ n`: that page on screen (the device's: following it again)."""
        count = self._fx_count(self._fx_pages(self.tab))
        page = max(0, min(count - 1, page))
        self._fx_screen = None if page == self._fx_page else page
        self.fixed_refresh()

    def _fx_new(self) -> None:
        """The page bar's "+": a new page after the last, on screen."""
        self._fx_screen = self._fx_count(self._fx_pages(self.tab))
        self.fixed_refresh()

    def _fx_device_turn(self, step: int) -> None:
        """A device's page buttons in *controls*: its page, the screen along."""
        count = self._fx_count(self._fx_pages(self.tab))
        if self._fx_step() == 1:  # a column: up to the last page's end
            last = max(0, count * fixed.ROW - fixed.ROW)
            self._fx_first = max(0, min(last, self._fx_first + step))
        else:
            self._fx_page = (self._fx_page + step) % count
        self._fx_screen = None
        self.fixed_refresh()

    # --- what the controls do -----------------------------------------------------------

    def _fx_move(self, place: int, value: float, number: int | None = None) -> None:
        """Place 0-15 of page `number` (None: the one shown) moved to
        `value`: into its player's line."""
        tab = self.tab
        number = self._fx_shown() if number is None else number
        page = self._fx_pages(tab).get(number + 1) if tab is not None else None
        items = (*page.knobs, *page.faders) if page is not None else ()
        found = fixed.target(items[place]) if 0 <= place < len(items) else None
        if found is None:
            return
        player, name = found
        call = self._fx_call(tab, player)
        if call is None:
            self.say(f"{player}: no line of this player")
            return
        self._write_param(tab, call, name, value)
        self.fixed_refresh()

    def device_fixed(self, payload: dict) -> None:
        """A device's fader or knob in the mode *controls* (slot 1-8 of its row;
        a device with 16 columns reaches the next page with 9-16)."""
        control, slot, unit = (
            payload.get("control"),
            int(payload.get("slot") or 0),
            payload.get("value"),
        )
        if unit is None or slot < 1:
            return
        column = self._fx_first + slot - 1
        page, slot = column // fixed.ROW, column % fixed.ROW
        entries = self._fx_places(self.tab, page)
        place = slot + (fixed.ROW if control == "fader" else 0)
        entry = entries[place]
        if entry is None or not entry[3] or not entry[6]:
            return
        self._fx_move(place, entry[1].value(float(unit)), page)

    def _fx_learn(self, place: int, number: int | None = None) -> None:
        """*learn* on a control of *controls*: MIDI learn on its number in the player's line."""
        number = self._fx_shown() if number is None else number
        entry = self._fx_places(self.tab, number)[place]
        if entry is None or not entry[6]:
            return
        self._learn_param(self.tab, self._fx_call(self.tab, entry[0]), entry[1].name)

    def _fx_remove(self, place: int, number: int | None = None) -> None:
        tab = self.tab
        if tab is None:
            return
        pages = self._fx_pages(tab)
        page = pages.get((self._fx_shown() if number is None else number) + 1)
        if page is None:
            return
        row = page.knobs if place < fixed.ROW else page.faders
        row[place % fixed.ROW] = None
        self._fx_write(tab, pages, page)

    def _fx_swap(self, place: int, other: int, number: int | None = None) -> None:
        """Two places of a page change over (dragged, or the menu's move)."""
        tab = self.tab
        if tab is None:
            return
        pages = self._fx_pages(tab)
        page = pages.get((self._fx_shown() if number is None else number) + 1)
        if page is not None and fixed.swap(page, place, other):
            self._fx_write(tab, pages, page)

    def _fx_choices(self, tab: EditorTab) -> list[str]:
        """`b1.lpf` for every player of the text: what their lines name
        first, in the text's order, then the rest of each."""
        named, rest = [], []
        exclude = self._pv_options().exclude
        for name in dict.fromkeys(p.name for p in tab.language.players(tab.get_text())):
            call = self._fx_call(tab, name)
            if call is None:
                continue
            layout = self._pv_layout(tab, call.synth)
            known = [p.name for p in (*layout.synth, *layout.effects) if p.name not in exclude]
            named += [f"{name}.{n}" for n in call.values if n in known]
            rest += [f"{name}.{n}" for n in known if n not in call.values]
        return named + rest

    def _fx_taken(self, tab: EditorTab, number: int) -> set[str]:
        """What page `number` has on a control already (once a page)."""
        page = self._fx_pages(tab).get(number)
        return {i for i in (*page.knobs, *page.faders) if i} if page else set()

    def _fx_fill(self, place: int, shown: int | None = None) -> None:
        """The "+" of an empty place: a player's parameter, searched for."""
        tab, view = self.tab, self.fixed_view
        if tab is None or view is None:
            return
        number = (self._fx_shown() if shown is None else shown) + 1

        def pick(item: str) -> None:
            pages = self._fx_pages(tab)
            page = pages.get(number) or fixed.Page(number)
            for other in (page.knobs, page.faders):  # one place a page: it moves here
                other[:] = [None if old == item else old for old in other]
            row = page.knobs if place < fixed.ROW else page.faders
            row[place % fixed.ROW] = item
            self._fx_write(tab, pages, page)
            tab.text.focus_set()
            self.say(f"{item}: controls page {number}")

        block = next((b for b in view.blocks if b["number"] == number - 1), view.blocks[0])
        cell = block["cells"][place]["knob"].canvas
        self._fx_picker = Picker(
            view,
            self.theme,
            view.font,
            [c for c in self._fx_choices(tab) if c not in self._fx_taken(tab, number)],
            pick,
            (cell.winfo_rootx(), cell.winfo_rooty() + cell.winfo_height()),
            f"page {number}, {'knob' if place < fixed.ROW else 'fader'} {place % fixed.ROW + 1}",
        )

    def to_fixed(self, player: str, name: str, row: str) -> None:
        """The player view's *to fixed*: `player.name` into the first free
        place of `row` ("knobs" or "faders") on the page shown."""
        tab = self.tab
        if tab is None:
            return
        pages = self._fx_pages(tab)
        item = f"{player}.{name}"
        page, at = fixed.place(pages, self._fx_shown() + 1, row, item)
        if item not in (*page.knobs, *page.faders):
            page.row(row)[at] = item
        self._fx_write(tab, pages, page)
        self.say(f"{item}: controls page {page.number}")

    def _fx_write(self, tab: EditorTab, pages: dict[int, fixed.Page], page: fixed.Page) -> None:
        """The page's line in the text as it is now (made, changed or gone)."""
        first, last, new = fixed.change(tab.get_text(), pages, page)
        if last < first:  # a new line
            count = int(tab.text.index("end-1c").split(".")[0])
            if first > count:  # after a last line without a line break
                tab._replace("end-1c", "end-1c", f"\n{new}\n")
            else:
                tab._replace(f"{first}.0", f"{first}.0", new + "\n")
        elif new:
            tab._replace(f"{first}.0", f"{last}.end", new)
        else:  # an empty page: its line goes
            tab._replace(f"{first}.0", f"{last + 1}.0", "")
        self.fixed_refresh()
