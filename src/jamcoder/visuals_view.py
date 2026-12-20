"""The visuals in the editor: small pictures of what a player sent or how
it sounds, where a comment asks for them (`# [punchcard p1]`, visuals.views) and,
if wanted, at every player line: below the line, which gets room there, or
behind its end. The text itself stays as it is: no character more, so every
column keeps its place. The projection shows the same pictures at the lines it
shows, each drawn a second time in its size (`Drawing`, projection.py)."""

from __future__ import annotations

import time
import tkinter as tk
from dataclasses import dataclass
from typing import TYPE_CHECKING, NamedTuple

from . import launcher, library, sample_edit, visuals
from .language import sounding_lines
from .meter_scale import CLIP, meter_unit
from .theme import FONT_FAMILY, blend
from .visuals import KINDS, NOTES, SPAN, Mark, View

if TYPE_CHECKING:
    from .editor import EditorTab

PLACES = ("comments", "below", "behind")  # besides the comments: at every player line
MOTIONS = ("line", "notes")  # what moves: the playhead over the page, or the page under it
AHEAD = 1.0  # beats right of a fixed line: what is sent already, and how long it will sound
HEIGHTS = {"spectrum": 2, "scope": 2, "keyboard": 1.5}  # lines of text; the others
HEIGHT = 1.25
KEYS_WIDE = 20  # characters a keyboard is wide
WHITE_KEY, KEY_LINE = 0.06, 0.25  # how much of the player's colour they have
NAMES_HEIGHT = 2.75  # of a punchcard with note names
NAME_SIZE = 0.22  # of that height: the letters
SHADES = 101  # of a spectrogram: the agent sends 0 to 100
ROOM = "card_room:"  # + pixels: the tag that makes the room below a line
GAP = 3  # pixels above a card
WIDEST = 16  # beats a card grows to; longer ones are drawn narrower
TICK_MS = {"line": 50, "notes": 30}  # moving notes need the smaller steps


def card_height(want: Want, behind: bool, line: float) -> int:
    """Pixels, at this line height."""
    lines = NAMES_HEIGHT if want.names else HEIGHTS.get(want.kind, HEIGHT)
    return round(line - 4 if behind else line * lines)


def beat_width(want: Want, behind: bool, char: float) -> float:
    """Pixels, at this width of a character."""
    if want.kind == "keyboard":  # no beats to see: always as wide
        return (12 if behind else KEYS_WIDE) * char / want.span
    wide = 2 if behind else 5 if want.names else 3.5
    return wide * char * min(1.0, WIDEST / want.span)


@dataclass(frozen=True)
class Want:
    """A card there should be."""

    name: str  # the player, or the group
    kind: str
    span: int
    at: int  # the line it stands at
    line: int = 0  # its player's line; 0: a comment's card, whatever line plays
    source: str = ""  # that line's code
    members: tuple[str, ...] = ()  # of a group: whose sound, added up
    names: bool = False  # a punchcard with the notes' names

    @property
    def players(self) -> tuple[str, ...]:
        return self.members or (self.name,)

    @property
    def sound(self) -> str:
        """What is measured for it, as the agent names it: "d1", "d1+d2"."""
        return "+".join(self.players)


class Shown(NamedTuple):
    """A card as the editor shows it, for the projection."""

    picture: _Picture
    at: int  # the line
    behind: bool
    colour: str
    playing: bool
    motion: str


class Drawing:
    """A card drawn in one place: in the editor or on the projection."""

    def __init__(self, card: _Picture, master: tk.Misc, theme: dict) -> None:
        self.card, self.theme = card, theme
        self.kind, self.span = card.kind, card.span
        self.items: dict[Mark, list[int]] = {}
        self.names: dict[Mark, tuple] = {}  # where a note's name stands
        self.keys: dict[int, int] = {}  # of a keyboard: note -> its item
        self.keys_shown: set[int] | None = None
        self.look: tuple | None = None  # how it was drawn: height, beat's width, colour, playing
        self.head = 0
        self.motion = "line"
        # a fixed line: marks are drawn from beat `origin` on and moved by `offset` pixels
        self.origin = card.page.marks[0].beat if card.page.marks else 0.0
        self.offset = self.grid_at = 0.0
        self.image: tk.PhotoImage | None = None  # of a spectrum or a level: a picture written on
        self.shades: list[str] = []
        self.last_x = -1
        self.canvas = tk.Canvas(master, highlightthickness=0, bd=0)

    def destroy(self) -> None:
        self.canvas.destroy()
        # now, in the GUI thread: the garbage collector would free it in any thread
        self.image = None

    # --- drawing -------------------------------------------------------------------

    def show(self, height: int, beat: float, colour: str, playing: bool, motion: str) -> None:
        look = (height, beat, colour, playing)
        if (look, motion) != (self.look, self.motion):
            if motion != self.motion:
                self.offset = 0.0  # a page stands still; a fixed line's next step moves it
            self.look, self.motion = look, motion
            self.paint()

    def paint(self) -> None:
        """All of it: after a change of size, colour or rows."""
        height, beat, colour, playing = self.look
        theme, canvas = self.theme, self.canvas
        back = blend(theme["bg"], theme["fg"], 0.045)
        self.strong = blend(back, colour, 0.85 if playing else 0.4)
        self.pale = blend(back, colour, 0.4)
        canvas.delete("all")
        self.items, self.names = {}, {}
        canvas.configure(width=round(self.span * beat), height=height, bg=back)
        self.grid_at = 0.0
        if self.kind == "keyboard":
            self._paint_keys()
            return
        if self.kind == "scope":
            self._paint_scope(back)
            return
        # under a fixed line the beats move too: a bar more at each side
        lines = range(self.span + 9) if self.fixed else range(1, self.span)
        for n in lines:
            line = blend(back, theme["gutter"], 0.75 if n % 4 == 0 else 0.22)
            canvas.create_line(n * beat, 0, n * beat, height, fill=line, tags="grid")
        self.head = canvas.create_line(-5, 0, -5, height, fill=theme["ok"], width=2)
        if self.kind != "punchcard":
            self._paint_page(back)
            return
        self.image = None
        for mark in self.card.page.marks:
            self.draw(mark)
        if self.card.preview:
            self.draw(Mark(0.0, self.span, (0.0, 1.0)))

    def _paint_keys(self) -> None:
        """The keys of the octaves heard, over the whole width: all in the
        player's colour, the white ones faint, the black ones only outlined."""
        height, beat, colour, _ = self.look
        back = self.theme["bg"]  # it shows through the black keys
        self.canvas.configure(bg=back)
        first, octaves = self.card.page.octaves()
        wide = (round(self.span * beat) - 1) / (7 * octaves + 1)
        faint = blend(back, colour, WHITE_KEY)
        line = blend(back, colour, KEY_LINE)
        self.keys = {}
        for semitone, black, x in sorted(library.piano_keys(octaves), key=lambda key: key[1]):
            self.keys[first + semitone] = self.canvas.create_rectangle(
                x * wide, 0, (x + (0.6 if black else 1)) * wide,
                height * 0.6 if black else height - 1, outline=line)  # fmt: skip
        self.plain = {n: back if n % 12 in library.BLACK_KEYS else faint for n in self.keys}
        self.keys_shown = None
        self._press(set())

    def _press(self, down: set[int]) -> None:
        """Those that sound in the player's colour."""
        if down == self.keys_shown:
            return
        self.keys_shown = down
        for note, item in self.keys.items():
            self.canvas.itemconfigure(item, fill=self.look[2] if note in down else self.plain[note])

    def _paint_scope(self, back: str) -> None:
        height, beat, _, _ = self.look
        width, line = round(self.span * beat), blend(back, self.theme["gutter"], 0.75)
        self.canvas.create_line(0, height / 2, width, height / 2, fill=line)
        self.canvas.create_line(width / 2, 0, width / 2, height, fill=line)  # a period
        self._draw_wave()

    def _draw_wave(self) -> None:
        """The scope's wave, over the whole width."""
        wave, (height, beat, _, _) = self.card.wave, self.look
        self.canvas.delete("wave")
        if len(wave) < 2:
            return
        step, half = round(self.span * beat) / (len(wave) - 1), height / 2 - 2
        points = [v for n, y in enumerate(wave) for v in (n * step, height / 2 - y / 100 * half)]
        self.canvas.create_line(*points, fill=self.strong, width=2, tags="wave")

    def _paint_page(self, back: str) -> None:
        height, beat, colour, _ = self.look
        size = (round(self.span * beat), height)
        bright, self.back = self.theme["fg"], back
        self.shades = [
            blend(back, colour, level / 70) if level <= 70
            else blend(colour, bright, (level - 70) / 45)
            for level in range(SHADES)
        ]  # fmt: skip
        if self.image is None or (self.image.width(), self.image.height()) != size:
            self.image = tk.PhotoImage(master=self.canvas, width=size[0], height=size[1])
            self.last_x = -1
        for tag in ("old", "new") if self.fixed else ("new",):
            self.canvas.create_image(0, 0, image=self.image, anchor="nw", tags=tag)
        if self.fixed:  # nothing is known of it ahead of the line: the ring's other end
            self.canvas.create_rectangle(
                self.line * beat, 0, size[0] + 1, height, fill=back, width=0
            )
        self.canvas.tag_raise(self.head)

    def add_levels(self, levels: list, now: float) -> None:
        """One more column at the playhead, as wide as the time since the last."""
        if self.image is None or not levels:
            return
        width, height = self.image.width(), self.image.height()
        x = min(width - 1, int(now % self.span * self.look[1]))
        last, self.last_x = self.last_x, x
        passed = (x - last) % width
        if last < 0 or passed > 0.5 * self.look[1]:  # the first, or after a pause
            spans = [(x, x)]
        elif x < last:  # over the edge
            spans = [(0, x)] + ([(last + 1, width - 1)] if last + 1 < width else [])
        else:
            spans = [(min(last + 1, x), x)]
        for first, until in spans:
            self._column(levels, first, until - first + 1, height)

    def _column(self, levels: list, first: int, wide: int, height: int) -> None:
        colours = self._level_colours if self.kind == "level" else self._band_colours
        rows = ["{" + f"{colour} " * wide + "}" for colour in colours(levels, height)]
        self.image.put(" ".join(rows), to=(first, 0))

    def _band_colours(self, levels: list[int], height: int) -> list[str]:
        """From the top down, the highest band first."""
        count = len(levels)
        found = (levels[count - 1 - y * count // height] for y in range(height))
        return [self.shades[max(0, min(100, int(level)))] for level in found]

    def _level_colours(self, levels: list[float], height: int) -> list[str]:
        """The average full, up to the peak pale, on the meters' dB scale; a
        peak that clips is red."""
        peak, rms = (round(meter_unit(float(v)) * height) for v in levels[:2])
        top = self.theme["meter_clip"] if levels[0] >= CLIP else self.pale
        body = min(rms, peak)
        return [self.back] * (height - peak) + [top] * (peak - body) + [self.strong] * body

    def draw(self, mark: Mark) -> None:
        height, beat, _, _ = self.look
        canvas, found = self.canvas, []
        top = round(NAME_SIZE * height) if self.named else 0  # room for the highest name
        shown = visuals.pieces(mark, self.span)
        if self.fixed:
            left = mark.beat - self.origin
            shown = [visuals.Piece(left, left + mark.length, 0.0)]
        for piece in shown:
            x0, x1 = piece.left * beat + self.offset, piece.right * beat + self.offset
            if isinstance(mark.what, tuple):
                found.append(self._wave(mark, piece, x0, x1, height))
                continue
            middle, part = self.card.page.row(mark.what)
            if isinstance(mark.what, str):  # a hit: how long it rings says little
                x1 = min(x1, x0 + 0.17 * max(beat, height))
            y = top + (height - top - 2) * (1 - middle) + 1
            thick = max(2.5, min(5.0, part * (height - top) - 1))
            found.append(canvas.create_rectangle(
                x0 + 1, y - thick / 2, max(x0 + 3, x1 - 1), y + thick / 2, width=0))  # fmt: skip
            if self.named and mark not in self.names:
                found += self._name(mark, x0 + 1, y - thick / 2, top)
        self.items.setdefault(mark, []).extend(found)  # pan=(-1, 1): the same mark twice
        canvas.tag_raise(self.head)
        self.colour(mark, self.strong)

    @property
    def named(self) -> bool:
        return self.card.want.names and self.kind == "punchcard"

    def _name(self, mark: Mark, x: float, y: float, size: int) -> list[int]:
        """Its name above the bar, unless another one of this page stands there."""
        canvas = self.canvas
        item = canvas.create_text(
            x, y + 1, anchor="sw", text=visuals.label(mark.what), font=(FONT_FAMILY, -size)
        )
        box = canvas.bbox(item)
        left, right = box[0] - self.offset, box[2] - self.offset
        # letters are lower than their box
        self.names[mark] = here = (left, right, y - 0.75 * size, y)
        page = mark.beat // self.span
        for other, there in self.names.items():
            if other == mark or not (self.fixed or other.beat // self.span == page):
                continue
            if (here[0] < there[1] and there[0] < here[1]
                    and here[2] < there[3] and there[2] < here[3]):  # fmt: skip
                canvas.delete(item)
                del self.names[mark]
                return []
        return [item]

    def _wave(self, mark: Mark, piece: visuals.Piece, x0: float, x1: float, height: int) -> int:
        second, rate = mark.what
        per = 60.0 / self.card.tab.host.tempo()
        columns = max(1, int(x1 - x0) - 1)
        found = []
        if self.card.sound is not None:
            found = visuals.wave(
                self.card.sound, second + piece.skip * per * rate, rate,
                (piece.right - piece.left) * per, columns)  # fmt: skip
        middle, half = height / 2, height / 2 - 1
        if not found:  # no file here (a guest): that it plays
            return self.canvas.create_rectangle(x0 + 1, middle - 2, x1 - 1, middle + 2, width=0)
        top = [(x0 + 1 + k, middle - max(0.5, hi * half)) for k, (_, hi) in enumerate(found)]
        low = [(x0 + 1 + k, middle - min(-0.5, lo * half)) for k, (lo, _) in enumerate(found)]
        outline = [v for point in (*top, *reversed(low)) for v in point]
        return self.canvas.create_polygon(*outline, *outline[-2:], width=0)

    def colour(self, mark: Mark, colour: str) -> None:
        for item in self.items.get(mark, ()):
            self.canvas.itemconfigure(item, fill=colour)

    @property
    def fixed(self) -> bool:
        return self.motion == "notes"

    @property
    def line(self) -> float:
        """Where a fixed line stands, in beats: the same for every kind, so that
        cards below each other show the same moment at the same place."""
        return self.span - min(AHEAD, self.span / 8)

    def _scroll(self, now: float) -> None:
        """The line stays, what it is over moves to the left."""
        beat, canvas, width = self.look[1], self.canvas, round(self.span * self.look[1])
        line = self.line
        canvas.coords(self.head, line * beat - 1, 0, line * beat - 1, self.look[0])
        grid = (now // 4 * 4 - (self.span + 3) // 4 * 4 - now + line) * beat
        canvas.move("grid", grid - self.grid_at, 0)
        self.grid_at = grid
        if self.kind != "punchcard":  # the page as a ring: cut at the playhead
            at = now % self.span * beat
            canvas.coords("new", line * beat - at, 0)
            canvas.coords("old", line * beat - at - width, 0)
            return
        if not self.card.page.marks:
            self.origin = now
        offset = (self.origin - now + line) * beat
        for items in self.items.values():
            for item in items:
                canvas.move(item, offset - self.offset, 0)
        self.offset = offset

    def tick(self, now: float, gone: list[Mark]) -> None:
        """The playhead at `now`; behind it what sounded on this page, before
        it, pale, what is left of the last one (or, the line fixed, what is
        to come)."""
        if self.kind == "scope":  # no beats
            return
        if self.kind == "keyboard":
            lift = visuals.LIFT * self.card.tab.cards.beats.bpm / 60
            self._press(self.card.page.keys(now, lift))
            return
        for mark in gone:
            self.names.pop(mark, None)
            for item in self.items.pop(mark, ()):
                self.canvas.delete(item)
        bright = self.theme["fg"]
        if self.fixed:
            self._scroll(now)
            for mark in self.card.page.marks:
                sounds = mark.beat <= now < mark.beat + mark.length
                plain = bright if sounds and not isinstance(mark.what, tuple) else self.strong
                self.colour(mark, self.pale if mark.beat > now else plain)
            return
        page = now // self.span
        for mark in self.card.page.marks:
            sounds = mark.beat <= now < mark.beat + mark.length
            if sounds and not isinstance(mark.what, tuple):
                self.colour(mark, bright)
            else:
                self.colour(
                    mark, self.strong if mark.beat // self.span == page or sounds else self.pale
                )
        x = now % self.span * self.look[1]
        self.canvas.coords(self.head, x, 0, x, self.look[0])


class _Picture(Drawing):
    """One card: what it knows of its player, and its drawing in the editor."""

    def __init__(self, tab: EditorTab, want: Want) -> None:
        self.tab, self.want = tab, want
        self.name, self.kind, self.span = want.name, want.kind, want.span
        self.page = visuals.Page(want.span)
        self.wave: list[int] = []  # a scope's: -100..100
        self.sound = None  # the file of a loop (audio_file.Sound)
        self.asked = ""  # its path
        self.preview = False  # it shows the file, nothing was heard yet
        self.twins: list[Drawing] = []  # on the projection
        super().__init__(self, tab.text, tab.theme)
        self.canvas.configure(cursor="xterm")
        # over the room below the line: what is lit in the line (a sounding step)
        # would fill it too
        self.cover = tk.Frame(tab.text, bg=tab.theme["bg"], cursor="xterm")

    def twin(self, master: tk.Misc, theme: dict) -> Drawing:
        """The card once more, in another widget."""
        self.twins.append(Drawing(self, master, theme))
        return self.twins[-1]

    def drop_twin(self, twin: Drawing) -> None:
        if twin in self.twins:
            self.twins.remove(twin)
        twin.destroy()

    @property
    def drawn(self) -> list[Drawing]:
        """Where it can be seen (in the editor not before it was in view)."""
        return [d for d in (self, *self.twins) if d.look is not None]

    def hide(self) -> None:
        self.canvas.place_forget()
        self.cover.place_forget()

    def destroy(self) -> None:
        for twin in list(self.twins):
            self.drop_twin(twin)
        super().destroy()
        self.cover.destroy()

    def repaint(self) -> None:
        for drawing in self.drawn:
            drawing.paint()

    # --- what is heard -------------------------------------------------------------

    def note(self, item: dict) -> None:
        if self.preview:
            self.preview = False
            self.repaint()
        file = self.page.file
        new, changed = self.page.add(item)
        if self.page.file != file:
            self.sound = None
            self.ask_sound(self.page.file)
        if self.kind not in NOTES:
            return
        if changed:
            self.repaint()
            return
        if self.kind == "keyboard":  # the next tick presses the keys
            return
        for drawing in self.drawn:
            for mark in new:
                drawing.draw(mark)

    def heard(self, values: list, now: float) -> None:
        """How it sounds at beat `now`: see visuals.KINDS."""
        if self.kind == "scope":
            self.wave = values
        for drawing in self.drawn:
            if self.kind == "scope":
                drawing._draw_wave()
            else:
                drawing.add_levels(values, now)

    def run(self, now: float, fixed: bool) -> None:
        """It is beat `now`, everywhere it can be seen."""
        gone = self.page.drop(now, fixed)
        for drawing in self.drawn:
            drawing.tick(now, gone)

    def ask_sound(self, path: str) -> None:
        def got(sound) -> None:
            if sound is not None and path == self.asked:  # not an older file
                self.sound = sound
                if self.canvas.winfo_exists():
                    self.repaint()

        self.asked = path
        self.tab.host.sound_of(path, got)

    def ask_preview(self, text: str, line: int) -> None:
        """A loop's file, pale, before it was played."""
        call = sample_edit.find(text, line)
        if call is None:
            return

        def got(path: str) -> None:
            if path and not self.page.marks:
                self.preview = True
                self.ask_sound(path)

        self.tab.host.loop_file(call.name, got)


class Visuals:
    """The cards of one tab."""

    def __init__(self, tab: EditorTab) -> None:
        self.tab = tab
        self.on, self.place, self.motion = False, "comments", "line"
        self.paused: frozenset[str] = frozenset()  # kinds (monitor.Relief)
        self.kinds: tuple[str, ...] = KINDS[:1]  # at the player lines
        self.pictures: list[_Picture] = []
        self.beats = visuals.Beats()
        self.job: str | None = None

    def configure(self, on: bool, place: str, kind: str, motion: str) -> None:
        """`kind`: one of visuals.KINDS or "both"."""
        self.on = on
        self.place = place if place in PLACES else PLACES[0]
        self.kinds = KINDS[:2] if kind == "both" else (kind if kind in KINDS else KINDS[0],)
        self.motion = motion if motion in MOTIONS else MOTIONS[0]
        self.update()

    def pause(self, kinds: frozenset[str]) -> None:
        """The sound needs the computer: these stand still, pale, and cost
        nothing. They keep their place, so no line of code moves."""
        if kinds != self.paused:
            self.paused = kinds
            self.draw()

    def players_of(self, kind: str) -> frozenset[str]:
        """Who has a picture of this kind, now: only theirs is measured. A
        group is the sum of its players, "d1+d2"."""
        if kind in self.paused:
            return frozenset()
        return frozenset(p.want.sound for p in self.pictures if p.kind == kind)

    # --- which cards ------------------------------------------------------------------

    def _of_comment(self, view: View, text: str, groups: dict) -> list[Want]:
        who = view.players or tuple(
            p.name for p in self.tab.players if p.line <= view.line <= p.end_line
        )
        if not who:  # behind `drums = Group(d1, d2)`
            who = tuple(n for n, found in launcher.groups(text).items() if found[0] == view.line)
        found = []
        for name in who:
            inside = groups.get(name, ())
            for kind in view.kinds:
                names = view.names and kind == "punchcard"
                if inside and kind in NOTES:  # notes do not add up: a card each
                    found += [Want(n, kind, view.span, view.line, names=names) for n in inside]
                else:
                    found.append(
                        Want(name, kind, view.span, view.line, members=inside, names=names)
                    )
        return found

    def wanted(self, text: str) -> list[Want]:
        """Those of the comments, then, if every player line is to have some,
        those of the players no comment names."""
        tab = self.tab
        if not self.on or tab.plain:
            return []
        groups = visuals.members(text)
        found = [w for view in visuals.views(text) for w in self._of_comment(view, text, groups)]
        if self.place != "comments":
            named = {want.name for want in found}
            lines = text.split("\n")
            for p in tab.players:
                if p.name not in named:
                    source = "\n".join(lines[p.line - 1 : p.end_line])
                    found += [Want(p.name, k, SPAN, p.end_line, p.line, source) for k in self.kinds]
        return found

    def update(self) -> None:
        """After an edit. A card that was there stays, with what it shows, also
        when its line was edited: the old code still sounds."""
        tab = self.tab
        text = tab.get_text() if self.on else ""
        wants = self.wanted(text)
        old = list(self.pictures)
        kept: list[_Picture | None] = [None] * len(wants)
        for same in (
            lambda a, b: a.source == b.source and a.at == b.at,
            lambda a, b: a.source == b.source,
            lambda a, b: True,
        ):
            for n, want in enumerate(wants):
                if kept[n] is None:
                    kept[n] = next((p for p in old if _alike(p.want, want) and same(p.want, want)),
                                   None)  # fmt: skip
                    if kept[n] is not None:
                        old.remove(kept[n])
        for picture in old:
            picture.destroy()
        for n, want in enumerate(wants):
            picture = kept[n] or self._new(want)
            changed = kept[n] is None or picture.want.source != want.source
            picture.want = want
            if changed and not picture.page.marks and picture.kind == "punchcard":
                picture.ask_preview(text, want.line or self._line_of(want.name))
            kept[n] = picture
        self.pictures = kept
        self._make_room()
        tab._draw_gutter()

    def _line_of(self, name: str) -> int:
        """The line that plays for this name, 0 if there is none."""
        player = sounding_lines(self.tab.players, self.tab.started_lines()).get(name)
        return player.line if player is not None else 0

    def _new(self, want: Want) -> _Picture:
        picture = _Picture(self.tab, want)
        for widget in (picture.cover, picture.canvas):
            widget.bind("<Button-1>", lambda e, p=picture: self._clicked(p))
            for event in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                widget.bind(event, self._wheel)
        return picture

    def _clicked(self, picture: _Picture) -> None:
        self.tab.text.mark_set("insert", f"{picture.want.at}.end")
        self.tab.text.focus_set()

    def _wheel(self, event) -> str:
        up = event.num == 4 or event.delta > 0
        self.tab.text.yview_scroll(-3 if up else 3, "units")
        return "break"

    # --- where --------------------------------------------------------------------------

    def _behind(self, picture: _Picture) -> bool:
        return self.place == "behind" and bool(picture.want.line)

    def _height(self, picture: _Picture) -> int:
        return card_height(picture.want, self._behind(picture), self.tab.line_height)

    def _make_room(self) -> None:
        """Below each line as much as its cards need."""
        text = self.tab.text
        for tag in text.tag_names():
            if tag.startswith(ROOM):
                text.tag_delete(tag)
        room: dict[int, int] = {}
        for picture in self.pictures:
            if not self._behind(picture):
                at = picture.want.at
                room[at] = room.get(at, GAP) + self._height(picture) + GAP
        for line, pixels in room.items():
            text.tag_configure(f"{ROOM}{pixels}", spacing3=pixels)
            text.tag_add(f"{ROOM}{pixels}", f"{line}.0", f"{line + 1}.0")

    def _sounding(self) -> dict[str, int]:
        """{player that plays: its line here, 0 if it has none}."""
        tab = self.tab
        found = sounding_lines(tab.players, tab.started_lines())
        return {n: found[n].line if n in found else 0 for n in tab.player_states}

    def _plays(self, picture: _Picture, sounding: dict[str, int]) -> bool:
        if picture.kind in self.paused:
            return False
        lines = [sounding[name] for name in picture.want.players if name in sounding]
        return any(picture.want.line in (0, line) for line in lines)

    def _colour(self, picture: _Picture) -> str:
        line = picture.want.line or self._line_of(picture.want.players[0])
        return self.tab.block_colours.get(line) or self.tab.theme["muted"]

    def shown(self) -> tuple[Shown, ...]:
        """The cards, for the projection: equal as long as it need not draw anew."""
        if not self.pictures:
            return ()
        sounding = self._sounding()
        return tuple(
            Shown(
                p,
                p.want.at,
                self._behind(p),
                self._colour(p),
                self._plays(p, sounding),
                self.motion,
            )  # fmt: skip
            for p in self.pictures
        )

    def draw(self) -> None:
        """Put the cards at their lines, as scrolled now (with the gutter)."""
        tab = self.tab
        if not self.pictures:
            return
        sounding = self._sounding()
        used: dict[int, int] = {}  # line -> pixels its cards took (down, or to the right)
        for picture in self.pictures:
            want, behind = picture.want, self._behind(picture)
            info = tab.text.dlineinfo(f"{want.at}.0")
            if info is None:
                picture.hide()
                continue
            height, beat = self._height(picture), beat_width(want, behind, tab._char)
            playing = self._plays(picture, sounding)
            picture.show(height, beat, self._colour(picture), playing, self.motion)
            if behind:
                picture.cover.place_forget()
                x = info[0] + info[2] + 2 * tab._char + used.get(want.at, 0)
                y = info[1] + 2
                used[want.at] = used.get(want.at, 0) + round(picture.span * beat) + tab._char
            else:
                x, y = info[0], info[1] + tab.line_height + used.get(want.at, 0)
                picture.cover.place(
                    x=0, y=y, relwidth=1, height=height + 2 * GAP, bordermode="outside"
                )
                y += GAP
                used[want.at] = used.get(want.at, 0) + height + GAP
            # outside: as dlineinfo counts, the text's padding included
            picture.canvas.place(x=x, y=y, bordermode="outside")
            tk.Misc.lift(picture.canvas)

    # --- what sounds --------------------------------------------------------------------

    def coming(self, items: list[dict], bpm: float, latency: float) -> None:
        """Notes as they are sent, `latency` seconds before they sound: a
        fixed line shows them run up to it."""
        if self.motion == "notes":
            self._take(items, bpm, time.monotonic() + latency)

    def notes(self, items: list[dict], bpm: float) -> None:
        """Notes as they sound."""
        if self.motion == "line":
            self._take(items, bpm, time.monotonic())

    def _take(self, items: list[dict], bpm: float, now: float) -> None:
        active = [p for p in self.pictures if p.kind not in self.paused]
        if not active:
            return
        lines = {n: p.line for n, p in sounding_lines(
            self.tab.players, self.tab.started_lines()).items()}  # fmt: skip
        for item in items:
            if item.get("beat") is not None:
                self.beats.heard(float(item["beat"]), now, bpm)
            name = item.get("player")
            for picture in active:
                if picture.name == name and picture.want.line in (0, lines.get(name)):
                    picture.note(item)
        if self.job is None:
            self._tick()

    def heard(self, kind: str, found: dict[str, list]) -> None:
        """How the players sound now, for the pictures of this kind: {name:
        [0..100 per band]}, {name: [-100..100 of a wave]} or {name: [peak, rms]}."""
        now = self.beats.now(time.monotonic())
        if now is None or not self.players_of(kind):
            return
        sounding = self._sounding()
        for picture in self.pictures:
            values = found.get(picture.want.sound) if picture.kind == kind else None
            if values and self._plays(picture, sounding):
                picture.heard(values, now)

    def _tick(self) -> None:
        self.job = None
        now = self.beats.now(time.monotonic())
        sounding = self._sounding()
        still = all(picture.kind in self.paused for picture in self.pictures)  # or none at all
        if now is None or not sounding or still or not self.tab.winfo_ismapped():
            return  # the next note starts it again
        for picture in self.pictures:
            if self._plays(picture, sounding):
                picture.run(now, self.motion == "notes")
        self.job = self.tab.after(TICK_MS[self.motion], self._tick)

    def close(self) -> None:
        if self.job is not None:
            self.tab.after_cancel(self.job)
            self.job = None
        for picture in self.pictures:
            picture.destroy()
        self.pictures = []


def _alike(a: Want, b: Want) -> bool:
    """The same card, if it moved."""
    return (a.name, a.kind, a.span, bool(a.line)) == (b.name, b.kind, b.span, bool(b.line))
