"""The part of an editor tab that follows the sound: steps that light up
while they play, numbers changed in place, and inline sliders."""

from __future__ import annotations

import tkinter as tk
from typing import TYPE_CHECKING

from . import audition, inspector, numbers
from .language import SliderCall, sounding_lines
from .popups import ROLL_SIZE
from .tkindex import at, position
from .widgets import focused

if TYPE_CHECKING:
    from .editor import EditorTab

NOTE_MS = 160  # how long a sounding step stays lit
LIVE_DELAY_MS = 60
SLIDER_WIDTH = 96
SLIDER_W, SLIDER_H, SLIDER_PAD = 26, 150, 10  # the value slider (Ctrl+E), standing up
HOVER_MS = 700


class InlineSlider:
    """The little slider drawn behind a line that contains `slider(...)`."""

    def __init__(self, tab: EditorTab, slider_id: str, mark: str) -> None:
        self.tab, self.id, self.mark = tab, slider_id, mark
        self.call: SliderCall | None = None
        theme = tab.theme
        self.canvas = tk.Canvas(
            tab.text, width=SLIDER_WIDTH, height=12, bg=theme["panel"], highlightthickness=0
        )
        self.track = self.canvas.create_line(
            6, 6, SLIDER_WIDTH - 6, 6, fill=theme["scroll"], width=3
        )
        self.fill = self.canvas.create_line(6, 6, 6, 6, fill=theme["knob"], width=3)
        self.thumb = self.canvas.create_rectangle(0, 0, 0, 0, fill=theme["fg"], outline="")
        self.canvas.bind("<ButtonPress-1>", tab.end_merge)  # each drag is one undo step
        for event in ("<ButtonPress-1>", "<B1-Motion>"):
            self.canvas.bind(event, self._drag, add=True)

    @property
    def fraction(self) -> float:
        call = self.call
        try:
            lo, hi, value = float(call.lo), float(call.hi), float(call.value)
            return max(0.0, min(1.0, (value - lo) / (hi - lo)))
        except (AttributeError, ValueError, ZeroDivisionError):
            return 0.0

    def draw(self, height: int) -> None:
        middle = height // 2
        x = 6 + self.fraction * (SLIDER_WIDTH - 12)
        self.canvas.configure(height=height)
        self.canvas.coords(self.track, 6, middle, SLIDER_WIDTH - 6, middle)
        self.canvas.coords(self.fill, 6, middle, x, middle)
        self.canvas.coords(self.thumb, x - 3, 2, x + 3, height - 2)

    def _drag(self, event) -> None:
        call = self.call
        if call is None:
            return
        fraction = max(0.0, min(1.0, (event.x - 6) / (SLIDER_WIDTH - 12)))
        lo, hi = float(call.lo), float(call.hi)
        self.tab.set_slider(
            self, numbers.format_like(lo + fraction * (hi - lo), call.value, call.lo, call.hi)
        )


class LivePart:
    """Mixed into `EditorTab`; uses its text widget, language and host."""

    # --- notes that sound ----------------------------------------------------------

    def show_notes(self, items: list[dict]) -> None:
        """Light up the name of each player that plays now, and the step of
        every literal pattern in its line. Positions come from the last
        analysis, so they may be one edit behind for a moment."""
        by_name = sounding_lines(self.players, self.started_lines())
        for item in items:
            player = by_name.get(item.get("player"))
            if player is None:
                continue
            n = int(item.get("n") or 0)
            ranges = [(player.line, player.start, player.end)]
            for sequence in player.sequences:
                line, start, end = sequence[n % len(sequence)]
                ranges.append((line, start, end))
            self._unlight(player.name)
            tag = self._note_tag(player.name)
            for line, start, end in ranges:
                self.text.tag_add(tag, at(line, start), at(line, end))
            timer = self.after(NOTE_MS, lambda name=player.name: self._unlight(name))
            self._lit[player.name] = (ranges, timer)
        self.cards.notes(items, self.host.tempo())

    def note_started(self, first: int, last: int) -> None:
        """A block ran: its players sound from these lines now (a Tk mark per
        name, so the line moves with the text)."""
        for player in self.language.players(self.get_text()):  # as the text is now
            if first <= player.line <= last:
                mark = f"started:{player.name}"
                self.text.mark_set(mark, f"{player.line}.0")
                self.text.mark_gravity(mark, "right")  # with the line, also when it moves down

    def started_lines(self) -> dict[str, int]:
        return {
            mark[8:]: int(self.text.index(mark).split(".")[0])
            for mark in self.text.mark_names()
            if mark.startswith("started:")
        }

    def lit(self) -> list[tuple[int, int, int]]:
        """What is lit up for sounding notes now: [(line, start column, end column)]."""
        return sorted(span for ranges, _timer in self._lit.values() for span in ranges)

    def _unlight(self, name: str) -> None:
        ranges, timer = self._lit.pop(name, ((), None))
        if timer is not None:
            self.after_cancel(timer)
        if ranges:  # by its tag, which moves with the text: the positions may be old
            self.text.tag_remove(self._note_tag(name), "1.0", "end")

    def _note_tag(self, name: str) -> str:
        """One tag per player, so one player's note going out cannot leave
        another's lit, wherever the text has moved meanwhile."""
        tag = f"note:{name}"
        if tag not in self._note_tags:
            self._note_tags.add(tag)
            self.text.tag_configure(tag, background=self.theme["note"])
            self.text.tag_raise(tag, "note")
        return tag

    # --- numbers: step and live update -------------------------------------------------

    def step_number(self, direction: int, fine: bool = False, index: str = "insert") -> None:
        """Alt+Up/Down: change the number at the cursor (Shift: finer); on
        a player's synth name the next synth of its role (app_audition)."""
        line, col = position(self.text, index)
        text = self.text.get(f"{line}.0", f"{line}.end")
        span = audition.synth_span(text)
        step_synth = getattr(self.host, "step_synth", None)
        if span is not None and span[0] <= col <= span[1] and step_synth is not None and not fine:
            step_synth(self, line, direction)
            return
        span = numbers.number_at(text, col)
        if span is None:
            return
        new = numbers.step(text[span[0] : span[1]], direction, fine)
        self.replace_number(line, span[0], span[1], new)

    def replace_number(
        self, line: int, start: int, end: int, new: str, merge: bool = False
    ) -> None:
        self._replace(at(line, start), at(line, end), new, merge=merge)
        self.text.mark_set("insert", at(line, start + len(new)))
        self._scan_sliders()
        if self._live_job is not None:
            self.after_cancel(self._live_job)
        self._live_job = self.after(LIVE_DELAY_MS, lambda: self._live(line, start))

    def set_param(
        self,
        line: int,
        start: int,
        end: int,
        new: str,
        number_col: int,
        number_line: int | None = None,
    ) -> None:
        """The player view moved a control: its number in place (start == end
        inserts `name=value`), the cursor stays where it is, one drag one undo
        step; a running player hears it as from Alt+Up (number_col: where the
        number stands afterwards, on `number_line` if `new` breaks the line)."""
        self._replace(at(line, start), at(line, end), new, merge=True)
        self._scan_sliders()
        self._live_at = (number_line or line, number_col)  # the number the waiting job sends
        if self._live_job is None:  # while it turns: every LIVE_DELAY_MS, the value then
            self._live_job = self.after(LIVE_DELAY_MS, lambda: self._live(*self._live_at))

    def _live(self, line: int, col: int) -> None:
        self._live_job = None
        self.host.tab_live(self, line, col)

    # --- the value slider: Ctrl+E (or Ctrl+click) on a parameter's number ----------

    def open_slider(self, index: str = "insert") -> bool:
        """A vertical slider beside the number of the parameter at `index`
        (lpf=800, amp=0.8; not a pattern, not dur or sus). Drag it, or use the
        arrow keys (Shift: finer, PgUp/PgDn: ten steps); Return or a click
        elsewhere keeps the value, Escape puts the old one back. An int stays
        an int. The whole move is one undo step. False if there is no parameter."""
        line, col = position(self.text, index)
        text = self.text.get(f"{line}.0", f"{line}.end")
        found = numbers.parameter_at(text, col)
        if found is None:
            return False
        self.close_slider()
        name, start, end = found
        old = text[start:end]
        whole = numbers.is_whole(old)
        lo, hi, _ = numbers.drag_range(old, self.language.value_range(text, start))
        self.text.mark_set("slider", at(line, start))
        self.text.mark_gravity("slider", "left")
        canvas = tk.Canvas(
            self.text,
            width=SLIDER_W,
            height=SLIDER_H,
            bg=self.theme["panel"],
            highlightthickness=1,
            highlightbackground=self.theme["scroll"],
            highlightcolor=self.theme["knob"],
            cursor="sb_v_double_arrow",
            takefocus=True,
        )
        self._slider = {
            "canvas": canvas,
            "name": name,
            "old": old,
            "lo": lo,
            "hi": hi,
            "whole": whole,
            "value": float(old),
        }
        self.text.tag_configure(
            "slider_value", background=self.theme["knob"], foreground=self.theme["bg"]
        )
        self.text.tag_raise("slider_value")
        self.end_merge()  # what follows is one undo step
        for sequence, steps, fine in (
            ("<Up>", 1, False),
            ("<Down>", -1, False),
            ("<Shift-Up>", 1, True),
            ("<Shift-Down>", -1, True),
            ("<Prior>", 10, False),
            ("<Next>", -10, False),
        ):
            canvas.bind(sequence, lambda e, s=steps, f=fine: self._slider_step(s, f) or "break")
        canvas.bind("<Home>", lambda e: self._slider_set(hi) or "break")
        canvas.bind("<End>", lambda e: self._slider_set(lo) or "break")
        for sequence in ("<Return>", "<KP_Enter>", "<Control-e>"):
            canvas.bind(sequence, lambda e: self.close_slider() or "break")
        canvas.bind("<Escape>", lambda e: self.close_slider(undo=True) or "break")
        canvas.bind("<ButtonPress-1>", self._slider_mouse)
        canvas.bind("<B1-Motion>", self._slider_mouse)
        canvas.bind("<FocusOut>", lambda e: self.after_idle(self._slider_lost_focus))
        self._slider_show()
        canvas.focus_set()
        return True

    def _slider_lost_focus(self) -> None:
        slider = self._slider
        if slider is not None and focused(self) is not slider["canvas"]:
            self.close_slider()

    def _slider_step(self, steps: int, fine: bool) -> None:
        slider = self._slider
        if slider is not None:
            step = numbers.slider_step(slider["lo"], slider["hi"], slider["whole"], fine)
            self._slider_set(slider["value"] + steps * step)

    def _slider_mouse(self, event) -> str:
        slider = self._slider
        if slider is not None:
            fraction = (SLIDER_H - SLIDER_PAD - event.y) / (SLIDER_H - 2 * SLIDER_PAD)
            fraction = min(1.0, max(0.0, fraction))
            self._slider_set(slider["lo"] + fraction * (slider["hi"] - slider["lo"]))
            slider["canvas"].focus_set()
        return "break"

    def _slider_set(self, value: float) -> None:
        """Put the value in the text (live, as Alt+Up does) and on the slider."""
        slider = self._slider
        if slider is None:
            return
        lo, hi = slider["lo"], slider["hi"]
        value = min(hi, max(lo, value))
        new = numbers.drag_text(value, slider["old"], lo, hi, slider["whole"])
        slider["value"] = float(new)
        line, start = position(self.text, "slider")
        text = self.text.get(f"{line}.0", f"{line}.end")
        span = numbers.number_at(text, start)
        if span is not None and text[span[0] : span[1]] != new:
            self.replace_number(line, span[0], span[1], new, merge=True)
        self._slider_show()

    def _slider_show(self) -> None:
        slider = self._slider
        canvas, lo, hi = slider["canvas"], slider["lo"], slider["hi"]
        line, start = position(self.text, "slider")
        text = self.text.get(f"{line}.0", f"{line}.end")
        span = numbers.number_at(text, start) or (start, start)
        self.text.tag_remove("slider_value", "1.0", "end")  # the number it moves stands out
        self.text.tag_add("slider_value", at(line, span[0]), at(line, span[1]))
        box = self.text.bbox(at(line, max(span[0], span[1] - 1)))
        if box is None:
            canvas.place_forget()
            return
        theme, middle = self.theme, SLIDER_W // 2
        fraction = (slider["value"] - lo) / ((hi - lo) or 1)
        top, bottom = SLIDER_PAD, SLIDER_H - SLIDER_PAD
        y = bottom - fraction * (bottom - top)
        canvas.delete("all")
        canvas.create_line(middle, top, middle, bottom, fill=theme["scroll"], width=3)
        canvas.create_line(middle, bottom, middle, y, fill=theme["knob"], width=3)
        canvas.create_rectangle(4, y - 3, SLIDER_W - 4, y + 3, fill=theme["fg"], outline="")
        # behind the line's end, where it covers no code; beside the number when
        # the line runs out of the editor; its middle at the line
        x = box[0] + box[2] + 8
        end = self.text.bbox(f"{line}.end - 1c") if text else None
        if end is not None and end[0] + end[2] + 16 + SLIDER_W < self.text.winfo_width():
            x = max(x, end[0] + end[2] + 16)
        y0 = box[1] + box[3] // 2 - SLIDER_H // 2
        y0 = max(0, min(y0, self.text.winfo_height() - SLIDER_H - 2))
        canvas.place(x=x, y=y0)

    def close_slider(self, undo: bool = False) -> None:
        """Keep the value, or (`undo`) put the old number back."""
        slider, self._slider = self._slider, None
        if slider is None:
            return
        if undo:
            line, start = position(self.text, "slider")
            text = self.text.get(f"{line}.0", f"{line}.end")
            span = numbers.number_at(text, start)
            if span is not None and text[span[0] : span[1]] != slider["old"]:
                self.replace_number(line, span[0], span[1], slider["old"], merge=True)
        slider["canvas"].destroy()
        self.text.tag_remove("slider_value", "1.0", "end")
        self.end_merge()
        self.text.focus_set()

    def _ctrl_click(self, event) -> str | None:
        """Ctrl+click on a parameter's number: its slider."""
        index = f"@{event.x},{event.y}"
        if not numbers.parameter_at(*self._line_and_col(index)):
            return None  # Ctrl+click as usual
        self.text.mark_set("insert", index)
        self.open_slider(index)
        return "break"

    def _line_and_col(self, index: str) -> tuple[str, int]:
        line, col = position(self.text, index)
        return self.text.get(f"{line}.0", f"{line}.end"), col

    def _wheel(self, event, direction: int) -> str:
        self.step_number(direction, bool(event.state & 0x1), f"@{event.x},{event.y}")
        return "break"

    def number_at_cursor(self) -> tuple[int, int, int, str] | None:
        """(line, start, end, text) of the number at the cursor."""
        line, col = self._cursor()
        text = self._line_text()
        span = numbers.number_at(text, col)
        return (line, span[0], span[1], text[span[0] : span[1]]) if span else None

    def value_at_cursor(self) -> tuple[int, int, int, str] | None:
        """Like number_at_cursor, or an empty place behind a `=` without a value."""
        found = self.number_at_cursor()
        if found is None and not self.text.tag_ranges("sel"):
            line, col = self._cursor()
            at = numbers.empty_value_at(self._line_text(), col)
            found = None if at is None else (line, at, at, "")
        return found

    # --- inline sliders --------------------------------------------------------------

    def _scan_sliders(self) -> None:
        """Match `slider(...)` calls in the text with the widgets shown for them.

        A widget belongs to the call that starts at its mark; marks move with
        the text, so a slider keeps its id while lines around it change."""
        calls: dict[tuple[int, int], SliderCall] = {}
        if "slider(" in self.get_text():
            for number, line in enumerate(self.get_text().split("\n"), start=1):
                if "slider(" in line:
                    for call in self.language.sliders(line):
                        calls[number, call.start] = call
        kept = []
        for slider in self.sliders:
            call = calls.pop(self._position(slider.mark), None)
            if call is None:
                slider.canvas.destroy()
                self.text.mark_unset(slider.mark)
            else:
                slider.call = call
                kept.append(slider)
        for where, call in calls.items():
            n = next(self._slider_count)
            mark = f"slider{n}"
            self.text.mark_set(mark, at(*where))
            self.text.mark_gravity(mark, "left")
            slider = InlineSlider(self, f"s{self.serial}_{n}", mark)
            slider.call = call
            kept.append(slider)
        self.sliders = sorted(kept, key=lambda s: self._position(s.mark))
        self._place_sliders()

    def _position(self, index: str) -> tuple[int, int]:
        return position(self.text, index)

    def _place_sliders(self) -> None:
        taken: dict[int, int] = {}
        for slider in self.sliders:
            line = self._position(slider.mark)[0]
            info = self.text.dlineinfo(f"{line}.0")
            if info is None:
                slider.canvas.place_forget()
                continue
            offset = taken.get(line, 0)
            taken[line] = offset + SLIDER_WIDTH + 8
            height = max(8, min(info[3], self.line_height) - 4)
            slider.draw(height)
            slider.canvas.place(x=info[0] + info[2] + 16 + offset, y=info[1] + 2)

    def set_slider(self, slider: InlineSlider, new: str) -> None:
        """The slider was dragged: the number in the text follows."""
        call = slider.call
        if call is None or new == call.value:
            return
        line, col = self._position(slider.mark)
        shift = col - call.start
        # a drag is many small changes: they stay one undo step
        start, end = at(line, call.value_start + shift), at(line, call.value_end + shift)
        self._replace(start, end, new, merge=True)
        self._scan_sliders()
        self.host.tab_slider(self, slider.id, float(new))

    def slider_at(self, line: int, col: int) -> InlineSlider | None:
        """The slider whose `slider(...)` call covers this position."""
        for slider in self.sliders:
            at, call = self._position(slider.mark), slider.call
            if call and at[0] == line and at[1] <= col <= at[1] + call.end - call.start:
                return slider
        return None

    def slider_ids(self, first: int, last: int) -> list[str]:
        self._scan_sliders()
        return [s.id for s in self.sliders if first <= self._position(s.mark)[0] <= last]

    # --- help for the word under the pointer, pattern inspector ----------

    def word_at(self, index: str = "insert") -> tuple[str, str]:
        """(word, index of its start) at a text position."""
        line, col = position(self.text, index)
        text = self.text.get(f"{line}.0", f"{line}.end")
        start = col
        while start > 0 and (text[start - 1].isalnum() or text[start - 1] == "_"):
            start -= 1
        end = col
        while end < len(text) and (text[end].isalnum() or text[end] == "_"):
            end += 1
        return text[start:end], at(line, start)

    def show_help(self, index: str = "insert") -> bool:
        """F1: what the language knows about the word at the cursor."""
        word, start = self.word_at(index)
        message = self.language.help(word) if word else ""
        self.help.show(start, message)
        return bool(message)

    def _hover(self, event) -> None:
        """Resting the mouse on a word shows its help, like F1."""
        if self._hover_job is not None:
            self.after_cancel(self._hover_job)
        index = f"@{event.x},{event.y}"
        if self._hover_word is not None and self.word_at(index) != self._hover_word:
            self._hover_end()
        self._hover_job = self.after(HOVER_MS, lambda: self.hover_now(index))

    def hover_now(self, index: str) -> None:
        self._hover_job = None
        box = self.text.bbox(index)
        if box is None or self.popup.visible or self.help.window is not None:
            return
        x = int(index[1:].split(",")[0])
        if not box[0] <= x <= box[0] + box[2]:  # right of the line's end
            return
        if self.show_help(index):
            self._hover_word = self.word_at(index)

    def _hover_end(self) -> None:
        if self._hover_job is not None:
            self.after_cancel(self._hover_job)
            self._hover_job = None
        if self._hover_word is not None:
            self._hover_word = None
            self.help.hide()

    def inspect_target(self) -> str:
        """What the inspector looks at: the selection, else the pattern at the cursor."""
        if self.text.tag_ranges("sel"):
            return self.text.get("sel.first", "sel.last").strip()
        line, col = self._cursor()
        return inspector.expression_at(self._line_text(), col)

    def show_inspector(self, code: str, result: dict) -> None:
        bars = inspector.roll(result.get("values") or [], *ROLL_SIZE)
        self.help.show("insert", inspector.summary(code, result), bars)

    def insert_text(self, text: str) -> None:
        self.text.insert("insert", text)
        self.text.see("insert")
        self.text.focus_set()
