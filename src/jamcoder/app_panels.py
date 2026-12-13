"""The part of the main window that places its panels: controller, console
and OSC stream, docked, detached or hidden, and auto-hide at the edges."""

from __future__ import annotations

import re
import time
import tkinter as tk
from tkinter import ttk

from . import (
    docking,
    panels,
)
from .controller_panel import ControllerPanel
from .keys import breaking
from .osc_window import OscView, OscWindow

SASH = 7  # height of the handle between editor and panels
HOVER_MS = 100  # how often the pointer is looked at for auto-hide
HOVER_IDLE_MS = 500  # the same while no edge hides its panels


def midi_text(state: dict | None) -> str:
    """'midi: APC mini mk2' if hardware is connected, else nothing."""
    state = state or {}
    if not state.get("connected"):
        return ""
    name = str(state.get("port") or state.get("device") or "on")
    name = re.sub(r"\s+\d+:\d+$", "", name)  # ALSA's client:port numbers
    first, _, rest = name.partition(":")  # "APC mini mk2:APC mini mk2 Control"
    return f"midi: {first if rest.startswith(first) else name}"[:30]


def midi_text_all(states) -> str:
    """The same for every device: its name for one, the count for more."""
    connected = [s for s in states if s.get("connected")]
    if len(connected) > 1:
        return f"midi: {len(connected)} devices"
    return midi_text(connected[0] if connected else None)


class PanelPart:
    """Mixed into `App`; uses its window, settings and backend."""

    # --- controller panel -------------------------------------------------------

    def _controller_event(self, state: dict) -> None:
        """A device's state (`name` tells which; the agent sends one event per
        device). Each device has a panel: those in a window of their own, one
        each; the docked ones share the panel below the editor, a tab each.
        `_controller_name` is the device chosen last (the newest, or the tab
        clicked): the View menu and learning are about it."""
        name = str(state.get("name") or "")
        states = self._controller_states
        if state.get("present", True):
            if name not in states:
                self._controller_name = name  # a new device: chosen
            states[name] = state
        else:
            if name:
                states.pop(name, None)
            else:  # an agent without names: its only one went
                states.clear()
        if self._controller_name not in states:
            self._controller_name = next(reversed(states), None)
        self._controller_state = states.get(self._controller_name)
        page = state.get("page") if state.get("kind") == "grid" else None
        if page and page[0] != self._pad_page:  # a pad controller turned its columns
            self._pad_page = page[0]
            self.device_bank(int(page[0]))
        self._show_midi()
        # never shown from here: importing or creating a controller in code, or
        # plugging the device in, leaves the panels as the user set them (F6)
        self._place_controller()

    def select_controller(self, name: str) -> None:
        """Choose this device: its tab below, or its window to the front."""
        if name not in self._controller_states:
            return
        self._controller_name = name
        self._controller_state = self._controller_states[name]
        self._place_controller()
        found = self._windows.get(name)
        if found is not None:
            found[0].lift()

    def _places(self) -> tuple[list[str], list[str]]:
        """The devices docked and those in a window, in the order they came."""
        docked, windowed = [], []
        chosen = self.settings.get("docked")
        for name, state in self._controller_states.items():
            (docked if docking.docked(state, chosen) else windowed).append(name)
        return docked, windowed

    def _panel_of(self, name: str | None):
        """The panel that shows this device now, or None."""
        if name in self._windows:
            return self._windows[name][1]
        if self._dock_up and name == self._docked_name:
            return self._docked
        return None

    def _show_midi(self) -> None:
        """Status line: is a MIDI controller connected, and which."""
        if not self.backend.capabilities.controller:
            return
        states = list(self._controller_states.values())
        connected = any(s.get("connected") for s in states)
        self.status_midi.set(midi_text_all(states))
        # neutral, not green: green means "plays" (audit U26)
        self.midi_label.configure(fg=self.theme["fg" if connected else "muted"])

    def _controller_toggled(self) -> None:
        """The user showed or hid the panel: remembered for the next start."""
        self.settings["controller"] = self.show_controller.get()
        self._place_controller()
        self._save_settings_soon()

    def _detach_toggled(self) -> None:
        """View > Arrange > Controller in a window: for the device shown,
        remembered; unless its code says `dock=`."""
        state = self._controller_state or {}
        if docking.from_code(state):
            self.detach_controller.set(not state.get("dock"))
            self.say(f"dock={bool(state.get('dock'))} in the code")
            return
        if state:
            chosen = self.settings.setdefault("docked", {})
            chosen[docking.device_key(state)] = not self.detach_controller.get()
            self._save_settings_soon()
        self._place_controller()

    def toggle_controller(self) -> None:
        if self.backend.capabilities.controller:
            self.show_controller.set(not self.show_controller.get())
            self._controller_toggled()

    def _controller_wanted(self) -> bool:
        """Shown for good (View menu, F6), or for now while the pointer is
        at the bottom edge and there is a controller to show."""
        if self.show_controller.get():
            return True
        return self._hover("bottom") and bool(self._places()[0])

    # --- docks: console and OSC stream at the right or the bottom -----------------
    # Each edge has a dock: at the right the panels in it are stacked, at the
    # bottom they stand side by side, each taking half. The dock is in the
    # window only while something is in it; its width (right) or height
    # (bottom) is remembered per edge.

    @property
    def console_side(self) -> str:
        return panels.console_side(self.settings.get("console_side"))

    @property
    def osc_side(self) -> str:
        return panels.osc_side(self.settings.get("osc_side"))

    def _dock_parent(self, edge: str) -> ttk.PanedWindow:
        return self.split if edge == "right" else self.pane

    def _console_pane(self) -> ttk.PanedWindow:
        return self.docks[self.console_side]

    def _dock_shown(self, edge: str) -> bool:
        return str(self.docks[edge]) in self._dock_parent(edge).panes()

    def _console_shown(self) -> bool:
        return self._dock_shown(self.console_side) and str(self.log_frame) in (
            self._console_pane().panes()
        )

    def _dock_wanted(self, edge: str) -> list[tk.Misc]:
        """What the dock at this edge shows now: the console when it is
        pinned (F4) or the edge shows its panels; the OSC stream while it is
        on, unless the edge hides its panels and the pointer is elsewhere."""
        out: list[tk.Misc] = []
        if self.console_side == edge and (self.show_console.get() or self._hover(edge)):
            out.append(self.log_frame)
        hidden = self.auto_hide[edge].get() and not self._revealed[edge]
        if self.osc_dock is not None and self.osc_side == edge and not hidden:
            out.append(self.osc_dock)
        return out

    def _place_docks(self) -> None:
        for edge, dock in self.docks.items():
            wanted = [str(widget) for widget in self._dock_wanted(edge)]
            parent, shown = self._dock_parent(edge), self._dock_shown(edge)
            if list(dock.panes()) == wanted and shown == bool(wanted):
                continue
            if shown:
                self._remember_size(edge)
            for name in dock.panes():
                dock.forget(name)
            for name in wanted:
                dock.add(name, weight=1)
            if wanted and not shown:
                parent.add(dock, weight=0)
            elif not wanted and shown:
                parent.forget(dock)
            if wanted:
                self._restore_size(edge)

    @staticmethod
    def _size_key(edge: str) -> str:
        return "console_width" if edge == "right" else "console_height"

    def _remember_size(self, only: str | None = None) -> None:
        for edge in [only] if only else panels.SIDES:
            dock = self.docks[edge]
            if self._dock_shown(edge) and dock.winfo_ismapped():
                size = dock.winfo_width() if edge == "right" else dock.winfo_height()
                if size >= panels.CONSOLE_MIN:
                    self.settings[self._size_key(edge)] = size

    def _restore_size(self, only: str | None = None, tries: int = 20) -> None:
        """Put the handle where the dock has its remembered width or height,
        and share the dock evenly between what is in it."""
        if self._closed:
            return
        for edge in [only] if only else panels.SIDES:
            if not self._dock_shown(edge):
                continue
            dock, paned, wide = self.docks[edge], self._dock_parent(edge), edge == "right"
            paned.update_idletasks()
            total = paned.winfo_width() if wide else paned.winfo_height()
            if total <= 1 or not dock.winfo_ismapped():  # not on screen yet
                if tries:
                    self.root.after(30, lambda edge=edge: self._restore_size(edge, tries - 1))
                continue
            default = panels.CONSOLE_WIDTH if wide else panels.CONSOLE_HEIGHT
            size = panels.console_height(self.settings.get(self._size_key(edge)), total, default)
            paned.sashpos(list(paned.panes()).index(str(dock)) - 1, total - size - SASH)
            if len(dock.panes()) == 2:
                dock.update_idletasks()
                along = dock.winfo_height() if wide else dock.winfo_width()
                dock.sashpos(0, max(0, (along - SASH) // 2))

    def set_console_size(self, size: int) -> None:
        """Width if the console is at the right, else height (of its dock)."""
        self.settings[self._size_key(self.console_side)] = panels.console_height(size)
        self._restore_size(self.console_side)

    def set_console_side(self, side: str) -> None:
        """Dock the console at the right or at the bottom; its text moves along."""
        side = panels.console_side(side)
        self.console_place.set(side)
        if side == self.console_side:
            return
        self._remember_size()
        text = self.logbox.get("1.0", "end-1c")
        if self._console_shown():
            self._console_pane().forget(self.log_frame)
        self.log_frame.destroy()
        self.settings["console_side"] = side
        self._build_console()
        if text:
            self.log(text)
        self._place_docks()
        self._save_settings()

    # --- the OSC stream: docked or in a window of its own ------------------------

    def show_osc(self) -> OscView | OscWindow | None:
        """What goes to the sound server, live; only sent while it is shown."""
        if not self.backend.capabilities.osc_stream:
            self.say(f"{self.backend.name}: no OSC stream")
            return None
        if self.osc_window is not None:
            self._raised(self.osc_window)
        if not self.osc_on.get():
            self.osc_on.set(True)
            self._osc_toggled()
        return self.osc_window if self.osc_side == "window" else self.osc_dock

    def toggle_osc(self) -> None:
        if self.osc_on.get():
            self.osc_on.set(False)
            self._osc_toggled()
        else:
            self.show_osc()

    def _osc_toggled(self) -> None:
        if self.osc_on.get() and not self.backend.capabilities.osc_stream:
            self.osc_on.set(False)
            self.say(f"{self.backend.name}: no OSC stream")
        self.settings["osc"] = self.osc_on.get()
        self._place_osc()
        self._save_settings()

    def set_osc_side(self, side: str) -> None:
        """The OSC stream at the right, at the bottom, or in a window."""
        side = panels.osc_side(side)
        self.osc_place.set(side)
        if side == self.osc_side:
            return
        self._remember_size()
        self._drop_osc()
        self.settings["osc_side"] = side
        self._place_osc()
        self._save_settings()

    def _place_osc(self) -> None:
        """Build or take away the OSC view as `osc_on` and the side say."""
        on = self.osc_on.get() and self.backend.capabilities.osc_stream
        side = self.osc_side
        if self.osc_window is not None and not (on and side == "window"):
            self._drop_osc()
        if self.osc_dock is not None and not (on and side != "window"):
            self._drop_osc()
        if on and side == "window" and self.osc_window is None:
            self.osc_window = OscWindow(self.root, self.theme, self._osc_closed)
            self.watch_osc(self.osc_window, True)
        elif on and side != "window" and self.osc_dock is None:
            self.osc_dock = OscView(self.docks[side], self.theme)
            for sequence, command in self._panel_keys():
                self.osc_dock.text.bind(sequence, breaking(command))
            self.watch_osc(self.osc_dock, True)
        self._place_docks()

    def _drop_osc(self) -> None:
        """Take the OSC view away (window or docked); `osc_on` stays."""
        window, self.osc_window = self.osc_window, None
        if window is not None:
            self.watch_osc(window, False)
            window.window.destroy()
        view, self.osc_dock = self.osc_dock, None
        if view is not None:
            self.watch_osc(view, False)
            if str(view) in self.docks[self.osc_side].panes():
                self.docks[self.osc_side].forget(view)
            view.destroy()
            self._place_docks()

    def _osc_closed(self) -> None:
        """The OSC window was closed by hand: the stream is off."""
        window, self.osc_window = self.osc_window, None
        self.watch_osc(window, False)
        self.osc_on.set(False)
        self.settings["osc"] = False
        self._save_settings()

    def toggle_console(self) -> None:
        self.show_console.set(not self.show_console.get())
        self._console_toggled()

    def _console_toggled(self) -> None:
        self.settings["console"] = self.show_console.get()
        self._place_docks()
        self._save_settings()

    def _auto_hide_toggled(self, edge: str) -> None:
        """On: the panels at this edge go and come up when the pointer rests
        there; F4 and F6 still show one for good. Off: they are back."""
        hide = self.auto_hide[edge].get()
        if self.console_side == edge:
            self.show_console.set(not hide)
            self.settings["console"] = not hide
        if edge == "bottom":
            # hiding takes it away; back, it is as the user left it
            self.show_controller.set(not hide and bool(self.settings.get("controller", False)))
        self.autohide[edge].reset()
        self._revealed[edge] = False
        self.settings[f"auto_hide_{edge}"] = hide
        self._place_docks()
        self._place_controller()
        self._save_settings()
        self.say(f"{edge} panels hide (the edge shows them)" if hide else f"{edge} panels stay")

    def _hover(self, edge: str) -> bool:
        """The panels of this edge are up for now, because the pointer is there."""
        return self.auto_hide[edge].get() and self._revealed[edge]

    def _set_revealed(self, edge: str, revealed: bool) -> None:
        if revealed == self._revealed[edge]:
            return
        self._revealed[edge] = revealed
        self._place_docks()
        if self._controller_wanted() != self._dock_up:
            self._place_controller()

    def _hover_tick(self) -> None:
        if self._closed:
            return
        try:
            now = time.monotonic()
            for edge in panels.EDGES:
                if self.auto_hide[edge].get():
                    at_edge, over, held = self._pointer(edge)
                    self._set_revealed(edge, self.autohide[edge].update(at_edge, over, now, held))
        except Exception as exc:  # never let the panels stop reacting for good
            if not self._hover_failed:
                self._hover_failed = True
                self.log(f"caw: auto-hide: {exc!r}")
        # without auto-hide only a slow look, to notice when it is switched on
        try:
            on = any(var.get() for var in self.auto_hide.values())
            self.root.after(HOVER_MS if on else HOVER_IDLE_MS, self._hover_tick)
        except tk.TclError:
            return  # the window is gone

    def _mouse_moved(self, event) -> None:
        """Where the pointer is, from Tk's own events: asking the display for
        it (winfo_pointerxy) is not reliable under Wayland."""
        widget = event.widget
        try:
            inside = isinstance(widget, tk.Misc) and widget.winfo_toplevel() is self.root
        except tk.TclError:
            inside = False
        pressed = bool(event.state & 0x100) if isinstance(event.state, int) else False
        self._mouse = (event.x_root, event.y_root, widget, pressed) if inside else None
        self._mouse_events = True

    def _mouse_left(self, event) -> None:
        if event.widget is self.root:  # out of the window, not into one of its parts
            root = self.root
            x, y = event.x_root - root.winfo_rootx(), event.y_root - root.winfo_rooty()
            if not (0 <= x < root.winfo_width() and 0 <= y < root.winfo_height()):
                self._mouse = None

    def _pointer(self, edge: str) -> tuple[bool, bool, bool]:
        """For the bottom or the right edge: (the pointer is at it, it is over a
        panel of that edge that is up for now, such a panel is in use)."""
        root = self.root
        console_here = self.console_side == edge
        held = self._dock_in_use(edge)
        if self._mouse_events:
            if self._mouse is None:
                return False, False, held
            x, y, under, pressed = self._mouse
        else:  # no mouse event yet: ask the display
            x, y = root.winfo_pointerxy()
            under, pressed = None, False
        left, bottom = root.winfo_rootx(), root.winfo_rooty() + root.winfo_height()
        right = left + root.winfo_width()
        if not left <= x < right or y > bottom:
            return False, False, held
        bar_top = bottom - self.bar.winfo_height()
        on_bar = under is not None and str(under).startswith(str(self.bar))
        if edge == "bottom":
            at_edge = y >= bar_top - panels.EDGE or on_bar
        else:  # not on the editor's scrollbar, nor while something is dragged there
            at_edge = (
                x >= right - panels.SIDE_EDGE
                and y < bar_top
                and not on_bar
                and not pressed
                and not _is_scrollbar(under)
            )
        docked = self._docked if self._dock_up else None
        mine = [(docked, self.show_controller.get())] if edge == "bottom" else []
        if console_here:
            mine.append((self.log_frame, self.show_console.get()))
        if self.osc_side == edge:
            mine.append((self.osc_dock, False))
        corners = [
            (widget.winfo_rootx(), widget.winfo_rooty())
            for widget, pinned in mine
            if widget is not None and not pinned and widget.winfo_ismapped()
        ]
        over = any(x >= px - 12 and y >= py - 12 for px, py in corners)
        return at_edge, over, held

    def _dock_in_use(self, edge: str) -> bool:
        """Something in the dock at this edge has the keyboard."""
        try:
            focus = self.root.focus_get()
        except KeyError:  # a menu is open
            return True
        if focus is None:
            return False
        mine = [self.log_frame] if self.console_side == edge else []
        if self.osc_dock is not None and self.osc_side == edge:
            mine.append(self.osc_dock)
        return any(str(focus).startswith(str(widget)) for widget in mine)

    def _place_controller(self) -> None:
        """Every panel where it belongs: a window per device that wants one
        (while the panels are shown, F6), the docked ones together below the
        editor (also while the pointer is at the bottom edge). The docked
        panel is built once (`_docked`) and only taken out while hidden:
        building it takes long enough to be felt with auto-hide. `controller`
        is the panel of the chosen device, or None."""
        wanted = self._controller_wanted()
        windows_wanted = self.show_controller.get()
        docked, windowed = self._places()
        chosen = self._controller_name
        if chosen in docked:
            self._docked_name = chosen
        elif self._docked_name not in docked:
            self._docked_name = docked[-1] if docked else None
        for name in list(self._windows):
            if not windows_wanted or name not in windowed:
                self._windows.pop(name)[0].destroy()
        if windows_wanted:
            for name in windowed:
                if name not in self._windows:
                    self._windows[name] = self._new_window(name)
        dock_wanted = wanted and bool(docked)  # no pad controller: no panel
        if self._dock_up and not dock_wanted:
            self.pane.forget(self._docked)
            self._dock_up = False
            self._docked_shape = None
        if dock_wanted and not self._dock_up:
            if self._docked is None:
                self._docked = self._new_controller(self.pane)
            below = self._dock_shown("bottom")
            self.pane.insert(self.docks["bottom"] if below else "end", self._docked, weight=0)
            self._restore_size("bottom")
            self._dock_up = True
        found = self._windows.get(chosen)
        self._controller_window = found[0] if found else None
        self.controller = found[1] if found else (self._docked if self._dock_up else None)
        if self.detach_controller.get() != (chosen in windowed):
            self.detach_controller.set(chosen in windowed)
        if self._dock_up:
            self._docked.set_tabs(docked, self._docked_name, self.select_controller)
            self._show_on(self._docked, self._docked_name)
            shape = (tuple(docked), self._docked_name)
            if shape != self._docked_shape:  # other tabs or another device: other height
                self._docked_shape = shape
                self.root.after_idle(self._fit_docked)
        for name, (_window, panel) in self._windows.items():
            self._show_on(panel, name)

    def _fit_docked(self) -> None:
        """The docked panel as high as it wants to be: the handle above it moves."""
        if self._dock_up:
            self.fit_in_pane(self._docked)

    def fit_in_pane(self, panel) -> None:
        """A panel under the editor as high as it wants to be."""
        if self._closed or panel is None:
            return
        self.pane.update_idletasks()
        need, have = panel.winfo_reqheight(), panel.winfo_height()
        panes = list(self.pane.panes())
        if have <= 1 or need == have or str(panel) not in panes:
            return
        index = panes.index(str(panel))
        if index > 0:
            sash = self.pane.sashpos(index - 1)
            self.pane.sashpos(index - 1, max(0, sash - (need - have)))

    def _show_on(self, panel, name: str | None) -> None:
        """A panel shows the device's state, if it is not showing it already."""
        state = self._controller_states.get(name) if name is not None else None
        if state is not None and getattr(panel, "shown_state", None) is not state:
            panel.shown_state = state
            panel.show(state)

    def _new_window(self, name: str):
        window = tk.Toplevel(self.root, bg=self.theme["panel"])
        window.title(f"{name or 'Controller'} – JamCoder")
        window.resizable(False, False)
        window.protocol("WM_DELETE_WINDOW", self._controller_closed)
        panel = self._new_controller(window, name)
        panel.pack()
        return window, panel

    def _new_controller(self, parent: tk.Misc, device: str | None = None) -> ControllerPanel:
        """A panel for one device (`device`), or the docked one, which shows
        the device of its tab."""

        def named() -> str | None:
            return (device if device is not None else self._docked_name) or None

        return ControllerPanel(
            parent,
            lambda kind, strip, value: self.backend.controller_control(kind, strip, value, named()),
            lambda button, pressed=True: self.backend.controller_button(button, pressed, named()),
            self.theme,
            docked=parent is self.pane,
        )

    def _controller_closed(self) -> None:
        self.show_controller.set(False)
        self._controller_toggled()


def _is_scrollbar(widget) -> bool:
    """The pointer is on a scrollbar: going there to scroll must not bring
    up the panels of the right edge."""
    try:
        return widget is not None and widget.winfo_class() in ("TScrollbar", "Scrollbar")
    except (tk.TclError, AttributeError):
        return False
