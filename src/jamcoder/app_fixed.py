"""The fixed controls (Shift+F7) in the app: pages of controls, each a
parameter of some player, read from the set's `jcfix.page(…)` lines
(fixed.py). They do not follow the cursor.

A move writes the number into that player's line (the one of the block it
ran last, else its first) and a running player hears it at once, as from
the player view. A device in the mode *fixed* moves them too (mapped.py).
"""

from __future__ import annotations

from . import fixed
from . import player_params as pp
from .editor import EditorTab
from .fixed_panel import FixedPanel


class FixedViewPart:
    """Mixed into `App` (the fixed controls); uses its tabs, backend and the
    player view's helpers."""

    fixed_view: FixedPanel | None = None
    _fx_page: int = 0  # the page shown, 0-based
    _fx_sent: tuple | None = None  # the page the devices have

    def _close_fixed_view(self) -> None:
        if self.fixed_view is not None:
            self._unplace_view(self.fixed_view)
            self.fixed_view = None

    def _open_fixed_view(self) -> None:
        self._view_mode = "fixed"
        self.backend.device_mode("fixed")
        self.fixed_view = FixedPanel(
            self._view_parent(), self.theme, self._fx_move, self._fx_turn, self.show_control_view
        )
        self.fixed_view.on_learn = self._fx_learn
        self.fixed_view.on_remove = self._fx_remove
        self.attach_master(self.fixed_view)
        self._place_view(self.fixed_view)
        self.fixed_refresh()

    # --- what the code says -------------------------------------------------------------

    @staticmethod
    def _fx_pages(tab: EditorTab | None) -> dict[int, fixed.Page]:
        return fixed.parse(tab.get_text()) if tab is not None else {}

    def _fx_count(self, pages: dict[int, fixed.Page]) -> int:
        """Pages to turn through: the code's, and one free page after them."""
        return max(max(pages, default=0) + 1, self._fx_page + 1)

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

    def fixed_refresh(self) -> None:
        """The view as the code is now; the devices learn where each control stands."""
        tab = self.tab
        entries = self._fx_places(tab, self._fx_page)
        try:
            self._fx_send(entries)
        except Exception as exc:  # the devices must not stop the view
            self.log(f"caw: fixed page: {exc!r}")
        if self.fixed_view is not None:
            count = self._fx_count(self._fx_pages(tab))
            self.fixed_view.show((self._fx_page, count), entries)

    def _fx_send(self, entries: list) -> None:
        """Soft takeover of a device in the mode *fixed*: where each control stands."""

        def unit(entry):
            if entry is None or not entry[3] or not entry[6] or entry[2] is None:
                return None
            return entry[1].unit(entry[2])

        values = {
            "knob": [unit(e) for e in entries[: fixed.ROW]],
            "fader": [unit(e) for e in entries[fixed.ROW :]],
        }
        sent = (self._fx_page, repr(values))
        if sent != self._fx_sent:
            self._fx_sent = sent
            self.backend.instrument_page("", values, mode="fixed", page=self._fx_page + 1)

    def _fx_turn(self, step: int) -> None:
        count = self._fx_count(self._fx_pages(self.tab))
        self._fx_page = (self._fx_page + step) % count
        self.fixed_refresh()

    # --- what the controls do -----------------------------------------------------------

    def _fx_move(self, place: int, value: float) -> None:
        """Place 0-15 of the page shown moved to `value`: into its player's line."""
        tab = self.tab
        page = self._fx_pages(tab).get(self._fx_page + 1) if tab is not None else None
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
        """A device's fader or knob in the mode *fixed* (slot 1-8 of its row;
        a device with 16 columns reaches the next page with 9-16)."""
        control, slot, unit = (
            payload.get("control"),
            int(payload.get("slot") or 0),
            payload.get("value"),
        )
        if unit is None or slot < 1:
            return
        page, slot = self._fx_page + (slot - 1) // fixed.ROW, (slot - 1) % fixed.ROW
        entries = self._fx_places(self.tab, page)
        place = slot + (fixed.ROW if control == "fader" else 0)
        entry = entries[place]
        if entry is None or not entry[3] or not entry[6]:
            return
        keep, self._fx_page = self._fx_page, page
        try:
            self._fx_move(place, entry[1].value(float(unit)))
        finally:
            self._fx_page = keep

    def _fx_learn(self, place: int) -> None:
        """*learn* on a fixed control: MIDI learn on its number in the player's line."""
        entry = self._fx_places(self.tab, self._fx_page)[place]
        if entry is None or not entry[6]:
            return
        self._learn_param(self.tab, self._fx_call(self.tab, entry[0]), entry[1].name)

    def _fx_remove(self, place: int) -> None:
        tab = self.tab
        if tab is None:
            return
        pages = self._fx_pages(tab)
        page = pages.get(self._fx_page + 1)
        if page is None:
            return
        row = page.knobs if place < fixed.ROW else page.faders
        row[place % fixed.ROW] = None
        self._fx_write(tab, pages, page)

    def to_fixed(self, player: str, name: str, row: str) -> None:
        """The player view's *to fixed*: `player.name` into the first free
        place of `row` ("knobs" or "faders") on the page shown."""
        tab = self.tab
        if tab is None:
            return
        pages = self._fx_pages(tab)
        item = f"{player}.{name}"
        page, at = fixed.place(pages, self._fx_page + 1, row, item)
        if item not in (*page.knobs, *page.faders):
            page.row(row)[at] = item
        self._fx_write(tab, pages, page)
        self.say(f"{item}: fixed page {page.number}")

    def _fx_write(self, tab: EditorTab, pages: dict[int, fixed.Page], page: fixed.Page) -> None:
        """The page's line in the text as it is now (made, changed or gone)."""
        first, last, new = fixed.change(tab.get_text(), pages, page)
        if last < first:  # a new line
            tab._replace(f"{first}.0", f"{first}.0", new + "\n")
        elif new:
            tab._replace(f"{first}.0", f"{last}.end", new)
        else:  # an empty page: its line goes
            tab._replace(f"{first}.0", f"{last + 1}.0", "")
        self.fixed_refresh()
