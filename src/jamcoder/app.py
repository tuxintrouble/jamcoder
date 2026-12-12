"""Main window: menu, editor tabs, log panel, status line.

Wired to a Backend through a thread-safe queue; only the GUI thread touches
Tk. What can be decided without Tk lives in modules of its own (blocks,
highlight, documents, panels …); sessions and panel placement are the parts
in app_session and app_panels.
"""

from __future__ import annotations

import datetime
import getpass
import queue
import re
import subprocess
import time
import tkinter as tk
import webbrowser
from collections import deque
from collections.abc import Callable
from pathlib import Path
from tkinter import ttk

from . import (
    blocks,
    bookmarks,
    collab,
    combo_jump,
    dialogs,
    docking,
    documents,
    keys,
    learn,
    library,
    menu_guard,
    numbers,
    panels,
    prompts,
    recording,
    scenes,
    session,
    shared,
    snippets,
    stage,
)
from . import theme as themes
from .about import HOME, AboutDialog
from .app_launcher import LAUNCH_TICK_MS, LauncherPart
from .app_panels import PanelPart
from .app_session import SessionPart
from .backends.base import Backend, ExecResult
from .blocks import Block, find_block, line_at
from .browser import Browser
from .controller_panel import ControllerPanel
from .documents import Document
from .editor import EditorTab
from .keyboard_window import KeyboardWindow
from .keys import breaking
from .language import AUTO_CHARS, PlayerLine
from .monitor import Monitor, monitor_text
from .osc_window import OscView, OscWindow, format_payload
from .popups import Palette
from .projection import Projection
from .recorder import Recorder
from .settings_dialog import LIVE_KEYS, ProjectionDialog, SettingsDialog, complete_after
from .theme import FONT_FAMILY, UI_FONT_SIZE
from .tkindex import at, position

OSC_KEPT = 300  # OSC lines kept for the projection
SIZE = "1200x800"  # of the main window at the start
SAVE_DELAY_MS = 500  # settings are written this long after the last change
SASH = 7  # height of the handle between editor and panels
HOVER_MS = 100  # how often the pointer is looked at for auto-hide
DRAIN_MS = 15
LIVE_PICK_SECONDS = 2.0  # Shift+F9 again within this counts on from our own pick
LOG_MAX_LINES = 5000
FILETYPES = [("Python", "*.py"), ("Text", "*.txt *.md"), ("All files", "*")]


def documents_number(line: str, col: int) -> tuple[int, int]:
    """Span of the number at `col` (the caller knows there is one)."""
    return numbers.number_at(line, col) or (col, col)


def keys_text(state: dict | None) -> str:
    """'keys: pluck · Keystation' while a keyboard plays, else nothing."""
    if not state:
        return ""
    port = str(state.get("port") or "").split(":")[0] if state.get("connected") else ""
    return (f"keys: {state.get('synth') or '?'}" + (f" · {port}" if port else ""))[:40]


STATUS_PADY = (3, 3)  # above and below the two lines of the status bar
MESSAGE_CHARS = (16, 70)  # the status message's width: at least, at most


def message_width(text: str) -> int:
    """Characters for the status message: as many as it has, within MESSAGE_CHARS."""
    low, high = MESSAGE_CHARS
    return max(low, min(len(text) + 1, high))


def two_lines(text: str, marker: str) -> tuple[str, str]:
    """A status text in two lines for the status bar: the second starts at
    `marker` ("120 BPM  bar 3 ●○○○" at "bar ": "120 BPM", "bar 3 ●○○○")."""
    at = text.find(marker)
    if at <= 0:
        return text, ""
    return text[:at].rstrip(), text[at:].strip()


def status_text(payload: dict) -> str:
    """Connection text for the status line, e.g. "renardo: starting"."""
    backend = payload.get("backend")
    if backend == "offline":
        return "offline · no sound"
    state = payload.get("state") or ("connected" if payload.get("connected") else "disconnected")
    return f"{backend}: {state}"


PANIC_KEYS = ("<Control-Shift-period>", "<Control-colon>", "<Control-greater>")


class App(SessionPart, PanelPart, LauncherPart):
    def __init__(
        self,
        root: tk.Tk,
        backend_factory,
        keep_runtime: bool = False,
        autosave_dir: Path | None = None,
        snippet_dir: Path | None = None,
        monitor: bool = True,
        config_dir: Path | None = None,
        theme: str | None = None,
    ) -> None:
        self.root = root
        self.events: queue.Queue = queue.Queue()
        self.backend: Backend = backend_factory(self.post)
        self.autosave_dir = Path(autosave_dir or documents.default_autosave_dir())
        self.instance = documents.Instance(self.autosave_dir)
        self.instance.claim()
        self.config_dir = Path(config_dir or library.config_dir())
        self.snippet_dir = Path(snippet_dir or self.config_dir / "snippets")
        self.settings = library.load_settings(self.config_dir)
        self.theme_name = tk.StringVar(value=theme or self.settings.get("theme") or themes.DEFAULT)
        self._theme_rejected: list[str] = []
        self._save_job: str | None = None
        self.theme = themes.load(self.theme_name.get(), self.theme_dir, self._theme_rejected)
        self.browser: Browser | None = None
        self.projection: Projection | None = None
        self.link: session.Host | session.Client | None = None  # the running session
        self.shared: shared.SharedText | None = None
        self.session_tab: EditorTab | None = None
        self.members: dict[int, str] = {}  # the others: number -> name
        self.cursors: dict[int, int] = {}
        self.selections: dict[int, tuple[int, int]] = {}  # what the others have selected
        self._sent_cursor: int | None = None
        self._update_from = 0
        self.host_players: dict[str, dict] = {}  # as a guest: what plays at the host
        self._conn_good = False
        self._conn_text = ""
        self.font_size = documents.FONT_DEFAULT
        self.keep_runtime = tk.BooleanVar(
            value=keep_runtime or bool(self.settings.get("keep_runtime", False))
        )
        self.tabs: list[EditorTab] = []
        self.recorder = Recorder(self)
        # shown only when the user asks (F6, View menu), never because code made one
        self.show_controller = tk.BooleanVar(value=False)
        self.detach_controller = tk.BooleanVar(value=False)
        self.detach_keyboard = tk.BooleanVar(value=True)  # see _keyboard_docked
        self.controller: ControllerPanel | None = None
        self._controller_window: tk.Toplevel | None = None
        self._docked: ControllerPanel | None = None  # built once, kept while hidden
        self._dock_up = False  # the docked panel is in the window
        self._docked_name: str | None = None  # the device the docked panel shows
        self._windows: dict = {}  # device name -> (Toplevel, ControllerPanel)
        self._docked_shape: tuple | None = None  # its tabs and device, for its height
        self.settings_dialog = self.projection_dialog = self.about_dialog = None
        self.osc_window: OscWindow | None = None
        self.keyboard_window: KeyboardWindow | None = None
        self._clock_state: dict = {}  # the last `clock` event (Renardo's scale)
        self._osc_watchers: set[int] = set()  # what shows the OSC stream now
        self._osc_watched = False
        self._osc_lines: deque[str] = deque(maxlen=OSC_KEPT)  # for the projection
        self.osc_serial = 0  # counts OSC packets, for the projection
        self._keyboard_state: dict | None = None  # the runtime's keyboard, last seen
        self._live_pick: tuple[str, float] = ("", 0.0)  # the synth Shift+F9 chose, and when
        self.log_serial = 0  # counts changes of the log, for the projection
        self._controller_state: dict | None = None  # the device the panel shows
        self._controller_states: dict[str, dict] = {}  # every device, by name
        self._controller_name: str | None = None
        self._players_sent: list[dict] | None = None  # last player list sent to members
        self.show_console = tk.BooleanVar(value=bool(self.settings.get("console", True)))
        self.console_place = tk.StringVar(
            value=panels.console_side(self.settings.get("console_side"))
        )
        self.osc_place = tk.StringVar(value=panels.osc_side(self.settings.get("osc_side")))
        self.osc_on = tk.BooleanVar(value=bool(self.settings.get("osc", False)))
        self.comment_stops = tk.BooleanVar(value=bool(self.settings.get("comment_stops", True)))
        self.osc_dock: OscView | None = None  # the OSC stream, docked
        # the bottom and the right edge hide their panels each on its own
        self.auto_hide = {
            edge: tk.BooleanVar(value=on)
            for edge, on in panels.auto_hide_from(self.settings).items()
        }
        self.autohide = {edge: panels.AutoHide() for edge in panels.EDGES}
        self._revealed = dict.fromkeys(panels.EDGES, False)  # the pointer is at that edge
        self._mouse: tuple | None = None  # (x, y, widget) on screen, from Tk's events
        self._mouse_events = False
        self._hover_failed = False
        self.show_controller.set(
            bool(self.settings.get("controller", False))
            and self.backend.capabilities.controller
            and not self.auto_hide["bottom"].get()
        )
        self._run_id = 0
        self.launcher_tab: EditorTab | None = None  # pinned; None: the current tab
        self._lights_sent: dict = {}  # device name -> the grid it was sent last
        self._info_shown = False
        self.palette: Palette | None = None
        self.player_states: dict[str, dict] = {}
        self.bindings: dict[str, int] = {}
        self._system: dict | None = None
        self._server: dict | None = None
        self._learning: EditorTab | None = None
        self.monitor = Monitor(self.post) if monitor else None
        self._closed = False
        self._load_presets()
        self._build()
        self._place_controller()  # if the user had it open last time
        self._report_theme(self._theme_rejected)
        self._recover_untitled()
        if not self.tabs:
            self.new_file()
        self.root.after(DRAIN_MS, self._drain)
        self.root.after(HOVER_MS, self._hover_tick)
        self.root.after(LAUNCH_TICK_MS, self._launcher_tick)
        self.root.bind_all("<Motion>", self._mouse_moved, add="+")
        self.root.bind("<Leave>", self._mouse_left, add="+")
        self.root.after(documents.AUTOSAVE_SECONDS * 1000, self._autosave)
        self.backend.configure(self.settings.get(self.backend.name) or {})
        self.backend.start()
        if self.monitor is not None:
            self.monitor.start()

    # --- thread-safe hand-off -------------------------------------------------

    def post(self, name: str, payload: dict) -> None:
        self.events.put((name, payload))

    def _drain(self) -> None:
        if self._closed:
            return
        try:
            while True:
                name, payload = self.events.get_nowait()
                try:
                    self._dispatch(name, payload)
                except Exception as exc:  # one bad event must not stop the queue
                    self.log(f"ide: {name}: {exc!r}")
        except queue.Empty:
            pass
        finally:  # whatever happened: the queue must keep moving
            self._again(DRAIN_MS, self._drain)

    def _again(self, ms: int, tick) -> None:
        """Schedule the next round of a timer loop, unless the IDE is closing."""
        if self._closed:
            return
        try:
            self.root.after(ms, tick)
        except tk.TclError:
            pass  # the window is gone

    def _dispatch(self, name: str, payload: dict) -> None:  # noqa: C901
        if name == "call":
            payload["fn"](payload["arg"])
        elif name == "collab":
            if payload["link"] is self.link:  # not a late message of an old session
                self._collab(payload["kind"], payload["payload"])
        elif name == "clock":
            if self.link is not None and self.link.is_host:
                self.link.send({"t": "clock", "clock": payload})
            if not self._guest():  # a guest shows the host's clock
                self.status_clock.set(documents.clock_text(payload))
            self._clock_state = payload
            if self.keyboard_window is not None:
                self.keyboard_window.show_scale(payload)
        elif name == "status":
            self._conn_text = status_text(payload)
            if not self._guest():
                self.status_conn.set(self._conn_text)
            offline = payload.get("backend") == "offline"
            good = bool(payload.get("connected") or offline)
            self._conn_good = good
            if self._guest():
                return  # the host has the sound; the own runtime is not shown
            # green means sound: offline is fine, but silent
            colour = "muted" if offline else ("ok" if good else "warn")
            self.conn_label.configure(fg=self.theme[colour])
            if offline and not self._said_offline:
                self._said_offline = True
                self.log("ide: offline, no sound (start without --offline to play with Renardo)\n")
            if not good:
                self.status_clock.set("")
                self._server = None
                self.player_states = {}
                self._players_changed()
                if self._controller_state is not None:  # its state is from the lost runtime
                    self._controller_states = {
                        name: dict(state, connected=False)
                        for name, state in self._controller_states.items()
                    }
                    self._controller_state = self._controller_states.get(
                        self._controller_name, dict(self._controller_state, connected=False)
                    )
                    self._show_midi()
        elif name == "log":
            self.log(payload.get("text", ""))
        elif name == "stale":  # Renardo runs the agent's code of before a change
            self.say("agent code changed: Engine > Restart", error=True)
        elif name == "synths":
            self._set_synths(payload.get("synths") or [])
        elif name == "controller":
            self._controller_event(payload)
            bindings = dict(payload.get("bindings") or {})
            if bindings != self.bindings:  # most controller events only move a value
                self.bindings = bindings
                self._players_changed()
        elif name == "players":
            self.player_states = {p["name"]: p for p in payload.get("players") or []}
            self._players_changed()
        elif name == "notes":
            delay = int(float(payload.get("latency") or 0) * 1000)
            self.root.after(delay, lambda: self._notes(payload.get("items") or []))
        elif name == "server":
            self._server = payload
            self._show_load()
        elif name == "monitor":
            self._system = payload
            self._show_load()
        elif name == "osc":
            self._osc_lines.extend(format_payload(payload))
            self.osc_serial += 1
            for view in (self.osc_window, self.osc_dock):
                if view is not None:
                    view.add(payload)
        elif name == "recorded":
            self._recorded(payload)
        elif name == "launch":
            self._launch_event(payload)
        elif name == "keyboard":
            self._keyboard_state = payload if payload.get("present") else None
            self.status_keys.set(keys_text(self._keyboard_state))
            if self.keyboard_window is not None and self._keyboard_state is not None:
                self.keyboard_window.show_state(self._keyboard_state)
            self._keyboard_placed()

    # --- UI ---------------------------------------------------------------------

    def _build(self) -> None:
        theme, root = self.theme, self.root
        root.title("JamCoder")
        root.geometry(SIZE)
        root.configure(bg=theme["bg"])
        ui_font = (FONT_FAMILY, UI_FONT_SIZE)

        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(".", background=theme["panel"], foreground=theme["fg"], font=ui_font)
        style.configure("TFrame", background=theme["bg"])
        flat = {
            "bordercolor": theme["panel"],
            "lightcolor": theme["panel"],
            "darkcolor": theme["panel"],
        }
        style.configure("TNotebook", background=theme["panel"], borderwidth=0, **flat)
        style.configure(
            "TNotebook.Tab",
            background=theme["panel"],
            foreground=theme["muted"],
            padding=(12, 4),
            borderwidth=0,
            **flat,
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", theme["bg"])],
            foreground=[("selected", theme["fg"])],
        )
        style.map("TNotebook.Tab", **{k: [("selected", theme["bg"])] for k in flat})
        self._close_button(style)
        style.configure("TPanedwindow", background=theme["panel"])
        style.configure(  # the handle between editor and panels
            "Sash",
            sashthickness=SASH,
            gripcount=6,
            background=theme["panel"],
            bordercolor=theme["panel"],
            lightcolor=theme["gutter"],
            darkcolor=theme["panel"],
        )
        scroll = {
            "background": theme["scroll"],
            "troughcolor": theme["bg"],
            "bordercolor": theme["bg"],
            "lightcolor": theme["scroll"],
            "darkcolor": theme["scroll"],
            "arrowcolor": theme["muted"],
            "gripcount": 0,
            "borderwidth": 0,
        }
        style.configure("Vertical.TScrollbar", **scroll)
        themes.apply_widgets(style, theme, ui_font)
        themes.combobox_colours(root, theme, ui_font)
        style.map("Vertical.TScrollbar", background=[("active", theme["gutter"])])

        self._build_menu()

        self.bar = bar = tk.Frame(root, bg=theme["panel"])
        bar.pack(side=tk.BOTTOM, fill=tk.X)
        self.status_msg = tk.StringVar(value="ready")
        self._said_offline = getattr(self, "_said_offline", False)
        self.status_clock = tk.StringVar(value="")
        self.status_conn = tk.StringVar(value="")
        self.status_session = tk.StringVar(value="")
        # Two lines, grouped. At the right: connection and session above the
        # message, panic, the clock; at the left: the load, MIDI and keyboard.
        # Packed in that order: in a narrow window the last give way first.
        right = tk.Frame(bar, bg=theme["panel"])
        # as far from the edge as the left side; all groups at the top, so their
        # lines are level (the message's Entry is a little higher than a Label)
        right.pack(side=tk.RIGHT, padx=(12, 18), pady=STATUS_PADY, anchor=tk.N)
        top = tk.Frame(right, bg=theme["panel"])
        top.pack(side=tk.TOP, anchor=tk.E)
        session_label = tk.Label(
            top, textvariable=self.status_session, bg=theme["panel"], fg=theme["knob"],
            font=ui_font, padx=0, pady=0, borderwidth=0, highlightthickness=0,
        )  # fmt: skip
        # shown only with a session: empty, it would still push the line aside

        def show_session(*_args) -> None:
            if self.status_session.get():
                session_label.pack(side=tk.RIGHT, padx=(8, 0), before=self.conn_label)
            else:
                session_label.pack_forget()

        self.status_session.trace_add("write", show_session)
        self.conn_label = tk.Label(
            top, textvariable=self.status_conn, bg=theme["panel"], fg=theme["muted"],
            font=ui_font, padx=0, pady=0, borderwidth=0, highlightthickness=0,
        )  # fmt: skip
        self.conn_label.pack(side=tk.RIGHT)
        show_session()
        # an Entry so the text can be copied; as wide as its text, up to a limit
        self.msg_label = tk.Entry(
            right,
            textvariable=self.status_msg,
            state="readonly",
            readonlybackground=theme["panel"],
            fg=theme["muted"],
            selectbackground=theme["select"],
            selectforeground=theme["fg"],
            font=ui_font,
            borderwidth=0,
            highlightthickness=0,
            justify=tk.RIGHT,
            width=message_width(self.status_msg.get()),
        )
        self.msg_label.pack(side=tk.TOP, anchor=tk.E)
        self.status_msg.trace_add(
            "write",
            lambda *a: self.msg_label.configure(width=message_width(self.status_msg.get())),
        )
        self._copy_menu(self.msg_label, self.status_msg.get)
        panic = tk.Label(
            bar,
            text="panic",
            bg=theme["error_bg"],
            fg=theme["error"],
            font=ui_font,
            padx=8,
            cursor="hand2",
        )
        # as high as the bar, apart from the rest: not hit by accident
        panic.pack(side=tk.RIGHT, padx=(14, 6), pady=4, fill=tk.Y)
        panic.bind("<Button-1>", lambda e: self.panic())
        self.panic_button = panic
        self._status_pair(bar, *self._split_var(self.status_clock, "bar "))
        self.status_rec = tk.StringVar(value="")
        # while recording: a stop button at the far left, red like panic; else nothing
        self.rec_button = tk.Label(
            bar, textvariable=self.status_rec, bg=theme["panel"], fg=theme["error"],
            font=(FONT_FAMILY, UI_FONT_SIZE, "bold"), padx=0, cursor="hand2",
        )  # fmt: skip
        self.rec_button.pack(side=tk.LEFT, padx=(6, 0), pady=2)
        self.rec_button.bind("<Button-1>", lambda e: self.recorder.stop())
        self.recorder.show()  # after a theme change: still there if a recording runs
        self.status_load = tk.StringVar(value="")
        self.load_labels = self._status_pair(
            bar, *self._split_var(self.status_load, "sc "), side=tk.LEFT
        )
        self.status_midi = tk.StringVar(value="")
        self.status_keys = tk.StringVar(value=keys_text(self._keyboard_state))
        self.midi_label, keys_label = self._status_pair(
            bar, self.status_midi, self.status_keys, side=tk.LEFT
        )
        self.midi_label.configure(cursor="hand2")
        self.midi_label.bind("<Button-1>", lambda e: self.toggle_controller())
        keys_label.configure(fg=theme["knob"], cursor="hand2")
        keys_label.bind("<Button-1>", lambda e: self.show_keyboard())
        self._show_midi()

        self.pane = pane = ttk.PanedWindow(root, orient=tk.VERTICAL)
        pane.pack(fill=tk.BOTH, expand=True)
        # editor and, if it is docked at the right, the console; below them the panels
        self.split = split = ttk.PanedWindow(pane, orient=tk.HORIZONTAL)
        self.notebook = ttk.Notebook(split)
        self.notebook.bind("<<NotebookTabChanged>>", lambda e: self._tab_changed())
        self.notebook.bind("<ButtonPress-1>", self._tab_pressed)
        self.notebook.bind("<ButtonPress-2>", lambda e: self._tab_pressed(e, anywhere=True))
        split.add(self.notebook, weight=1)
        pane.add(split, weight=1)
        # the docks: at the right their panels are stacked, at the bottom side by side
        self.docks = {
            "right": ttk.PanedWindow(split, orient=tk.VERTICAL),
            "bottom": ttk.PanedWindow(pane, orient=tk.HORIZONTAL),
        }
        self.osc_dock = None
        self._build_console()
        self._place_osc()
        for paned in (pane, split, *self.docks.values()):
            paned.bind("<ButtonRelease-1>", lambda e: self._remember_size(), add=True)
        for sequence, command in self._panel_keys():
            root.bind(sequence, breaking(command))

    def _build_console(self) -> None:
        """The log, as a child of the pane it is docked in (right or bottom)."""
        theme = self.theme
        self.log_frame = log_frame = ttk.Frame(self._console_pane())
        bar = ttk.Frame(log_frame, style="Panel.TFrame", padding=(8, 4))  # says what this is
        bar.pack(side=tk.TOP, fill=tk.X)
        ttk.Label(bar, text="console", style="Muted.TLabel").pack(side=tk.LEFT)
        ttk.Button(bar, text="clear", style="Small.TButton", command=self.clear_log).pack(
            side=tk.RIGHT
        )
        self.logbox = tk.Text(
            log_frame,
            height=8,
            width=20,
            bg=theme["panel"],
            fg=theme["muted"],
            font=(FONT_FAMILY, UI_FONT_SIZE),
            borderwidth=0,
            highlightthickness=0,
            padx=8,
            pady=4,
            wrap="word",
            state="disabled",
        )
        self.logbox.configure(
            selectbackground=theme["select"],
            selectforeground=theme["fg"],
            inactiveselectbackground=theme["select"],
        )
        # read-only, but it takes the focus so that Ctrl+C and Ctrl+A work
        self.logbox.bind("<Button-1>", lambda e: self.logbox.focus_set(), add=True)
        self.logbox.bind("<Control-a>", breaking(self._select_log))
        for sequence, command in self._panel_keys():
            self.logbox.bind(sequence, breaking(command))
        self._copy_menu(self.logbox, lambda: self.logbox.get("1.0", "end-1c"))
        log_scroll = ttk.Scrollbar(log_frame, orient=tk.VERTICAL, command=self.logbox.yview)
        self.logbox.configure(yscrollcommand=log_scroll.set)
        log_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.logbox.pack(fill=tk.BOTH, expand=True)

    def _close_button(self, style: ttk.Style) -> None:
        """An x on every tab: a small image as an extra element of the tab."""
        if not hasattr(self, "_close_images"):
            self._close_images = [tk.PhotoImage(master=self.root, width=15, height=9) for _ in "ab"]
        for image, colour in zip(
            self._close_images, (self.theme["gutter"], self.theme["error"]), strict=True
        ):
            image.blank()
            for i in range(1, 8):  # two diagonals, 2 px wide, right of a small gap
                for x in (6 + i, 6 + 8 - i):
                    image.put(colour, to=(x, i, x + 2, i + 1))
        try:
            style.element_create(
                "Tab.close", "image", self._close_images[0], ("active", self._close_images[1])
            )
        except tk.TclError:
            pass  # exists already: the window is being rebuilt for another theme
        if not hasattr(self, "_plain_tab"):  # the tab as it comes, for other notebooks
            self._plain_tab = style.layout("TNotebook.Tab")
        style.layout("Plain.TNotebook.Tab", self._plain_tab)
        style.layout(
            "TNotebook.Tab",
            [
                (
                    "Notebook.tab",
                    {
                        "sticky": "nswe",
                        "children": [
                            (
                                "Notebook.padding",
                                {
                                    "side": "top",
                                    "sticky": "nswe",
                                    "children": [
                                        ("Notebook.label", {"side": "left", "sticky": ""}),
                                        ("Tab.close", {"side": "left", "sticky": ""}),
                                    ],
                                },
                            )
                        ],
                    },
                )
            ],
        )

    def _tab_pressed(self, event, anywhere: bool = False) -> str | None:
        """A click on a tab's x (or a middle click on the tab) closes it."""
        try:
            index = self.notebook.index(f"@{event.x},{event.y}")
        except tk.TclError:
            return None
        if anywhere or "close" in str(self.notebook.identify(event.x, event.y)):
            self.close_tab(self.tabs[index])
            return "break"
        return None

    def show_recording(self, text: str) -> None:
        """The stop button: `text` while recording, gone (empty) after."""
        self.status_rec.set(text)
        theme = self.theme
        self.rec_button.configure(
            bg=theme["error_bg"] if text else theme["panel"], padx=8 if text else 0
        )

    def _status_pair(
        self, bar: tk.Frame, top: tk.StringVar, bottom: tk.StringVar, side: str = tk.RIGHT
    ) -> tuple[tk.Label, tk.Label]:
        """Two status texts one above the other, at one side of the bar."""
        group = tk.Frame(bar, bg=self.theme["panel"])
        group.pack(side=side, padx=12, pady=STATUS_PADY, anchor=tk.N)
        labels = []
        for var in (top, bottom):
            label = tk.Label(
                group,
                textvariable=var,
                bg=self.theme["panel"],
                fg=self.theme["muted"],
                font=(FONT_FAMILY, UI_FONT_SIZE),
                anchor=tk.W,
                padx=0,
                pady=0,
                borderwidth=0,
                highlightthickness=0,
            )
            label.pack(side=tk.TOP, fill=tk.X)
            labels.append(label)
        return labels[0], labels[1]

    def _split_var(self, var: tk.StringVar, marker: str) -> tuple[tk.StringVar, tk.StringVar]:
        """Two variables that show `var` in two lines (see two_lines)."""
        top, bottom = tk.StringVar(), tk.StringVar()

        def follow(*_args) -> None:
            first, second = two_lines(var.get(), marker)
            top.set(first)
            bottom.set(second)

        var.trace_add("write", follow)
        follow()
        return top, bottom

    def _commands(self) -> list[tuple[str, list[tuple]]]:
        """Menus as (label, accelerator text, key sequences, command); None = separator."""
        caps = self.backend.capabilities
        run = [
            ("Run block", "Ctrl+Enter", ["<Control-Return>"], lambda: self.run(find_block)),
            ("Run line", "Alt+Enter", ["<Alt-Return>"], lambda: self.run(line_at)),
        ]
        if caps.quantized_execute:
            run.append(
                (
                    "Run block at next bar",
                    "Ctrl+Alt+Enter",
                    ["<Control-Alt-Return>"],
                    lambda: self.run(find_block, quantize="bar"),
                )
            )
        if caps.players:
            run += [
                None,
                ("Mute player", "Ctrl+M", ["<Control-m>"], lambda: self.player_key("M")),
                ("Solo player", "Ctrl+Shift+M", ["<Control-M>"], lambda: self.player_key("solo")),
                ("Stop / start player", "F8", ["<F8>"], lambda: self.player_key("S")),
                (
                    "Stop / start player at bar",
                    "Shift+F8",
                    ["<Shift-F8>"],
                    lambda: self.player_key("R"),
                ),
            ]
        run += [
            None,
            ("Stop all", "Ctrl+.", ["<Control-period>"], self.stop_all),
            # Shift turns the period into ':' (German layout) or '>' (US)
            ("Panic", "Ctrl+Shift+.", [*PANIC_KEYS], self.panic),
        ]
        return [
            (
                "File",
                [
                    ("New", "Ctrl+N", ["<Control-n>"], self.new_file),
                    ("New text file", "Ctrl+Shift+N", ["<Control-N>"], self.new_text_file),
                    ("Open…", "Ctrl+O", ["<Control-o>"], self.open_dialog),
                    ("Save", "Ctrl+S", ["<Control-s>"], self.save),
                    ("Save as…", "Ctrl+Shift+S", ["<Control-S>"], self.save_as),
                    ("Restore autosave", "", [], self.restore_autosave),
                    None,
                    ("Save scene", "Ctrl+Alt+S", ["<Control-Alt-s>"], self.save_scene),
                    ("Scenes…", "", [], self.scene_palette),
                    None,
                    ("Record sound", "F12", ["<F12>"], self.recorder.toggle_sound),
                    ("Record video", "Shift+F12", ["<Shift-F12>"], self.recorder.toggle_video),
                    None,
                    ("Close tab", "Ctrl+W", ["<Control-w>"], self.close_tab),
                    ("Quit", "Ctrl+Q", ["<Control-q>"], self.close),
                ],
            ),
            (
                "Edit",
                [
                    ("Undo", "Ctrl+Z", ["<Control-z>"], lambda: self._text_event("<<Undo>>")),
                    (
                        "Redo",
                        "Ctrl+Shift+Z",
                        ["<Control-Z>", "<Control-y>"],
                        lambda: self._text_event("<<Redo>>"),
                    ),
                    None,
                    ("Cut", "Ctrl+X", [], lambda: self._text_event("<<Cut>>")),
                    ("Copy", "Ctrl+C", [], lambda: self._text_event("<<Copy>>")),
                    ("Paste", "Ctrl+V", [], lambda: self._text_event("<<Paste>>")),
                    ("Select all", "Ctrl+A", ["<Control-a>"], self.select_all),
                    None,
                    (
                        "Find",
                        [
                            ("Find…", "Ctrl+F", ["<Control-f>"], lambda: self._find(False)),
                            ("Replace…", "Ctrl+H", ["<Control-h>"], lambda: self._find(True)),
                            ("Find next", "Ctrl+G", ["<Control-g>"], lambda: self._find_next(1)),
                            (
                                "Find previous",
                                "Ctrl+Shift+G",
                                ["<Control-G>"],
                                lambda: self._find_next(-1),
                            ),
                            None,
                            ("Go to line…", "Alt+G", ["<Alt-g>"], self.goto_line),
                        ],
                    ),
                    None,
                    ("Indent", "Ctrl+I", ["<Control-i>"], lambda: self._shift(False)),
                    ("Unindent", "Ctrl+Shift+I", ["<Control-I>"], lambda: self._shift(True)),
                    (
                        "Comment lines in / out",
                        "Ctrl+/",
                        ["<Control-slash>", "<Control-numbersign>"],
                        self.comment_line,
                    ),
                    ("Duplicate block", "Ctrl+D", ["<Control-d>"], self.duplicate_block),
                    ("Next block", "Ctrl+Down", ["<Control-Down>"], lambda: self.goto_block(1)),
                    ("Previous block", "Ctrl+Up", ["<Control-Up>"], lambda: self.goto_block(-1)),
                    None,
                    (
                        "Bookmarks",
                        [
                            ("Toggle bookmark", "Ctrl+B", ["<Control-b>"], self.toggle_bookmark),
                            ("Next bookmark", "F7", ["<F7>"], lambda: self.goto_bookmark(1)),
                            (
                                "Previous bookmark",
                                "Shift+F7",
                                ["<Shift-F7>"],
                                lambda: self.goto_bookmark(-1),
                            ),
                            ("Bookmarks…", "", [], self.bookmark_palette),
                            ("Clear bookmarks", "", [], self.clear_bookmarks),
                        ],
                    ),
                ],
            ),
            (
                "Code",
                [
                    ("Complete", "Ctrl+Space", ["<Control-space>"], self.complete),
                    ("Inspect pattern", "Alt+I", ["<Alt-i>"], self.inspect),
                    None,
                    (
                        "Snippets",
                        [
                            ("Insert snippet…", "Ctrl+K", ["<Control-k>"], self.snippet_palette),
                            ("New snippet…", "", [], self.new_snippet),
                            ("Edit snippet…", "", [], self.edit_snippet),
                        ],
                    ),
                    ("Insert banner…", "", [], self.insert_banner),
                    None,
                    ("Number up", "Alt+Up", [], lambda: self._step(1)),
                    ("Number down", "Alt+Down", [], lambda: self._step(-1)),
                    ("Value slider", "Ctrl+E", ["<Control-e>"], self.value_slider),
                    ("MIDI learn", "Ctrl+L", ["<Control-l>"], self.midi_learn),
                    None,
                    (
                        "Older version of block",
                        "Alt+PgUp",
                        ["<Alt-Prior>"],
                        lambda: self.block_version(-1),
                    ),
                    (
                        "Newer version of block",
                        "Alt+PgDn",
                        ["<Alt-Next>"],
                        lambda: self.block_version(1),
                    ),
                ],
            ),
            ("Run", run),
            (
                "View",
                [
                    (
                        "Larger font",
                        "Ctrl++",
                        ["<Control-plus>", "<Control-equal>", "<Control-KP_Add>"],
                        lambda: self.set_font_size(self.font_size + 1),
                    ),
                    (
                        "Smaller font",
                        "Ctrl+-",
                        ["<Control-minus>", "<Control-KP_Subtract>"],
                        lambda: self.set_font_size(self.font_size - 1),
                    ),
                    (
                        "Reset font",
                        "Ctrl+0",
                        ["<Control-Key-0>"],
                        lambda: self.set_font_size(documents.FONT_DEFAULT),
                    ),
                    None,
                    (
                        "Next tab",
                        "Ctrl+Tab",
                        ["<Control-Tab>", "<Control-Next>"],
                        lambda: self.cycle_tab(1),
                    ),
                    (
                        "Previous tab",
                        "Ctrl+Shift+Tab",
                        ["<Control-Shift-Tab>", *self._iso_left_tab(), "<Control-Prior>"],
                        lambda: self.cycle_tab(-1),
                    ),
                ],
            ),
            (
                "Tools",
                [
                    ("Commands…", "Ctrl+P", ["<Control-p>"], self.command_palette),
                    None,
                    ("Browser", "F2", ["<F2>"], self.show_browser),
                    ("Sample browser", "", [], lambda: self.show_browser("Samples")),
                    ("Synth browser", "", [], lambda: self.show_browser("Synths")),
                    ("Effect browser", "", [], lambda: self.show_browser("Effects")),
                    ("Scale browser", "", [], lambda: self.show_browser("Scales")),
                    None,
                    ("Keyboard", "F9", ["<F9>"], self.toggle_keyboard),
                    (
                        "Next live synth",
                        "Shift+F9",
                        ["<Shift-F9>"],
                        lambda: self.step_live_synth(1),
                    ),
                    (
                        "Previous live synth",
                        "Ctrl+Shift+F9",
                        ["<Control-Shift-F9>"],
                        lambda: self.step_live_synth(-1),
                    ),
                    None,
                    ("Projection", "F5", ["<F5>"], self.toggle_projection),
                    (
                        "Projection fullscreen",
                        "Shift+F5",
                        ["<Shift-F5>"],
                        self.projection_fullscreen,
                    ),
                ],
            ),
            (
                "Settings",
                [
                    ("Settings…", "Ctrl+,", ["<Control-comma>"], self.show_settings),
                    ("Projection settings…", "", [], self.projection_settings),
                ],
            ),
            (
                "Help",
                [
                    ("Help for word", "F1", ["<F1>"], self.show_help),
                    ("Keys…", "", [], self.key_palette),
                    None,
                    ("Tutorials…", "", [], lambda: self.lesson_palette("tutorials")),
                    ("Examples…", "", [], lambda: self.lesson_palette("examples")),
                    ("Cheat sheet", "", [], lambda: self.open_lesson(learn.CHEATSHEET)),
                    None,
                    ("JamCoder on GitHub", "", [], self.open_home),
                    ("About JamCoder", "", [], self.show_about),
                ],
            ),
        ]

    def _build_menu(self) -> None:
        theme = self.theme
        colors = {
            "bg": theme["panel"],
            "fg": theme["fg"],
            "activebackground": theme["select"],
            "activeforeground": theme["fg"],
            "borderwidth": 0,
            "font": (FONT_FAMILY, UI_FONT_SIZE),
        }
        menubar = tk.Menu(self.root, **colors)
        self._bindings: list[tuple[str, object]] = []
        menus: dict[str, tk.Menu] = {}

        def fill(menu: tk.Menu, items: list) -> None:
            for item in items:
                if item is None:
                    menu.add_separator()
                elif len(item) == 2:  # (label, items): a submenu
                    sub = tk.Menu(menu, tearoff=False, **colors)
                    fill(sub, item[1])
                    menu.add_cascade(label=item[0], menu=sub)
                else:
                    label, accelerator, sequences, command = item
                    menu.add_command(label=label, accelerator=accelerator, command=command)
                    self._bindings += [(sequence, command) for sequence in sequences]

        for title, items in self._commands():
            menu = tk.Menu(menubar, tearoff=False, **colors)
            fill(menu, items)
            if title != "Help":  # that one comes last, after the menus built below
                menubar.add_cascade(label=title, menu=menu)
            menus[title] = menu
        recent = tk.Menu(menus["File"], tearoff=False, **colors)
        recent.configure(postcommand=lambda: self._fill_recent(recent))
        menus["File"].insert_cascade(2, label="Open recent", menu=recent)
        view = menus["View"]
        check = {"selectcolor": theme["fg"]}
        view.add_separator()
        shows = [
            ("Console", "F4", self.show_console, self._console_toggled),
            ("OSC stream", "Shift+F4", self.osc_on, self._osc_toggled),
        ]
        if self.backend.capabilities.controller:
            shows.append(("Controller", "F6", self.show_controller, self._controller_toggled))
        for label, accelerator, variable, command in shows:
            view.add_checkbutton(
                label=label, accelerator=accelerator, variable=variable, command=command, **check
            )
        arrange = tk.Menu(view, tearoff=False, **colors)
        places = [
            ("Console", self.console_place, panels.SIDES, self.set_console_side),
            ("OSC stream", self.osc_place, panels.OSC_SIDES, self.set_osc_side),
        ]
        for n, (name, variable, sides, setter) in enumerate(places):
            if n:
                arrange.add_separator()
            for side in sides:
                arrange.add_radiobutton(
                    label=f"{name} {'in a window' if side == 'window' else f'at the {side}'}",
                    variable=variable,
                    value=side,
                    command=lambda setter=setter, side=side: setter(side),
                    **check,
                )
        if self.backend.capabilities.controller:
            arrange.add_separator()
            arrange.add_checkbutton(
                label="Controller in a window",
                variable=self.detach_controller,
                command=self._detach_toggled,
                **check,
            )
        if self.backend.capabilities.keyboard:
            arrange.add_checkbutton(
                label="Keyboard in a window",
                variable=self.detach_keyboard,
                command=self._keyboard_detach_toggled,
                **check,
            )
        arrange.add_separator()
        for edge in ("right", "bottom"):
            arrange.add_checkbutton(
                label=f"Auto-hide at the {edge}",
                variable=self.auto_hide[edge],
                command=lambda edge=edge: self._auto_hide_toggled(edge),
                **check,
            )
        view.add_cascade(label="Arrange", menu=arrange)
        view.add_command(label="Clear log", command=self.clear_log)
        self._bindings += self._panel_keys()
        runtime = tk.Menu(menubar, tearoff=False, **colors)
        runtime.add_checkbutton(
            label="Keep running on quit",
            variable=self.keep_runtime,
            selectcolor=theme["fg"],
            command=self._keep_runtime_toggled,
        )
        runtime.add_command(label="Restart", command=self.restart_engine)  # stops the music
        menubar.add_cascade(label="Engine", menu=runtime)  # its state is in the status line
        together = tk.Menu(menubar, tearoff=False, **colors)
        together.add_command(label="Host session", command=self.host_dialog)
        together.add_command(label="Join session…", command=self.join_dialog)
        together.add_command(label="Leave session", command=self.leave_session)
        menubar.add_cascade(label="Session", menu=together)
        menubar.add_cascade(label="Help", menu=menus["Help"])
        self._underline(menubar)  # Alt+letter opens a menu, a letter picks an entry
        self.root.configure(menu=menubar)
        menu_guard.install(self.root)  # Wayland: a menu left open over another program

    @classmethod
    def _underline(cls, menu: tk.Menu) -> None:
        """Every entry gets its letter, in submenus too."""
        last = menu.index("end")
        entries = range(0 if last is None else last + 1)
        labels = [
            None if menu.type(i) in ("separator", "tearoff") else menu.entrycget(i, "label")
            for i in entries
        ]
        for i, index in zip(entries, keys.underlines(labels), strict=True):
            if index >= 0:
                menu.entryconfigure(i, underline=index)
            if menu.type(i) == "cascade":
                cls._underline(menu.nametowidget(menu.entrycget(i, "menu")))

    def _bind_keys(self, widget: tk.Misc) -> None:
        """Bind shortcuts on the Text itself, so they beat its default bindings."""
        for sequence, command in self._bindings:
            widget.bind(sequence, breaking(command))

    # --- log and status ---------------------------------------------------------

    def _select_log(self) -> None:
        self.logbox.tag_add("sel", "1.0", "end-1c")

    def _copy_menu(self, widget: tk.Misc, everything) -> None:
        """Right click: copy the selection or all of the widget's text."""
        theme = self.theme
        menu = tk.Menu(
            widget,
            tearoff=False,
            bg=theme["panel"],
            fg=theme["fg"],
            activebackground=theme["select"],
            activeforeground=theme["fg"],
            font=(FONT_FAMILY, UI_FONT_SIZE),
        )
        menu.add_command(label="Copy", command=lambda: widget.event_generate("<<Copy>>"))
        menu.add_command(label="Copy all", command=lambda: self.copy(everything()))
        widget.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))

    def copy(self, text: str) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(text)

    def log_text(self) -> str:
        """All of the log (the projection shows its end)."""
        return self.logbox.get("1.0", "end-1c")

    def log(self, text: str) -> None:
        self.log_serial += 1
        box = self.logbox
        at_end = box.yview()[1] >= 0.999
        box.configure(state="normal")
        box.insert("end", text.rstrip("\n") + "\n")
        excess = int(box.index("end-1c").split(".")[0]) - LOG_MAX_LINES
        if excess > 0:
            box.delete("1.0", f"{excess + 1}.0")
        if at_end:
            box.see("end")
        box.configure(state="disabled")

    def clear_log(self) -> None:
        self.log_serial += 1
        self.logbox.configure(state="normal")
        self.logbox.delete("1.0", "end")
        self.logbox.configure(state="disabled")

    def say(self, text: str, error: bool = False) -> None:
        self._info_shown = False
        self.status_msg.set(text)
        self.msg_label.configure(fg=self.theme["error"] if error else self.theme["muted"])

    def _failed(self, what: str, exc: OSError) -> None:
        """Status line after a file operation went wrong, e.g. "cannot save: …"."""
        self.say(f"{what}: {exc.strerror or exc}", error=True)

    def _panel_keys(self) -> list[tuple[str, Callable]]:
        """F4, Shift+F4 and F6 work everywhere: window, editor and log."""
        return [
            ("<F4>", self.toggle_console),
            ("<Shift-F4>", self.toggle_osc),
            ("<F6>", self.toggle_controller),
        ] + [
            (f"<Control-Key-{n}>", lambda n=n: self.select_tab(n)) for n in range(1, 10)
        ] + [
            (f"<Alt-Key-{n % 10}>", lambda n=n: self.launch(n)) for n in range(1, 11)
        ]  # fmt: skip

    def _iso_left_tab(self) -> list[str]:
        """Shift+Tab is a key of its own on X11 (and XWayland)."""
        return (
            ["<Control-ISO_Left_Tab>"]
            if self.root.tk.call("tk", "windowingsystem") == "x11"
            else []
        )

    def _untitled(self) -> Document:
        used = [t.document.number for t in self.tabs if t.document.path is None]
        return Document(number=documents.next_untitled(used))

    # --- tabs and files ----------------------------------------------------------

    @property
    def tab(self) -> EditorTab | None:
        try:
            return self.tabs[self.notebook.index("current")]
        except (tk.TclError, IndexError):
            return None

    def _complete_after(self) -> int:
        return complete_after(self.settings.get("complete_after", AUTO_CHARS))

    def _add_tab(self, document: Document, text: str = "", dirty: bool = False) -> EditorTab:
        tab = EditorTab(
            self.notebook,
            document,
            self.font_size,
            self._tab_edited,
            self.theme,
            self.backend.language,
            self._tab_info,
            self,
        )
        tab.auto_complete = self._complete_after()
        tab.history = scenes.History()
        tab.set_players(self._states(tab), self.bindings)
        tab.highlighter.set_synths(s["name"] for s in self.backend.synths())
        path = document.path
        if path is not None and path.parent == self.snippet_dir.resolve():
            tab.linting = False  # ${1:…} is not Python: no warnings (also after a theme change)
        tab.set_text(text, dirty=dirty)
        self._bind_keys(tab.text)
        self.tabs.append(tab)
        self.notebook.add(tab, text=document.title)
        self.notebook.select(tab)
        tab.text.focus_set()
        return tab

    def _tab_edited(self, tab: EditorTab) -> None:
        self.notebook.tab(tab, text=tab.document.title)

    def _tab_info(self, tab: EditorTab, text: str, warn: bool) -> None:
        """Hint or warning for the cursor position; never hides a fresh message."""
        if tab is not self.tab:
            return
        if text:
            self.status_msg.set(text)
            self.msg_label.configure(fg=self.theme["warn" if warn else "muted"])
            self._info_shown = True
        elif self._info_shown:
            self.status_msg.set("")
            self._info_shown = False

    def _tab_changed(self) -> None:
        tab = self.tab
        if tab is not None:
            self.root.title(f"{tab.document.name} – JamCoder")
            tab.text.focus_set()

    def select_tab(self, number: int) -> None:
        """Ctrl+1 … Ctrl+9: that tab (1-based); 9 is the last, as in browsers."""
        if self.tabs:
            self.notebook.select(
                len(self.tabs) - 1 if number == 9 else min(number, len(self.tabs)) - 1
            )

    def cycle_tab(self, step: int) -> None:
        if self.tabs:
            current = self.notebook.index("current")
            self.notebook.select((current + step) % len(self.tabs))

    def new_text_file(self) -> EditorTab:
        """A new tab of plain text: messages for a projection panel, notes."""
        document = self._untitled()
        document.text = True
        return self._add_tab(document, "")

    def new_file(self) -> EditorTab:
        """A new tab, starting with the header from the settings."""
        document = self._untitled()
        header = documents.header_text(
            str(self.settings.get("new_file_header") or ""),
            datetime.datetime.now(),
            str(self.settings.get("name") or ""),
            document.name,
        )
        tab = self._add_tab(document, header)
        if header:
            tab.text.mark_set("insert", "end-1c")
            tab.text.edit_reset()  # the header is not an edit to undo
        return tab

    def open_dialog(self) -> None:
        tab = self.tab
        start = tab.document.path.parent if tab and tab.document.path else Path.cwd()
        for name in dialogs.open_files(self.root, start, FILETYPES):
            self.open_file(Path(name))

    def open_file(self, path: Path) -> EditorTab | None:
        path = Path(path).resolve()
        for tab in self.tabs:
            if tab.document.path == path:
                self.notebook.select(tab)
                return tab
        try:
            document, text = documents.read_document(path)
        except OSError as exc:
            self._failed("cannot open", exc)
            return None
        current = self.tab
        if current is not None and len(self.tabs) == 1 and self._is_blank(current):
            self._forget(current)  # replace the empty start tab
        tab = self._add_tab(document, text)
        self._note_recent(path)
        tab.set_bookmarks(bookmarks.stored(self.settings, str(path)))
        if documents.load_backup(tab.document, text, self._backup_dir(tab.document)) is not None:
            self.say("autosave found: File > Restore autosave")
            self.log(f"ide: unsaved changes found for {path.name} (File > Restore autosave)")
        return tab

    def _note_recent(self, path: Path) -> None:
        recent = documents.recent_files(self.settings.get("recent_files"), str(path))
        if recent != self.settings.get("recent_files"):
            self.settings["recent_files"] = recent
            self._save_settings_soon()

    def _fill_recent(self, menu: tk.Menu) -> None:
        """File > Open recent, filled when it opens: what is there right now."""
        menu.delete(0, "end")
        paths = documents.recent_files(self.settings.get("recent_files"))
        for path in paths:
            menu.add_command(label=path, command=lambda path=path: self.open_file(Path(path)))
        if not paths:
            menu.add_command(label="nothing yet", state="disabled")

    def goto_block(self, direction: int) -> None:
        tab = self.tab
        if tab is None:
            return
        line = int(tab.text.index("insert").split(".")[0])
        target = blocks.neighbour_block(tab.get_text(), line, direction)
        if target is None:
            self.say("no block further down" if direction > 0 else "no block further up")
            return
        tab.text.tag_remove("sel", "1.0", "end")
        tab.text.mark_set("insert", f"{target}.0")
        tab.text.see("insert")

    def goto_line(self) -> None:
        tab = self.tab
        if tab is None:
            return
        last = int(tab.text.index("end-1c").split(".")[0])
        answer = prompts.ask_text(self.root, "Go to line", f"line (1–{last})", self.theme, ok="go")
        line = documents.line_number(answer, last) if answer is not None else None
        if line is not None:
            tab.text.mark_set("insert", f"{line}.0")
            tab.text.see("insert")
            tab.text.focus_set()

    def _is_blank(self, tab: EditorTab) -> bool:
        return tab.document.path is None and not tab.document.dirty and not tab.get_text()

    def restore_autosave(self) -> None:
        tab = self.tab
        if tab is None:
            return
        backup = documents.load_backup(tab.document, tab.get_text(), self._backup_dir(tab.document))
        if backup is None:
            self.say("no autosave")
            return
        tab.set_text(backup, dirty=True)
        self._tab_edited(tab)
        self.say("autosave restored")

    def save(self, tab: EditorTab | None = None) -> bool:
        tab = tab or self.tab
        if tab is None:
            return False
        if tab.document.path is None:
            return self.save_as(tab)
        return self._write(tab, tab.document.path)

    def save_as(self, tab: EditorTab | None = None) -> bool:
        tab = tab or self.tab
        if tab is None:
            return False
        doc = tab.document
        name = dialogs.save_file(
            self.root,
            doc.path.parent if doc.path else Path.cwd(),
            doc.path.name if doc.path else "",
            FILETYPES if not tab.plain else [FILETYPES[1], FILETYPES[0], FILETYPES[2]],
            ".txt" if tab.plain else ".py",
            confirm=self._confirm_overwrite,
        )
        return bool(name) and self._write(tab, Path(name).resolve())

    def _confirm_overwrite(self, path: str) -> bool:
        answer = prompts.choose(
            self.root, "Save as", f"{Path(path).name} exists.", ["overwrite", "cancel"], self.theme
        )
        return answer == "overwrite"

    def _write(self, tab: EditorTab, path: Path) -> bool:
        try:
            document = tab.document
            documents.write_file(path, tab.get_text(), document.encoding, document.newline)
        except OSError as exc:
            self._failed("cannot save", exc)
            return False
        documents.remove_backup(document, self._backup_dir(document))  # old name's backup
        tab.document.path = path
        tab.mark_saved()
        tab.kind_changed()  # saved as .txt: plain text from now on
        self._tab_edited(tab)
        self._tab_changed()
        self._keep_bookmarks(tab)
        self._note_recent(path)
        self.say(f"saved {path.name}")
        return True

    def _confirm_discard(self, tabs: list[EditorTab]) -> bool:
        """Ask about unsaved tabs. True = go on (saved or discarded)."""
        for tab in tabs:
            if not tab.document.dirty:
                continue
            self.notebook.select(tab)
            answer = prompts.choose(
                self.root,
                "JamCoder",
                f"Save {tab.document.name}?",
                ["save", "discard", "cancel"],
                self.theme,
            )
            if answer in (None, "cancel") or (answer == "save" and not self.save(tab)):
                return False
        return True

    def _forget(self, tab: EditorTab) -> None:
        if tab is self.session_tab:
            self.leave_session()  # the shared text goes with its tab
        documents.remove_backup(tab.document, self._backup_dir(tab.document))
        self.tabs.remove(tab)
        self.notebook.forget(tab)
        tab.destroy()

    def close_tab(self, tab: EditorTab | None = None) -> None:
        tab = tab or self.tab
        if tab is None or not self._confirm_discard([tab]):
            return
        self._forget(tab)
        if not self.tabs:
            self.new_file()

    def _backup_dir(self, document: Document) -> Path:
        """Untitled documents are backed up in this IDE's own folder."""
        return self.instance.dir if document.path is None else self.autosave_dir

    def _recover_untitled(self) -> None:
        for path in self.instance.orphans():
            try:
                text = documents.read_file(path)
            except OSError:
                continue
            document = self._untitled()
            self._add_tab(document, text, dirty=True)
            document.backed_up = False
            try:  # ours now: first into our folder, then the old one goes
                documents.write_backup(document, text, self._backup_dir(document))
                self.instance.discard(path)
            except OSError:
                pass
            self.log(f"ide: recovered {document.name}\n")

    def _autosave(self) -> None:
        if self._closed:
            return
        try:
            for tab in self.tabs:
                if not tab.document.dirty or tab.document.backed_up:
                    continue  # nothing new: do not even fetch the text
                try:
                    documents.write_backup(
                        tab.document, tab.get_text(), self._backup_dir(tab.document)
                    )
                except OSError as exc:
                    self._failed("autosave failed", exc)
        except Exception as exc:  # backups must go on after any surprise
            self.log(f"ide: autosave: {exc!r}\n")
        finally:
            self._again(documents.AUTOSAVE_SECONDS * 1000, self._autosave)

    def set_font_size(self, size: int) -> None:
        self.font_size = documents.clamp_font(size)
        for tab in self.tabs:
            tab.set_font_size(self.font_size)
        self.say(f"font {self.font_size}")

    def _set_synths(self, synths: list[dict]) -> None:
        names = [s["name"] for s in synths]
        for tab in self.tabs:
            tab.set_synths(names)
        if self.browser is not None:  # opened before the runtime was there
            self.browser.refresh()
        if self.keyboard_window is not None:
            self.keyboard_window.synth_box.configure(values=self.backend.live_synths())

    # --- players, notes, live values (called by the tabs) ---------------------------

    def _players_changed(self) -> None:
        for tab in self.tabs:
            tab.set_players(self._states(tab), self.bindings)
        if self.link is not None and self.link.is_host:  # members show the host's players
            players = list(self.player_states.values())
            if players != self._players_sent:
                self._players_sent = players
                self.link.send({"t": "players", "players": players})

    def _notes(self, items: list[dict]) -> None:
        tab = self.tab
        if self._closed:
            return
        if tab is not None:
            tab.show_notes(items)

    def _show_load(self) -> None:
        text, overload = monitor_text(self._system, self._server)
        self.status_load.set(text)
        for label in self.load_labels:
            label.configure(fg=self.theme["error" if overload else "muted"])

    def tab_failed(self, tab: EditorTab, text: str) -> None:
        self.log(f"ide: {tab.document.title}: {text}")

    def tab_player(self, tab: EditorTab, player: PlayerLine, letter: str) -> None:
        """S: stop / start now. R: stop / start at the bar. M: mute. solo: solo."""
        running = player.name in self._states(tab)
        if letter == "M":
            action = "mute"
        elif letter == "solo":
            action = "solo"
        elif running:
            action = "stop" if letter == "S" else "stop_at_bar"
        else:  # start: run its statement, the text is the definition
            quantize = (
                "bar" if letter == "R" and self.backend.capabilities.quantized_execute else "now"
            )
            self._run_block(tab, tab.statement(player), quantize)
            return
        self._sound(tab, "player_action", player=player.name, action=action)
        self.say(f"{player.name} {action.replace('_', ' ')}")

    def player_key(self, letter: str) -> None:
        tab = self.tab
        player = tab.player_at_cursor() if tab is not None else None
        if player is None:
            self.say("no player in this line")
        else:
            self.tab_player(tab, player, letter)

    def tab_live(self, tab: EditorTab, line: int, col: int) -> None:
        """A number was stepped: let a running player hear it right away."""
        found = tab.text.get(f"{line}.0", f"{line}.end")
        tab.lint_now()  # positions of players and sliders as they are now
        slider = tab.slider_at(line, col)
        if slider is not None and slider.call is not None:
            self.tab_slider(tab, slider.id, float(slider.call.value))
            return
        target = self.backend.language.live_target(tab.get_text(), line, col)
        player = next((p for p in tab.players if p.line <= line <= p.end_line), None)
        if player is None or player.name not in self._states(tab):
            return  # not playing: the next run picks the number up
        if target is not None:
            start, end = documents_number(found, col)
            value = float(found[start:end])
            self._sound(tab, "set_attr", player=target[0], attr=target[1], value=value)
            self.say(f"{target[0]}.{target[1]} = {found[start:end]}")
        else:  # inside a pattern or an expression: run the statement again
            self._run_block(tab, tab.statement(player), "now", flash=False)

    def tab_slider(self, tab: EditorTab, slider_id: str, value: float) -> None:
        self._sound(tab, "set_value", target=self._slider_id(tab, slider_id), value=value)

    def _step(self, direction: int) -> None:
        if self.tab is not None:
            self.tab.step_number(direction)

    def duplicate_block(self) -> None:
        if self.tab is not None:
            self.tab.duplicate_block()

    def comment_line(self) -> None:
        """Ctrl+/ or Ctrl+#: the selected lines in or out of comments; the
        players of lines that become comments stop (setting "comment_stops")."""
        tab = self.tab
        if tab is None:
            return
        first, last = tab.selected_lines()
        running = self._states(tab)
        found = tab.language.players(tab.get_text())  # as the text is now
        players = [p.name for p in found if first <= p.line <= last and p.name in running]
        commented, _, _ = tab.toggle_comment()
        if commented and players and self.settings.get("comment_stops", True):
            for name in dict.fromkeys(players):
                self._sound(tab, "player_action", player=name, action="stop")
            self.say(f"{', '.join(dict.fromkeys(players))} stop")

    def midi_learn(self) -> None:
        """Ctrl+L on a number or behind a bare `=`, then move a knob or fader:
        that control is written there, with a range that fits the parameter."""
        tab = self.tab
        number = tab.value_at_cursor() if tab is not None else None
        if not self.backend.capabilities.controller or number is None:
            self.say("put the cursor on a number or behind a =")
            return
        line, start, end, text = number
        target = self.backend.language.live_target(tab.get_text(), line, start)
        if not text:  # the line does not parse yet: the name is what stands before the =
            name = re.search(r"(\w+)\s*=\s*\Z", tab.text.get(f"{line}.0", at(line, start)))
            target = ("", name.group(1)) if name else None
        tab.text.mark_set("learn_a", at(line, start))
        tab.text.mark_set("learn_b", at(line, end))
        tab.text.mark_gravity("learn_a", "left")
        self._learning = tab
        self.say("move a knob or fader (Esc cancels)")  # on any device that can learn

        def learned(found: dict | None) -> None:
            if self._learning is not tab or tab not in self.tabs:
                return
            self._learning = None
            if found is None:
                self.say("no control moved")
                return
            code = self.backend.language.learn_code(
                found["kind"],
                int(found["number"]),
                target[1] if target else None,
                text,
                found.get("control"),
            )
            tab.text.delete("learn_a", "learn_b")
            tab.text.insert("learn_a", code)
            self.say(f"learned: {code}")

        self.backend.controller_learn(learned, self._controller_name or None)

    def tab_escape(self, tab: EditorTab) -> None:
        if self._learning is tab:
            self._learning = None
            self.backend.controller_learn(None, self._controller_name or None)
            self.say("learn cancelled")

    # --- browsers and help -------------------------------------------------------

    def _load_presets(self) -> None:
        language = self.backend.language
        if hasattr(language, "presets"):
            language.presets = library.load_presets(self.config_dir / "presets")

    def show_browser(self, tab: str | None = None) -> None:
        """The browser at a tab, or (F2) at the one it showed last."""
        if self.browser is None or not self.browser.open:
            self.browser = Browser(self, self.theme)
        self.browser.show(tab or str(self.settings.get("browser_tab") or ""))

    def browser_tab_shown(self, tab: str) -> None:
        if self.settings.get("browser_tab") != tab:
            self.settings["browser_tab"] = tab
            self._save_settings_soon()

    def show_help(self) -> None:
        if self.tab is not None and not self.tab.show_help():
            self.say("no help for this word")

    def insert_text(self, text: str) -> None:
        if self.tab is not None:
            self.tab.insert_text(text)

    def insert_loop(self, name: str) -> None:
        """A file of a loop folder at the cursor: loop("name")."""
        tab = self.tab
        if tab is None:
            return
        line, col = position(tab.text, "insert")
        old = tab.text.get(f"{line}.0", f"{line}.end")
        new, cursor = library.insert_loop(old, col, name, tab.get_text())
        tab.text.delete(f"{line}.0", f"{line}.end")
        tab.text.insert(f"{line}.0", new)
        tab.text.mark_set("insert", at(line, cursor))
        tab.text.focus_set()

    def insert_sample(self, char: str, index: int, pack: int = 0) -> None:
        """Put a sample character at the cursor, with `spack=` and `sample=`
        where they fit."""
        tab = self.tab
        if tab is None:
            return
        line, col = position(tab.text, "insert")
        old = tab.text.get(f"{line}.0", f"{line}.end")
        new, cursor = library.insert_sample(old, col, char, index, pack)
        tab.text.delete(f"{line}.0", f"{line}.end")
        tab.text.insert(f"{line}.0", new)
        tab.text.mark_set("insert", at(line, cursor))
        tab.text.focus_set()

    def insert_player(self, synth: str, template: str) -> None:
        """A new player line for a synth, on its own line, with tab stops."""
        tab = self.tab
        if tab is None:
            return
        name = self.backend.language.player_name(synth, tab.get_text())
        if tab.text.get("insert linestart", "insert lineend").strip():
            tab.text.mark_set("insert", "insert lineend")
            tab.text.insert("insert", "\n\n")
        tab.insert_snippet(f"{name} >> {synth}{template}")

    def save_preset(self, name: str) -> bool:
        """Keep the player statement at the cursor as a preset of its synth."""
        tab = self.tab
        player = tab.player_at_cursor() if tab is not None else None
        found = library.preset_from_statement(tab.statement(player).code) if player else None
        if found is None:
            self.say("put the cursor on a player line")
            return False
        try:
            path = library.save_preset(self.config_dir / "presets", found[0], name, found[1])
        except OSError as exc:
            self._failed("preset not saved", exc)
            return False
        self._load_presets()
        self.say(f"preset saved: {found[0]}/{path.stem}")
        return True

    # --- completion and palettes ------------------------------------------------

    def complete(self) -> None:
        if self.tab is not None:
            self.tab.complete()

    def _text_event(self, name: str) -> None:
        """Let the editor's own binding do it (undo, redo)."""
        if self.tab is not None:
            self.tab.text.event_generate(name)

    def _find(self, replace: bool) -> None:
        if self.tab is not None:
            self.tab.show_find(replace)

    def _find_next(self, direction: int) -> None:
        if self.tab is not None:
            self.tab.find_next(direction)

    def _shift(self, out: bool) -> None:
        if self.tab is not None:
            self.tab.shift_lines(out)

    def value_slider(self) -> None:
        """A slider for the parameter at the cursor (lpf=800): drag it or use ↑ ↓."""
        tab = self.tab
        if tab is not None and not tab.open_slider():
            self.say("no parameter here (e.g. lpf=800)")

    def select_all(self) -> None:
        tab = self.tab
        if tab is not None:
            tab.text.tag_add("sel", "1.0", "end-1c")
            tab.text.mark_set("insert", "end-1c")

    # --- bookmarks ---------------------------------------------------------------

    def toggle_bookmark(self) -> None:
        tab = self.tab
        if tab is None:
            return
        on = tab.toggle_bookmark()
        self.say(f"bookmark {tab.cursor_line}" if on else "bookmark off")
        self._keep_bookmarks(tab)

    def goto_bookmark(self, direction: int) -> None:
        tab = self.tab
        if tab is not None and tab.goto_bookmark(direction) is None:
            self.say("no bookmarks (Ctrl+B)")

    def bookmark_palette(self) -> None:
        tab = self.tab
        if tab is None:
            return
        entries = [
            (f"{line:>4}  {tab.text.get(f'{line}.0', f'{line}.0 lineend').strip()}", line)
            for line in tab.bookmarks()
        ]
        if not entries:
            self.say("no bookmarks (Ctrl+B)")
            return
        self._open_palette("Bookmarks", entries, lambda line: self._jump_to(tab, line))

    def _jump_to(self, tab: EditorTab, line: int) -> None:
        tab.text.mark_set("insert", f"{line}.0")
        tab.text.see("insert")
        tab.text.focus_set()

    def clear_bookmarks(self) -> None:
        tab = self.tab
        if tab is not None:
            tab.set_bookmarks([])
            self._keep_bookmarks(tab)
            self.say("bookmarks cleared")

    def _keep_bookmarks(self, tab: EditorTab) -> None:
        """Bookmarks of a saved file come back when it is opened again."""
        if tab.document.path is not None:
            bookmarks.store(self.settings, str(tab.document.path), tab.bookmarks())
            self._save_settings()

    def _open_palette(
        self,
        title: str,
        entries: list[tuple[str, object]],
        on_pick,
        actions=None,
        hint="",
        preview=None,
    ) -> None:
        if self.palette is not None:
            self.palette.close()
        self.palette = Palette(
            self.root, title, entries, on_pick, self.theme, actions, hint, preview
        )

    def key_palette(self) -> None:
        """Help > Keys: every command that has a key, to search and to run."""
        self.command_palette(keys_only=True)

    def command_palette(self, keys_only: bool = False) -> None:
        entries = []

        def add(menu: str, items: list) -> None:
            for item in items:
                if item is None:
                    continue
                if len(item) == 2:
                    add(menu, item[1])
                elif item[3] not in (self.command_palette, self.key_palette):
                    label, accelerator, _, command = item
                    if keys_only and accelerator:
                        entries.append((f"{accelerator:<15}{menu}: {label.rstrip('…')}", command))
                    elif not keys_only:
                        shortcut = f"   {accelerator}" if accelerator else ""
                        entries.append((f"{menu}: {label.rstrip('…')}{shortcut}", command))

        for menu, items in self._commands():
            add(menu, items)
        panel = [
            ("View: Console", "F4", self.toggle_console),
            ("View: OSC stream", "Shift+F4", self.toggle_osc),
            ("View: Controller", "F6", self.toggle_controller),
            ("View: Clear log", "", self.clear_log),
        ]
        for label, key, command in panel:
            if keys_only and key:
                entries.append((f"{key:<15}{label}", command))
            elif not keys_only:
                entries.append((f"{label}   {key}".rstrip(), command))
        self._open_palette("Keys" if keys_only else "Commands", entries, lambda command: command())

    def snippet_dirs(self) -> list[Path]:
        return [snippets.BUILTIN_DIR, *self.backend.language.snippet_dirs, self.snippet_dir]

    def snippet_palette(self) -> None:
        found = snippets.load(self.snippet_dirs())
        width = max((len(s.name) for s in found), default=0)
        entries = [
            (f"{s.name:<{width}}  {s.description}" if s.description else s.name, s.body)
            for s in found
        ]
        self._open_palette(
            "Snippets",
            entries,
            self._insert_snippet,
            preview=lambda body: snippets.expand(str(body))[0],
        )

    def new_snippet(self, name: str | None = None) -> EditorTab | None:
        """A snippet of one's own from the selection (or a small example),
        opened as a file: saving it is all it takes."""
        if name is None:
            name = prompts.ask_text(self.root, "New snippet", "name", self.theme, ok="create")
        if not name or not name.strip():
            return None
        body = self.tab.text.get("sel.first", "sel.last") if self._has_selection() else ""
        try:
            path = snippets.create(self.snippet_dir, name, body)
        except OSError as exc:
            self._failed("snippet not created", exc)
            return None
        return self._open_snippet(path)

    def _has_selection(self) -> bool:
        return self.tab is not None and bool(self.tab.text.tag_ranges("sel"))

    def edit_snippet(self) -> None:
        """Pick a snippet and open its file; a built-in one is copied first."""
        own = self.snippet_dir.resolve()
        entries = []
        for snippet in snippets.load(self.snippet_dirs()):
            mine = snippet.path is not None and snippet.path.parent.resolve() == own
            label = snippet.name if mine else f"{snippet.name}   (built-in: edits a copy)"
            entries.append((label, snippet))
        self._open_palette("Edit snippet", entries, self._edit_snippet)

    def _edit_snippet(self, snippet: snippets.Snippet) -> EditorTab | None:
        try:
            return self._open_snippet(snippets.own_copy(snippet, self.snippet_dir))
        except OSError as exc:
            self._failed("snippet not opened", exc)
            return None

    def _open_snippet(self, path: Path) -> EditorTab | None:
        tab = self.open_file(path)
        if tab is not None:
            self.say("snippet: ${1:text} is a tab stop, $0 the end; save to use it")
        return tab

    def insert_banner(self, comment: str | None = None) -> None:
        """Big letters as comment lines, above the cursor's line (one undo
        step). Without `comment` a dialog asks for text, font and frame."""
        tab = self.tab
        if tab is None:
            return
        if comment is None:
            selected = tab.text.get("sel.first", "sel.last") if tab.text.tag_ranges("sel") else ""
            comment = prompts.ask_banner(self.root, self.theme, selected.strip()[:40])
        if not comment:
            return
        line = tab.cursor_line
        tab._replace(f"{line}.0", f"{line}.0", comment)
        tab.text.mark_set("insert", f"{line + comment.count(chr(10))}.0")
        tab.text.see("insert")
        tab.text.focus_set()

    def _insert_snippet(self, body: str) -> None:
        if self.tab is not None:
            self.tab.insert_snippet(body)

    def _save_settings(self) -> bool:
        if self._save_job is not None:
            self.root.after_cancel(self._save_job)
            self._save_job = None
        try:
            library.save_settings(self.config_dir, self.settings)
        except OSError as exc:
            self._failed("settings not saved", exc)
            return False
        return True

    def _save_settings_soon(self) -> None:
        """Save once things have been quiet for a moment, not on every step."""
        if self._save_job is not None:
            self.root.after_cancel(self._save_job)
        self._save_job = self.root.after(SAVE_DELAY_MS, self._save_settings)

    # --- execution --------------------------------------------------------------

    def run(self, finder, quantize: str = "now") -> None:
        tab = self.tab
        if tab is None:
            return
        block: Block | None = finder(tab.get_text(), tab.cursor_line)
        if block is not None:
            self._run_block(tab, block, quantize)

    def _run_block(self, tab: EditorTab, block: Block, quantize: str = "now", flash=True) -> None:
        if tab.plain:
            self.say(f"{tab.document.name}: text, nothing runs")
            return
        if self.link is not None and (tab is self.session_tab or self._guest()):
            lines = {"first_line": block.first_line, "last_line": block.last_line}
            tab.flash(block.first_line, block.last_line, colour=collab.colour_for(self.link.id))
            flash = False
            if not self.link.is_host:  # the host has the sound: it runs the block
                ids = [self._slider_id(tab, i) for i in tab.slider_ids(*lines.values())]
                code = self.backend.language.with_slider_ids(block.code, ids) if ids else block.code
                private = tab is not self.session_tab  # the others do not have this text
                self.link.send(
                    {"t": "exec", "code": code, "quantize": quantize, "private": private, **lines}
                )
                tab.history.add(block.code)
                self.say("sent to host")
                return
            self.link.send({"t": "flash", **lines})
        self._run_id += 1
        mark = f"run{self._run_id}"
        tab.mark_block(mark, block.first_line)
        tab.note_started(block.first_line, block.last_line)  # its notes light up there
        tab.clear_errors(block.first_line, block.last_line)
        if quantize == "bar":
            tab.set_pending(block.first_line, block.last_line, True)
            self.say("next bar")
        elif flash:
            tab.flash(block.first_line, block.last_line)
            if self.projection is not None and tab is self.tab:
                self.projection.flash(block.first_line, block.last_line)
        tab.history.add(block.code)
        self._note_clips(tab, block)
        ids = tab.slider_ids(block.first_line, block.last_line)
        self.backend.execute(
            self.backend.language.with_slider_ids(block.code, ids) if ids else block.code,
            block.first_line,
            quantize=quantize,
            on_done=lambda result: self._exec_done(tab, block, mark, quantize, result),
        )

    def _exec_done(
        self, tab: EditorTab, block: Block, mark: str, quantize: str, result: ExecResult
    ) -> None:
        # what the code made (a Group, a player) reaches the controllers'
        # columns with the next launcher tick, even if the grid looks the same
        self._lights_sent.clear()
        if tab not in self.tabs:  # closed in the meantime
            if not result.ok:
                self.log(result.traceback or f"{result.error_type}: {result.message}")
            return
        first = tab.block_line(mark, block.first_line)  # the block may have moved
        last = first + block.last_line - block.first_line
        if quantize == "bar":
            tab.set_pending(first, last, False)
            if result.ok:
                tab.flash(first, last)
        if result.ok:
            self.say("ok")
            return
        if result.error_type == "Cancelled":
            self.say("cancelled")
            return
        line = first + (result.line or 1) - 1
        if result.line:
            tab.mark_error(line)
        hint = self.backend.language.fix(result.error_type or "", result.message or "", block.code)
        tip = f" – {hint}" if hint else ""
        self.say(f"line {line}: {result.error_type}: {result.message}{tip}", error=True)
        self.log(result.traceback or f"{result.error_type}: {result.message}")
        if hint:
            self.log(f"hint: {hint}")

    def stop_all(self) -> None:
        if not self._guest():
            self.backend.stop_all()
        self._tell_host("stop_all")
        self.say("stop all")

    def panic(self) -> None:
        if not self._guest():
            self.backend.panic()
        self._tell_host("panic")
        self.say("panic")

    # --- stage: projection, themes, scenes, block history -------------------------

    @property
    def theme_dir(self) -> Path:
        return self.config_dir / "themes"

    @property
    def scene_dir(self) -> Path:
        return self.config_dir / "scenes"

    def toggle_projection(self) -> None:
        if self.projection is not None:
            self.projection.close()
            return
        self.projection = Projection(self, self.theme, self._projection_closed, self.look)
        if self.tab is not None:
            self.tab.text.focus_set()

    def projection_fullscreen(self) -> None:
        """Fullscreen on and off; opens the projection if it is closed."""
        if self.projection is None:
            self.toggle_projection()
            self.projection.set_fullscreen(True)
        else:
            self.projection.toggle_fullscreen()
        self.say("projection fullscreen" if self.projection.fullscreen else "projection window")

    def _projection_closed(self) -> None:
        self.projection = None

    @property
    def look(self) -> stage.Look:
        """The projection's settings; a theme's own picture is the default."""
        stored = self.settings.get("projection")
        return stage.look_from(stored if stored else {"image": self.theme.get("image")})

    def projection_settings(self) -> ProjectionDialog:
        if not self._raised(self.projection_dialog):
            self.projection_dialog = ProjectionDialog(
                self.root,
                self.look,
                self.set_look,
                self.theme,
                tabs=lambda: [t.document.name for t in self.tabs],
                presets=self.settings.get("projection_presets"),
                save_presets=self._save_look_presets,
            )
        return self.projection_dialog

    def _raised(self, dialog) -> bool:
        """Bring a dialog that is still open to the front. A second one of
        its kind would start from old values and write them over the first's."""
        try:
            if dialog is None or not dialog.window.winfo_exists():
                return False
            if isinstance(dialog.window, tk.Toplevel):
                dialog.window.deiconify()
                dialog.window.lift()
                dialog.window.focus_set()
            else:  # docked: its keys work while it has the focus
                getattr(dialog, "canvas", dialog.window).focus_set()
        except tk.TclError:
            return False
        return True

    def _save_look_presets(self, presets: dict) -> None:
        self.settings["projection_presets"] = presets
        self._save_settings_soon()

    def set_look(self, look: stage.Look) -> None:
        self.settings["projection"] = look.as_dict()
        if self.projection is not None:
            self.projection.set_look(look)
        self._save_settings_soon()  # a slider sends this for every step

    def set_theme(self, name: str) -> None:
        """Switch colours by building the window again; the sound is not touched.

        Text, cursor and block history survive, the undo history does not.
        """
        rejected: list[str] = []
        theme = themes.load(name, self.theme_dir, rejected)  # before anything is torn down
        self.leave_session()  # the session's tab is about to be rebuilt
        kept = [
            (
                t.document,
                t.get_text(),
                t.text.index("insert"),
                t.document.backed_up,
                t.history,
                t.bookmarks(),
            )
            for t in self.tabs
        ]
        current = self.notebook.index("current") if self.tabs else 0
        status = (self.status_msg.get(), self.status_clock.get(), self.status_conn.get())
        projecting = self.projection is not None
        fullscreen = projecting and self.projection.fullscreen
        self._drop_osc()  # built again with the window, if it is on
        windows = [w for w in (self.keyboard_window,) if w is not None]
        reopen = [type(w) for w in windows]
        for window in windows:  # properly: the OSC stream stops, held notes end
            window.close()
        for child in self.root.winfo_children():
            child.destroy()
        self.tabs, self.controller, self._controller_window = [], None, None
        self._docked, self._dock_up, self._windows = None, False, {}
        self.browser, self.palette, self.projection = None, None, None
        self.theme = theme
        self.theme_name.set(name)
        try:
            self._build()
        except (tk.TclError, ValueError, KeyError, TypeError) as exc:
            # never leave an empty window: the texts live only in `kept` now
            for child in self.root.winfo_children():
                child.destroy()
            self.tabs = []
            self.theme, name, problem = themes.merged({}), themes.DEFAULT, exc
            self.theme_name.set(name)
            self._build()
            self.log(f"ide: theme not usable ({problem}), back to {name}\n")
        for document, text, cursor, backed_up, history, marked in kept:
            tab = self._add_tab(document, text, dirty=document.dirty)
            document.backed_up = backed_up
            tab.history = history
            tab.set_bookmarks(marked)
            tab.text.mark_set("insert", cursor)
            tab.text.see(cursor)
        if kept:
            self.notebook.select(current)
        for var, value in zip(
            (self.status_msg, self.status_clock, self.status_conn), status, strict=True
        ):
            var.set(value)
        self.conn_label.configure(fg=self.theme["ok" if self._conn_good else "warn"])
        self._show_load()
        self._place_controller()
        if projecting:
            self.toggle_projection()
            self.projection.set_fullscreen(fullscreen)
        if KeyboardWindow in reopen:
            self.show_keyboard()
        self.settings["theme"] = name
        if self._save_settings():
            self.say(f"theme {name}")
        self._report_theme(rejected)

    def _report_theme(self, rejected: list[str]) -> None:
        files = [r for r in rejected if r.endswith(".json")]
        colours = [r for r in rejected if not r.endswith(".json")]
        if files:
            self.log(f"ide: theme file unreadable, dark theme used: {', '.join(files)}\n")
        if colours:
            self.log(f"ide: theme colours must be #rrggbb, ignored: {', '.join(colours)}\n")

    def save_scene(self) -> None:
        tab = self.tab
        if tab is None:
            return
        try:
            scene = scenes.save_scene(self.scene_dir, tab.document.name, tab.get_text())
        except OSError as exc:
            self._failed("scene not saved", exc)
            return
        self.say(f"scene saved: {scene.label}")

    def scene_palette(self) -> None:
        entries = [(scene.label, scene) for scene in scenes.list_scenes(self.scene_dir)]
        if not entries:
            self.say("no scenes yet (Ctrl+Alt+S)")
            return
        self._open_palette(
            "Scenes",
            entries,
            self.open_scene,
            {"F2": self.rename_scene, "Delete": self.delete_scene},
            "Enter open · F2 rename · Del delete",
        )

    def rename_scene(self, scene: scenes.Scene) -> None:
        name = prompts.ask_text(self.root, "Rename scene", "name", self.theme, scene.name)
        if name and name.strip():
            try:
                scene = scenes.rename_scene(scene, name)
            except OSError as exc:
                self._failed("scene not renamed", exc)
            else:
                self.say(f"scene: {scene.label}")
        self.scene_palette()

    def delete_scene(self, scene: scenes.Scene) -> None:
        text = f"Delete the scene {scene.label}?"
        if prompts.choose(self.root, "Delete scene", text, ["delete", "cancel"], self.theme) == (
            "delete"
        ):
            try:
                scenes.delete_scene(scene)
            except OSError as exc:
                self._failed("scene not deleted", exc)
            else:
                self.say(f"scene deleted: {scene.label}")
        if scenes.list_scenes(self.scene_dir):
            self.scene_palette()

    def open_scene(self, scene: scenes.Scene) -> None:
        """A snapshot comes back as a new unsaved tab; nothing is overwritten."""
        try:
            text = documents.read_file(scene.path)
        except OSError as exc:
            self._failed("cannot open", exc)
            return
        self._add_tab(self._untitled(), text, dirty=True)
        self.say(f"scene: {scene.label}")

    def block_version(self, direction: int) -> None:
        tab = self.tab
        block = find_block(tab.get_text(), tab.cursor_line) if tab is not None else None
        if block is None:
            return
        code = tab.history.step(block.code, direction)
        if code is None:
            self.say("no older version" if direction < 0 else "no newer version")
            return
        tab.replace_block(block, code)
        self.say("older version" if direction < 0 else "newer version")

    # --- about and settings ------------------------------------------------------

    def toggle_keyboard(self) -> None:
        """F9: the docked keyboard shows and hides; one in a window comes
        to the front (its × or Escape closes it)."""
        window = self.keyboard_window
        if window is not None and window.docked:
            try:
                if window.window.winfo_exists():
                    window.close()
                    return
            except tk.TclError:
                pass
        self.show_keyboard()

    def show_keyboard(self) -> KeyboardWindow | None:
        """A piano to play with the mouse or the computer keys, at once."""
        if not self.backend.capabilities.keyboard:
            self.say(f"{self.backend.name}: no keyboard")
            return None
        if not self._raised(self.keyboard_window):
            docked = self._keyboard_docked()
            self.detach_keyboard.set(not docked)
            self.keyboard_window = KeyboardWindow(
                self.root,
                self.theme,
                lambda note, velocity, on: self.backend.keyboard_note(note, velocity, on),
                self.backend.keyboard_synth,
                self.backend.live_synths(),
                self._keyboard_closed,
                self.toggle_recording,
                scales=getattr(self.backend.language, "scales", None),
                set_hold=self.backend.keyboard_hold,
                dock=self.pane if docked else None,
            )
            if docked:  # under the editor, above the bottom dock, as the controller
                below = self._dock_shown("bottom")
                where = self.docks["bottom"] if below else "end"
                self.pane.insert(where, self.keyboard_window.window, weight=0)
            # its own keys, also docked, where the editor's bindings do not reach
            keys = {self.keyboard_window.window, self.keyboard_window.canvas}
            for widget in keys:
                for sequence, direction in (("<Shift-F9>", 1), ("<Control-Shift-F9>", -1)):
                    widget.bind(sequence, breaking(lambda d=direction: self.step_live_synth(d)))
                widget.bind("<F9>", breaking(self.toggle_keyboard))
            if not getattr(self.backend.language, "scales", None):
                self.backend.fetch("scales", self._keyboard_scales)
            self.keyboard_window.show_scale(self._clock_state)
            if self._keyboard_state is not None:
                self.keyboard_window.show_state(self._keyboard_state)
        return self.keyboard_window

    def step_live_synth(self, direction: int) -> None:
        """The next or the previous synth for playing live, with or without
        the keyboard window; the status line shows it."""
        live = self.backend.capabilities.keyboard
        names = self.backend.live_synths() if live else []
        if not names:
            self.say(f"{self.backend.name}: no synths to play")
            return
        window = self.keyboard_window
        # pressed again before the runtime answered: count on from our own choice
        picked, when = self._live_pick
        if picked and time.monotonic() - when < LIVE_PICK_SECONDS:
            current = picked
        else:
            current = (self._keyboard_state or {}).get("synth") or (
                window.synth.get() if window is not None else ""
            )
        name = combo_jump.step(names, current, direction)
        self._live_pick = (name, time.monotonic())
        self.backend.keyboard_synth(name)
        if window is not None:
            window.synth.set(name)
        self.say(f"live synth: {name}")

    def _keyboard_scales(self, scales: dict) -> None:
        if self.keyboard_window is not None and scales:
            self.keyboard_window.set_scales(scales)

    def _keyboard_closed(self) -> None:
        self.keyboard_window = None  # a recording goes on: REC on the controller ends it

    def _keyboard_docked(self) -> bool:
        """The keyboard's place: `LivePlay(dock=…)`, else the user's choice,
        else a window (docking.py)."""
        state = self._keyboard_state or {}
        return docking.docked(state, self.settings.get("docked"), docking.KEYBOARD)

    def _keyboard_placed(self) -> None:
        """An open keyboard moves when its place changed (the code's `dock=`)."""
        window = self.keyboard_window
        if window is not None and window.docked != self._keyboard_docked():
            window.close()
            self.show_keyboard()

    def _keyboard_detach_toggled(self) -> None:
        """View > Arrange > Keyboard in a window: remembered; unless the code
        says `dock=`."""
        state = self._keyboard_state or {}
        if docking.from_code(state):
            self.detach_keyboard.set(not state.get("dock"))
            self.say(f"dock={bool(state.get('dock'))} in the code")
            return
        self.settings.setdefault("docked", {})[docking.KEYBOARD] = not self.detach_keyboard.get()
        self._save_settings_soon()
        self._keyboard_placed()

    def toggle_recording(self) -> None:
        """Start recording the keyboard from the next bar, or stop it. The
        runtime decides which (the REC button may have started it) and sends
        the take as a `recorded` event, which puts it into the editor."""
        window = self.keyboard_window
        self.backend.keyboard_record("toggle", click=window.click.get() if window else True)

    def _recorded(self, take: dict) -> None:
        """The take as a new player, on a line of its own after the cursor's."""
        tab, window = self.tab, self.keyboard_window
        grid = recording.GRIDS.get(window.grid.get(), 0.25) if window is not None else 0.25
        synth = (self._keyboard_state or {}).get("synth") or (
            window.synth.get() if window is not None else "pluck"
        )
        used = {p.name for p in tab.players} | set(self.player_states) if tab else set()
        name = recording.free_player(used)
        code = recording.to_code(take, name, synth, grid) if take and tab else ""
        if not code:
            self.say("nothing recorded")
            return
        text = tab.text
        if text.get("insert linestart", "insert lineend").strip():
            text.mark_set("insert", "insert lineend")
            code = "\n" + code
        else:
            text.mark_set("insert", "insert linestart")
        text.insert("insert", code)
        text.see("insert")
        tab.lint_now()
        self.say(f"{name}: {take['bars']} bars recorded · Ctrl+Enter plays it")

    def watch_osc(self, watcher: object, on: bool) -> None:
        """The OSC stream is subscribed while anything shows it: the OSC
        window, an area of the projection."""
        if on:
            self._osc_watchers.add(id(watcher))
        else:
            self._osc_watchers.discard(id(watcher))
        wanted = bool(self._osc_watchers)
        if wanted != self._osc_watched:
            self._osc_watched = wanted
            self.backend.watch_osc(wanted)

    def osc_text(self) -> str:
        """The latest OSC lines, for the projection."""
        return "\n".join(self._osc_lines)

    def open_home(self) -> None:
        """Help > JamCoder on GitHub: the repository in the system's browser."""
        try:
            opened = webbrowser.open(HOME)
        except Exception:  # no browser, no display: the address is still of use
            opened = False
        self.status_msg.set(HOME if opened else f"no browser: {HOME}")

    def show_about(self) -> AboutDialog:
        if not self._raised(self.about_dialog):
            self.about_dialog = AboutDialog(self.root, self.theme)
        return self.about_dialog

    def show_settings(self) -> SettingsDialog:
        if self._raised(self.settings_dialog):
            return self.settings_dialog
        names = themes.names(self.theme_dir)
        current = {
            **self.settings,
            "theme": self.theme_name.get(),
            "console_side": self.console_side,
            "osc_side": self.osc_side,
            "keep_runtime": self.keep_runtime.get(),
            **{f"auto_hide_{edge}": var.get() for edge, var in self.auto_hide.items()},
        }
        self.settings_dialog = SettingsDialog(
            self.root,
            current,
            names,
            getpass.getuser(),
            self.apply_settings,
            self.theme,
            self.backend.name,
            self.backend.options(),
            on_live=self.apply_live,
            on_restart=self.restart_engine,
            pack_folder=self.backend.sample_pack(),
            refresh_options=self.backend.options,
        )
        return self.settings_dialog

    def apply_live(self, values: dict) -> None:
        """What the settings window applies at once: places of the panels."""
        if "console_side" in values:
            self.set_console_side(values["console_side"])
        if "osc_side" in values:
            self.set_osc_side(values["osc_side"])
        for edge, var in self.auto_hide.items():
            key = f"auto_hide_{edge}"
            if key in values and bool(values[key]) != var.get():
                var.set(bool(values[key]))
                self._auto_hide_toggled(edge)

    def _keep_runtime_toggled(self) -> None:
        self.settings["keep_runtime"] = self.keep_runtime.get()
        self._save_settings()

    def restart_engine(self, tries: int = 50) -> None:
        """Stop the runtime and start it again (the music stops)."""
        self.backend.stop()
        self.say("restarting…")

        def again(left: int) -> None:
            if self.backend.restart():
                self.say("starting…")
            elif left > 0:
                self.root.after(100, again, left - 1)
            else:
                self.say("could not start again: Engine › Restart", error=True)

        self.root.after(100, again, tries)

    def apply_settings(self, values: dict) -> None:
        """Name, session port and token apply to the next session."""
        theme = values.pop("theme", "")
        live = {key: values.pop(key) for key in LIVE_KEYS if key in values}
        self.settings.update(values)
        self.comment_stops.set(bool(self.settings.get("comment_stops", True)))
        self.keep_runtime.set(bool(self.settings.get("keep_runtime", self.keep_runtime.get())))
        self.apply_live(live)
        for tab in self.tabs:
            tab.auto_complete = self._complete_after()
        self.backend.configure(self.settings.get(self.backend.name) or {})
        if "docked" in values:  # the devices page: panels move at once
            self._place_controller()
            self._keyboard_placed()
        if theme and theme != self.theme_name.get():
            self.set_theme(theme)  # saves the settings, too
            return
        if self._save_settings():
            self.say("settings saved")

    # --- learning: inspector, tutorials, examples ---------------------------------

    def inspect(self) -> None:
        tab = self.tab
        code = tab.inspect_target() if tab is not None else ""
        if not code:
            self.say("nothing to inspect here")
            return

        def done(result: dict) -> None:
            if tab not in self.tabs:
                return
            if result.get("error"):
                self.say(f"inspect: {result['error']}", error=True)
            else:
                tab.show_inspector(code, result)

        self.backend.inspect(code, done)

    def lesson_palette(self, kind: str) -> None:
        entries = [(title, path) for title, path in learn.files(kind, self.config_dir)]
        self._open_palette(kind.capitalize(), entries, self.open_lesson)

    def open_lesson(self, path: Path) -> None:
        """A lesson opens as a copy in a new tab, so the original stays as it is."""
        try:
            text = documents.read_file(path)
        except OSError as exc:
            self._failed("cannot open", exc)
            return
        self._add_tab(self._untitled(), text)
        self.say(learn.title(path))

    # --- headless checks ----------------------------------------------------------

    def screenshot(self, path: str, widget=None) -> None:
        """Save the window (or another toplevel) as an image (needs ImageMagick's `import`)."""
        self.root.update()
        window = hex((widget or self.root).winfo_id())
        try:  # the menu bar lives in Tk's wrapper window, the X parent
            info = subprocess.run(
                ["xwininfo", "-children", "-id", window], capture_output=True, text=True, timeout=5
            ).stdout
            parent = re.search(r"Parent window id: (0x[0-9a-f]+) \"", info)
            window = parent.group(1) if parent else window
        except (OSError, subprocess.SubprocessError):
            pass
        subprocess.run(["import", "-window", window, path], check=False, timeout=20)

    # --- shutdown -----------------------------------------------------------------

    def _confirm_quit(self) -> bool:
        """Players are running and would stop with the IDE: ask first."""
        count = len(self.player_states)
        if not count or self.keep_runtime.get():
            return True
        text = f"{count} player{'s' if count > 1 else ''} running. Quitting stops the sound."
        return prompts.choose(self.root, "Quit", text, ["quit", "cancel"], self.theme) == "quit"

    def close(self, force: bool = False) -> None:
        if self._closed:
            return
        if not force and not self._confirm_discard(self.tabs):
            return
        if not force and not self._confirm_quit():
            return
        self.leave_session()
        self.recorder.stop()  # the files are finished below, before Renardo goes
        self._remember_size()
        self._save_settings()
        self._closed = True
        for tab in self.tabs:  # clean exit: no backups left behind
            documents.remove_backup(tab.document, self._backup_dir(tab.document))
        self.instance.release()
        if self.monitor is not None:
            self.monitor.stop()
        try:  # gone from the screen at once; ending Renardo may take seconds
            self.root.withdraw()
            self.root.update_idletasks()
        except tk.TclError:
            pass
        self.recorder.wait()
        try:
            self.backend.stop(keep_runtime=self.keep_runtime.get())
        finally:
            self.root.destroy()
