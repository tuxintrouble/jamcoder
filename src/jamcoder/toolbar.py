"""The toolbar in the status row: groups of buttons at its left (after
`☰ tabs`) and its right (before panic). Each button is an icon
(toolbar_icons) for a menu entry; the arrangement (toolbar_items) is in
the settings. Drag a button onto another to put it there, drag a group by
its divider; a right click offers the same and adding, renaming, groups."""

from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont
from collections.abc import Callable

from . import menu_guard, prompts
from . import toolbar_icons as icons
from . import toolbar_items as tb
from .theme import blend
from .widgets import Tooltip, hover_ring

SETTING = "toolbar_groups"
DRAG_PX = 6  # this far with the button down, a click becomes a drag
ON = "on"  # mark(): a switch that is on


class Toolbar:
    def __init__(
        self,
        left: tk.Frame,
        right: tk.Frame,
        theme: dict,
        font,
        settings: dict,
        commands: Callable[[], dict[str, tuple]],
    ) -> None:
        """`left`, `right`: the frames the groups go in. `commands()`:
        label -> (label, keys text, key sequences, command, menu path) of
        the menus now; the path (`Tools › Browser`) is the tooltip."""
        self.sides = {tb.LEFT: left, tb.RIGHT: right}
        self.theme, self.font, self.settings = theme, font, settings
        self.commands = commands
        self.on_hide = self.show  # the app's: its View menu entry goes along
        self.buttons: dict[str, tk.Canvas] = {}
        self.marks: dict[str, tuple[str, str]] = {}  # a switch that is on: (theme colour, note)
        self.dividers: list[tk.Frame] = []  # one per group, by group
        self._frames: list[tk.Frame] = []
        self._drag: dict | None = None
        size = tkfont.Font(font=font).metrics("linespace")
        self.size = max(14, size - 2)
        for frame in self.sides.values():
            frame.bind("<Button-3>", self.menu)
        self.build()

    # --- the arrangement -------------------------------------------------------

    def groups(self) -> list[tb.Group]:
        return tb.groups(self.settings.get(SETTING))

    def store(self, found: list[tb.Group]) -> None:
        self.settings[SETTING] = tb.stored(found)
        self.build()

    def shown(self) -> bool:
        """Off, the row keeps the tab list, the load and panic only."""
        return not self.settings.get("toolbar_off", False)

    def show(self, on: bool) -> None:
        self.settings["toolbar_off"] = not on
        self.build()

    def reset(self) -> None:
        self.settings.pop(SETTING, None)
        self.build()

    def available(self) -> dict[str, tuple]:
        found = self.commands()
        return {i.key: found[i.label] for i in tb.ITEMS if i.label in found}

    def mark(self, key: str, colour: str | None, note: str = "") -> None:
        """A button in this colour of the theme, or ON: a switch that is on
        (the blue of a pressed switch); None: as the others. `note` goes into
        its tooltip."""
        if colour is None:
            self.marks.pop(key, None)
        else:
            self.marks[key] = (colour, note)
        if key in self.buttons:
            self._draw_icon(key)

    def _tip(self, key: str, tip: str) -> str:
        note = self.marks.get(key, ("", ""))[1]
        return f"{tip} · {note}" if note else tip

    def _draw_icon(self, key: str, under_mouse: bool = False) -> None:
        theme = self.theme
        plain, accent = ("fg", "error") if under_mouse else ("muted", "muted")
        back = theme["panel"]
        if key in self.marks:
            plain = accent = self.marks[key][0]
            if plain == ON:  # a switch that is on: as a pressed switch elsewhere
                plain = accent = "fg"
                back = theme["select"]
        self.buttons[key].configure(bg=back)
        icons.draw(self.buttons[key], tb.BY_KEY[key].icon, self.size, theme[plain], theme[accent])

    # --- building --------------------------------------------------------------

    def build(self) -> None:
        for frame in self._frames:
            frame.destroy()
        self._frames, self.dividers, self.buttons = [], [], {}
        if not self.shown():
            return
        there = self.available()
        theme = self.theme
        line = blend(theme["panel"], theme["muted"], 0.6)
        for g, group in enumerate(self.groups()):
            frame = tk.Frame(self.sides[group.side], bg=theme["panel"])
            frame.pack(side=tk.LEFT, padx=(4, 0))
            frame.group_frame = g
            self._frames.append(frame)
            divider = tk.Frame(frame, bg=line, width=1, height=self.size, cursor="fleur")
            divider.pack(side=tk.LEFT, padx=(2, 4), pady=2)
            divider.group = g
            divider.bind("<ButtonPress-1>", lambda e, g=g: self._press(e, ("group", g)))
            divider.bind("<B1-Motion>", self._motion)
            divider.bind("<ButtonRelease-1>", self._release)
            divider.bind("<Button-3>", lambda e, g=g: self.menu(e, group=g))
            Tooltip(divider, f"{group.name} · drag to move", theme, self.font)
            self.dividers.append(divider)
            frame.bind("<Button-3>", lambda e, g=g: self.menu(e, group=g))
            for key in group.items:
                if key in there:
                    self._button(frame, key, there[key], g)

    def _button(self, frame: tk.Frame, key: str, entry: tuple, group: int) -> None:
        theme, size = self.theme, self.size
        _label, keys, _seqs, command, path = entry
        button = tk.Canvas(frame, width=size, height=size, bg=theme["panel"],
                           highlightthickness=0, cursor="hand2")  # fmt: skip
        self.buttons[key] = button
        # calm as the rest of the bar (muted, the red dot too); under the
        # mouse in the text colour and with its red
        self._draw_icon(key)
        button.pack(side=tk.LEFT, padx=(0, 5), pady=1)
        hover_ring(button, theme)
        button.bind("<Enter>", lambda e, k=key: self._draw_icon(k, True), add="+")
        button.bind("<Leave>", lambda e, k=key: self._draw_icon(k), add="+")
        tip = f"{path} · {keys}" if keys else path
        Tooltip(button, lambda k=key: self._tip(k, tip), theme, self.font)
        button.bind("<ButtonPress-1>", lambda e, k=key: self._press(e, ("item", k)))
        button.bind("<B1-Motion>", self._motion)
        button.bind("<ButtonRelease-1>", lambda e, c=command: self._release(e, c))
        button.bind("<Button-3>", lambda e, k=key, g=group: self.menu(e, key=k, group=g))
        button.key, button.group = key, group

    # --- dragging --------------------------------------------------------------

    def _press(self, event, what: tuple) -> None:
        self._drag = {"what": what, "x": event.x_root, "y": event.y_root, "moved": False}

    def _motion(self, event) -> None:
        drag = self._drag
        far = drag and abs(event.x_root - drag["x"]) + abs(event.y_root - drag["y"]) >= DRAG_PX
        if far and not drag["moved"]:
            drag["moved"] = True
            event.widget.configure(cursor="fleur")

    def _release(self, event, command: Callable | None = None) -> None:
        drag, self._drag = self._drag, None
        if not drag:
            return
        if not drag["moved"]:
            if command is not None:
                command()
            return
        under = event.widget.winfo_containing(event.x_root, event.y_root)
        self.drop(drag["what"], under, event.x_root)

    def drop(self, what: tuple, under, x_root: int) -> None:
        """What was dragged (("item", key) or ("group", index)), let go over
        `under` (a widget, or None: nothing changes)."""
        found = self.groups()
        target = self._target(under, x_root)
        if target is None:
            self.build()  # the cursor back
            return
        kind, value = what
        group, place, side = target
        if kind == "item":
            if group is None:  # the free part of a side: into its last group
                same = [n for n, g in enumerate(found) if g.side == side]
                if not same:
                    found = tb.new_group(found, None, side)
                    same = [len(found) - 1]
                group, place = same[-1], None
            self.store(tb.put(found, value, group, place))
        else:
            self.store(tb.group_put(found, value, group, side))

    def _target(self, under, x_root: int) -> tuple[int | None, int | None, str] | None:
        """(group, place in it, side) under the pointer; None off the toolbar."""
        found = self.groups()
        while under is not None:
            key = getattr(under, "key", None)
            if key in self.buttons and self.buttons[key] is under:
                g = under.group
                i = found[g].items.index(key)
                after = x_root > under.winfo_rootx() + under.winfo_width() // 2
                return g, i + int(after), found[g].side
            if getattr(under, "group", None) is not None:  # a divider: the group's start
                return under.group, 0, found[under.group].side
            if getattr(under, "group_frame", None) is not None:
                return under.group_frame, None, found[under.group_frame].side
            for side, frame in self.sides.items():
                if under is frame:
                    return None, None, side
            parent = under.master
            under = parent if parent is not under else None
        return None

    # --- the right-click menu ----------------------------------------------------

    def _do(self, change: Callable[[list[tb.Group]], list[tb.Group]]) -> Callable[[], None]:
        return lambda: self.store(change(self.groups()))

    def menu_entries(self, key: str | None = None, group: int | None = None) -> list[tuple]:
        """The right-click menu as (kind, label, command, extra): the
        button's entries, its group's, then the toolbar's. `extra` is a
        cascade's entries."""
        if not self.shown():
            return [("command", "show toolbar", lambda: self.on_hide(True), None)]
        found = self.groups()
        sep = ("separator", "", None, None)
        out: list[tuple] = []
        if key is not None:
            tip = tb.BY_KEY[key].tip
            out += [
                ("heading", tip, None, None),
                ("command", "← move left", self._do(lambda f: tb.stepped(f, key, -1)), None),
                ("command", "move right →", self._do(lambda f: tb.stepped(f, key, 1)), None),
            ]
            others = [
                ("command", g.name, self._do(lambda f, n=n: tb.put(f, key, n)), None)
                for n, g in enumerate(found)
                if n != group
            ]
            if others:
                out.append(("cascade", "to group", None, others))
            out += [("command", f"remove {tip}", self._do(lambda f: tb.removed(f, key)), None), sep]
        if group is not None and group < len(found):
            left = self._do(lambda f: tb.group_moved(f, group, -1))
            right = self._do(lambda f: tb.group_moved(f, group, 1))
            out += [
                ("heading", f"group: {found[group].name}", None, None),
                ("command", "← move group left", left, None),
                ("command", "move group right →", right, None),
                ("command", "rename group…", lambda: self.rename(group), None),
                ("command", "remove group", self._do(lambda f: tb.group_removed(f, group)), None),
            ]  # fmt: skip
            there = self.available()
            adding = [
                ("command", tb.BY_KEY[k].tip, self._do(lambda f, k=k: tb.put(f, k, group)), None)
                for k in tb.unused(found)
                if k in there
            ]
            if adding:
                out.append(("cascade", "add", None, adding))
            out.append(sep)
        after = group if group is not None and group < len(found) else None
        out += [
            ("command", "new group", self._do(lambda f: tb.new_group(f, after)), None),
            ("command", "reset toolbar", self.reset, None),
            ("command", "hide toolbar", lambda: self.on_hide(False), None),
        ]
        return out

    def rename(self, group: int) -> None:
        found = self.groups()
        window = self.sides[tb.LEFT].winfo_toplevel()
        name = prompts.ask_text(window, "Rename group", "name", self.theme,
                                initial=found[group].name, ok="rename")  # fmt: skip
        if name:
            self.store(tb.renamed(self.groups(), group, name))

    def _new_menu(self, parent) -> tk.Menu:
        theme = self.theme
        return tk.Menu(parent, tearoff=False, bg=theme["panel"], fg=theme["fg"],
                       activebackground=theme["select"], activeforeground=theme["fg"],
                       disabledforeground=theme["muted"], font=self.font)  # fmt: skip

    def _fill(self, menu: tk.Menu, entries: list[tuple]) -> None:
        for kind, label, command, extra in entries:
            if kind == "separator":
                menu.add_separator()
            elif kind == "heading":
                menu.add_command(label=label, state=tk.DISABLED)
            elif kind == "cascade":
                sub = self._new_menu(menu)
                self._fill(sub, extra)
                menu.add_cascade(label=label, menu=sub)
            else:
                menu.add_command(label=label, command=command)

    def menu(self, event, key: str | None = None, group: int | None = None) -> str:
        menu = self._new_menu(self.sides[tb.LEFT])
        self._fill(menu, self.menu_entries(key, group))
        menu_guard.close_on_leave(menu)
        menu_guard.popup(menu, event.x_root, event.y_root)
        return "break"
