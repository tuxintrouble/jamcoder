"""Main window: menu, editor tabs, log panel, status line.

Wired to a Backend through a thread-safe queue; only the GUI thread touches
Tk. What can be decided without Tk lives in modules of its own (blocks,
highlight, documents, panels …); sessions and panel placement are the parts
in app_session and app_panels.
"""

from __future__ import annotations

import collections
import getpass
import queue
import re
import subprocess
import threading
import time
import tkinter as tk
import webbrowser
from collections import deque
from collections.abc import Callable
from pathlib import Path
from tkinter import ttk

from . import (
    about,
    collab,
    combo_jump,
    docking,
    documents,
    learn,
    library,
    menu_guard,
    numbers,
    panels,
    piece_time,
    prompts,
    recording,
    reveal,
    rounded,
    session,
    setup_check,
    shared,
    sounds,
    toolbar_items,
)
from . import theme as themes
from .about import HOME, AboutDialog
from .app_arp import ArpPart
from .app_audition import AuditionPart
from .app_beat import BeatEditorPart
from .app_bounce import BouncePart
from .app_commands import GLOBAL_LABELS, PANIC_KEYS, CommandsPart
from .app_fifths import FifthsPart
from .app_files import FilesPart
from .app_fixed import FixedViewPart
from .app_launcher import LAUNCH_TICK_MS, SEQUENCE_TICK_MS, LauncherPart
from .app_looper import LooperPart
from .app_mixer import MixerViewPart
from .app_palettes import PalettesPart
from .app_panels import PanelPart
from .app_piano import PianoRollPart
from .app_player import FOLD_FONT, PlayerViewPart
from .app_sample import SampleEditorPart
from .app_session import SessionPart
from .app_stage import StagePart
from .backends.base import Backend, ExecResult
from .blocks import Block, find_block
from .browser import Browser
from .documents import Document
from .editor import EditorTab
from .keyboard_window import KeyboardWindow
from .keys import breaking, caps_safe
from .language import PlayerLine
from .looper_window import fx_problem
from .meters import Meter
from .monitor import Monitor, Relief, cpu_shares, meters, monitor_text
from .osc_window import OscView, OscWindow, format_payload
from .popups import Palette
from .projection import Projection
from .recorder import Recorder
from .settings_dialog import LIVE_KEYS, SettingsDialog, ruler
from .settings_dialog import on_top as on_top_setting
from .setup_window import SetupDialog
from .theme import FONT_FAMILY, UI_FONT_FAMILY, UI_FONT_SIZE, blend
from .tkindex import at
from .toolbar import ON, Toolbar
from .view_style import HEAD_FONT, VALUE_FONT
from .widgets import Tooltip, hover_ring

OSC_KEPT = 300  # OSC lines kept for the projection
SCROLL_PX = 10  # a scrollbar's thickness at 100 %
SIZE = "1200x800"  # of the main window at the start
SASH = 7  # height of the handle between editor and panels
SCROLL_W = 15  # the editor's scrollbar: the folded right arrow stays left of it
HOVER_MS = 100  # how often the pointer is looked at for auto-hide
DRAIN_MS = 15
LIVE_PICK_SECONDS = 2.0  # Shift+F9 again within this counts on from our own pick
TAKE_START, TAKE_END = "jc_take_start", "jc_take_end"  # marks round the take inserted last
LOG_HINT = "Renardo's messages and errors · F4 hides"
LOG_MAX_LINES = 5000


DEFAULT_FONTS = ("TkDefaultFont", "TkFixedFont", "TkTextFont", "TkMenuFont", "TkHeadingFont")


def hold_default_fonts(root: tk.Misc) -> None:
    """Tk makes every new widget with its class's default font first and lets
    it go when `font=` replaces it; if no widget keeps it, each widget looks it
    up again through fontconfig, some 3 ms (the player view's hundreds of
    labels: seconds). One unseen label per default font keeps them."""
    held = getattr(root, "_jc_fonts", None)
    if held and all(label.winfo_exists() for label in held):
        return
    root._jc_fonts = [tk.Label(root, font=name) for name in DEFAULT_FONTS]


def sash_hover(event) -> None:
    """A paned window lights its handles while the mouse is on one (audit U29)."""
    widget = event.widget
    try:
        on = widget.identify(event.x, event.y) != ""
        widget.state(["active" if on else "!active"])
    except (tk.TclError, AttributeError):
        return


def documents_number(line: str, col: int) -> tuple[int, int]:
    """Span of the number at `col` (the caller knows there is one)."""
    return numbers.number_at(line, col) or (col, col)


def keys_text(state: dict | None) -> str:
    """'keys: pluck · Keystation' while a keyboard plays, else nothing."""
    if not state:
        return ""
    port = str(state.get("port") or "").split(":")[0] if state.get("connected") else ""
    return (f"keys: {state.get('synth') or '?'}" + (f" · {port}" if port else ""))[:40]


STATUS_PADY = (3, 3)  # above and below the line of the status bar
MESSAGE_CHARS = (16, 70)  # the status message's width: at least, at most


def message_width(text: str) -> int:
    """Characters for the status message: as many as it has, within MESSAGE_CHARS."""
    low, high = MESSAGE_CHARS
    return max(low, min(len(text) + 1, high))


def status_text(payload: dict) -> str:
    """Connection text for the status line, e.g. "renardo: starting"."""
    backend = payload.get("backend")
    if backend == "offline":
        return "offline · no sound"
    state = payload.get("state") or ("connected" if payload.get("connected") else "disconnected")
    return f"{backend}: {state}"


# the windows that can stay on top (settings ON_TOP): the App's attribute
# holding each, an object with `.window` or the Toplevel itself
ON_TOP_WINDOWS = {
    "keyboard": "keyboard_window",
    "looper": "looper_window",
    "sample": "sample_window",
    "beat": "beat_window",
    "piano": "piano_window",
    "fifths": "fifths_window",
    "record": "record_window",
    "bounce": "bounce_window",
    "browser": "browser",
    "osc": "osc_window",
    "views": "_views_win",
}


FREE_LETTERS = "xyz"  # Ctrl+Alt with these does nothing (see _panel_keys)


class App(
    SessionPart,
    PanelPart,
    LauncherPart,
    PlayerViewPart,
    MixerViewPart,
    FixedViewPart,
    LooperPart,
    BouncePart,
    ArpPart,
    SampleEditorPart,
    BeatEditorPart,
    PianoRollPart,
    FifthsPart,
    AuditionPart,
    CommandsPart,
    FilesPart,
    PalettesPart,
    StagePart,
):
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
        self.macro_dir = self.config_dir / "macros"
        self.settings = library.load_settings(self.config_dir)
        self.theme_name = tk.StringVar(value=theme or self.settings.get("theme") or themes.DEFAULT)
        self._theme_rejected: list[str] = []
        self._save_job: str | None = None
        self.theme = themes.load(self.theme_name.get(), self.theme_dir, self._theme_rejected)
        themes.set_scale(root, self.settings.get("ui_size", 100))
        self.browser: Browser | None = None
        self.projection: Projection | None = None
        self.theme_maker = None  # Tools › Theme…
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
        self._conn_offline = False
        self._conn_text = ""
        self.font_size = documents.clamp_font(
            self.settings.get("editor_font_size") or documents.FONT_DEFAULT
        )
        self.keep_runtime = tk.BooleanVar(
            value=keep_runtime or bool(self.settings.get("keep_runtime", False))
        )
        self.tabs: list[EditorTab] = []
        self.recorder = Recorder(self)
        self.detach_keyboard = tk.BooleanVar(value=True)  # see _keyboard_docked
        self.settings_dialog = self.projection_dialog = self.about_dialog = None
        self.setup_dialog = None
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
        self._players_sent: dict | None = None  # last player list sent to members
        self.show_console = tk.BooleanVar(value=bool(self.settings.get("console", True)))
        # the cards at players and comments (visuals_view): on, where, what, how
        self.relief = Relief()  # pauses them while the sound is at its limit
        self._paused_visuals: frozenset[str] = frozenset()
        self.visuals = tk.BooleanVar(value=bool(self.settings.get("visuals", True)))
        self.visuals_at, self.visuals_show, self.visuals_move = (
            tk.StringVar(value=str(self.settings.get(f"visuals_{key}") or default))
            for key, default in (("at", "comments"), ("show", "punchcard"), ("move", "line"))
        )
        # the players' buttons left of the line numbers (View menu)
        self.show_player_strip = tk.BooleanVar(value=bool(self.settings.get("player_strip", True)))
        self.show_toolbar = tk.BooleanVar(value=not self.settings.get("toolbar_off", False))
        # the status row's ▸ at the right: the right dock folded away (console, OSC)
        self.right_folded = bool(self.settings.get("right_folded", False))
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
        self._run_id = 0
        # blocks that wait for the bar: mark -> (tab, the backend's run id, players)
        self._waiting: dict[str, tuple] = {}
        self._lights_sent: dict = {}  # device name -> the grid it was sent last
        self._info_shown = False
        self.palette: Palette | None = None
        self.player_states: dict[str, dict] = {}
        self.muted_names: set[str] = set()  # muted players that do not play
        self.piece = piece_time.PieceTime(time.monotonic)  # bars and minutes, status line
        self._log_recent: collections.deque = collections.deque(maxlen=400)  # (serial, line)
        self.cued_names: set[str] = set()  # cued: players, "@keyboard", "@input"
        self.bindings: dict[str, int] = {}
        self._system: dict | None = None
        self._server: dict | None = None
        self._learning: EditorTab | str | None = None  # a tab's number, or "master"
        self.monitor = Monitor(self.post, lambda: self.backend.pid) if monitor else None
        self._closed = False
        self._load_presets()
        self._build()
        self._report_theme(self._theme_rejected)
        self._recover_untitled()
        if not self.tabs:
            self.new_file()
        self.root.after_idle(self.restore_views)  # the view of last time, folded or not
        self.root.after(DRAIN_MS, self._drain)
        self.root.after(HOVER_MS, self._hover_tick)
        self.root.after(LAUNCH_TICK_MS, self._launcher_tick)
        self.root.after(SEQUENCE_TICK_MS, self._sequence_tick)
        self.root.after(LAUNCH_TICK_MS, self._mixer_tick)  # the shared mixer's columns
        self.root.bind_all("<Motion>", self._mouse_moved, add="+")
        self.root.bind("<Leave>", self._mouse_left, add="+")
        self.root.after(documents.AUTOSAVE_SECONDS * 1000, self._autosave)
        self.backend.configure(self.settings.get(self.backend.name) or {})
        self.backend.tables = self._synth_tables
        self.backend.start()
        if self.backend.name == "renardo" and self.settings.get("setup_check", True):
            self._check_setup_soon()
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
                    self.log(f"caw: {name}: {exc!r}")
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
            self.piece.tick(payload)
            if self.link is not None and self.link.is_host:
                self.link.send({"t": "clock", "clock": payload, "piece": self.piece.now()})
            if not self._guest():  # a guest shows the host's clock
                self.show_clock_heard(payload, piece_time.text(self.piece.now()))
            self._clock_state = payload
            self._clock_at = time.monotonic()  # the beat in between: from here on (_beat_now)
            if self.keyboard_window is not None:
                self.keyboard_window.show_scale(payload)
            if self.fifths_window is not None:
                self.fifths_window.show_scale(payload)
        elif name == "status":
            self._conn_text = status_text(payload)
            if not self._guest():
                self.status_conn.set(self._conn_text)
            offline = payload.get("backend") == "offline"
            good = bool(payload.get("connected") or offline)
            self._conn_good, self._conn_offline = good, offline
            if self._guest():
                return  # the host has the sound; the own runtime is not shown
            self.conn_label.configure(fg=self.theme[self._conn_colour()])
            if offline and not self._said_offline:
                self._said_offline = True
                self.log("caw: offline, no sound (start without --offline to play with Renardo)\n")
            if good and payload.get("connected"):
                self._mix_sent = None  # its strips: told anew
                self.master_restore()  # a new runtime: the master's control again
            if good:
                self.run_setups()  # files opened before the engine was there
            if not good:
                self.status_clock.set("")
                self.status_piece.set("")
                self.piece.reset()
                self._server = None
                self.player_states = {}
                self.phases = {}  # a new runtime counts from beat 0 again
                self._metronome(False)  # a new runtime: its metronome is off
                self.mix_lost()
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
        elif name == "synth_loaded":  # the synth folder, at each engine start
            self.log(f"caw: synth {payload.get('message', '')}")
        elif name == "table_loaded":  # the DX7 voices
            if payload.get("ok"):
                self.log(f"caw: jc_fmsyn voices: {payload.get('message', '')}")
            else:
                self.log(f"caw: jc_fmsyn voices not loaded: {payload.get('message', '')}")
        elif name == "log":
            self.log(payload.get("text", ""))
        elif name == "stale":  # Renardo runs the agent's code of before a change
            self.say("agent code changed: Run > Restart engine", error=True)
        elif name == "synths":
            self._set_synths(payload.get("synths") or [])
        elif name == "controller":
            self._controller_event(payload)
        elif name == "players":
            self.player_states = {p["name"]: p for p in payload.get("players") or []}
            self._own_muted = set(payload.get("muted") or [])  # muted, not playing
            self.piece.players(self.player_states, self._own_muted)
            self._own_cued = set(payload.get("cued") or [])  # players, @keyboard, @input
            self.session_names()
            self.show_cued()
            self.player_view_follow()
            self.mixer_players_changed()
            self._players_changed()
        elif name == "notes":
            items = self.session_notes(payload)
            if items:
                latency = float(payload.get("latency") or 0)
                self.notes_coming(items, latency)
                self.root.after(int(latency * 1000), lambda: self._notes(items))
        elif name == "server":
            self._server = payload
            self.relief.server(payload, time.monotonic())
            self._relieve()
            self._show_load()
        elif name == "spectrum":
            self.picture_event(name, payload.get("spectra") or {})
        elif name == "scope":
            self.picture_event(name, payload.get("waves") or {})
        elif name == "levels":
            if self.link is not None and self.link.is_host and self.members:
                self.link.send({"t": "levels", "levels": payload.get("levels") or {}})
            if not self._guest():  # a guest's meters show the host's
                self.levels_event(payload.get("levels") or {})
        elif name == "monitor":
            self._system = payload
            self.relief.system(payload, time.monotonic())
            self._relieve()
            self._show_load()
        elif name == "osc":
            self._osc_lines.extend(format_payload(payload))
            self.osc_serial += 1
            for view in (self.osc_window, self.osc_dock):
                if view is not None:
                    view.add(payload)
        elif name == "recorded":
            self._recorded(payload)
        elif name == "loop_record":
            self.loop_event(payload)
        elif name == "bounce":
            self.bounce_event(payload)
        elif name == "launch":
            self._launch_event(payload)
        elif name == "after":
            self.after_event(payload)
        elif name == "mixer" and self.session_mixer(payload):
            self.mixer_bound(payload.get("bound") or {})
            self.show_mixer(payload.get("columns") or [], payload.get("master"))
            self._strips_of(payload.get("columns") or [])
        elif name == "instrument":
            self.device_mode_heard(payload)
            if payload.get("mode") == "controls":
                self.device_fixed(payload)
            else:
                self.device_instrument(payload)
        elif name == "nav" and payload.get("action") == "record":
            self.toggle_recording()  # a device's REC: the keyboard, as its space bar
        elif name == "nav" and payload.get("action") == "loop":
            self.toggle_loop_record()  # … the looper, as Shift+F11
        elif name == "nav":
            self.device_mode_heard(payload)
            self.device_nav(payload)
        elif name == "midi_heard":
            dialog = self.settings_dialog
            if dialog is not None and dialog.window.winfo_exists():
                dialog.midi_heard(payload)
        elif name == "pickup":
            self.device_mode_heard(payload)
            view = {"mixer": self.mixer_view, "controls": self.fixed_view}.get(
                str(payload.get("mode")), self.player_view
            )
            if view is not None:
                view.pickup(str(payload.get("control")), int(payload.get("slot") or 0))
        elif name == "keyboard":
            self._keyboard_state = payload if payload.get("present") else None
            self.status_keys.set(keys_text(self._keyboard_state))
            if self.keyboard_window is not None and self._keyboard_state is not None:
                self.keyboard_window.show_state(self._keyboard_state)
            self.piano_keyboard(self._keyboard_state)
            self._keyboard_placed()

    # --- UI ---------------------------------------------------------------------

    def _build(self) -> None:
        theme, root = self.theme, self.root
        hold_default_fonts(root)
        root.title("JamCoder")
        root.geometry(SIZE)
        root.configure(bg=theme["bg"])
        ui_font = (UI_FONT_FAMILY, UI_FONT_SIZE)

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
            bordercolor=blend(theme["panel"], theme["fg"], 0.18),
            lightcolor=blend(theme["panel"], theme["fg"], 0.3),
            darkcolor=theme["panel"],
        )
        hover = blend(theme["panel"], theme["fg"], 0.12)  # under the mouse: grab me
        style.map("Sash", background=[("active", hover)])
        style.map("TPanedwindow", background=[("active", hover)])
        thumb = themes.blend(theme["scroll"], theme["gutter"], 0.5)  # seen at a glance
        scroll = {
            "background": thumb,
            "troughcolor": theme["bg"],
            "bordercolor": theme["bg"],
            "lightcolor": thumb,
            "darkcolor": thumb,
            "arrowcolor": theme["muted"],
            "gripcount": 0,
            "borderwidth": 0,
        }
        # thin and without arrows (the arrows were the most Tk thing on screen);
        # clam makes a bar as thick as its arrows would be
        for orient, sticky in (("Vertical", "ns"), ("Horizontal", "ew")):
            style.layout(f"{orient}.TScrollbar", [(f"{orient}.Scrollbar.trough", {
                "sticky": sticky,
                "children": [(f"{orient}.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})],
            })])  # fmt: skip
            style.configure(f"{orient}.TScrollbar", **scroll, arrowsize=themes.px(SCROLL_PX))
        themes.apply_widgets(style, theme, ui_font)
        self._rounded = rounded.install(style, root, theme)  # kept: Tk drops unheld pictures
        themes.combobox_colours(root, theme, ui_font)
        style.map("Vertical.TScrollbar", background=[("active", theme["gutter"])])
        style.map("Horizontal.TScrollbar", background=[("active", theme["gutter"])])

        self._build_menu()

        # a row of its own under the menu: the tab list at the left; the load as
        # thin bars, stop, replay and panic at the right. Not beside the tabs: with
        # many documents in a small window it would cover them
        self.toolbar = toolbar = tk.Frame(root, bg=theme["panel"])
        toolbar.pack(side=tk.TOP, fill=tk.X)
        # a hairline under the toolbar and over the status bar: the parts
        # stay apart without a frame
        tk.Frame(root, bg=themes.edge(theme), height=1).pack(side=tk.TOP, fill=tk.X)
        tabs = tk.Label(toolbar, text="☰ tabs", bg=theme["panel"], fg=theme["fg"],
                        font=ui_font, padx=6, cursor="hand2")  # fmt: skip
        tabs.pack(side=tk.LEFT, padx=(6, 0), pady=3)
        tabs.bind("<Button-1>", lambda e: self.tab_list())
        hover_ring(tabs, theme)
        Tooltip(tabs, lambda: "every open document · Ctrl+Shift+A", theme, ui_font)
        self.tab_list_button = tabs
        panic = tk.Label(
            toolbar,
            text="panic",
            bg=theme["error_bg"],
            fg=theme["error"],
            font=ui_font,
            padx=8,
            cursor="hand2",
        )
        panic.pack(side=tk.RIGHT, padx=(6, 14), pady=1)
        panic.bind("<Button-1>", lambda e: self.panic())
        self.panic_button = panic
        # the toolbar: tools after the tab list, actions beside panic (toolbar.py)
        # packed first, so a narrow window cuts the tools, never stop and panic
        actions = tk.Frame(toolbar, bg=theme["panel"])
        actions.pack(side=tk.RIGHT, padx=(0, 2))
        tools = tk.Frame(toolbar, bg=theme["panel"])
        tools.pack(side=tk.LEFT, padx=(2, 0))
        self.tools_row = Toolbar(tools, actions, theme, ui_font, self.settings,
                                 self._toolbar_commands)  # fmt: skip
        self.tools_row.on_hide = self.set_toolbar
        self._mark_visuals()
        self.tools_row.mark("metronome", ON if self.metronome_on else None)
        toolbar.bind("<Button-3>", self.tools_row.menu)
        self.status_load = tk.StringVar(value="")  # the whole load as text, a tooltip
        self.meters = {}
        for name in ("SC", "RAM", "CPU"):  # right-aligned: from the right edge
            meter = Meter(toolbar, name, theme, ui_font)
            meter.pack(side=tk.RIGHT, padx=(14, 0))
            says = self.status_load.get
            if name == "CPU":
                says = lambda: cpu_shares(self._system)  # noqa: E731
            Tooltip(meter, says, theme, ui_font)
            self.meters[name] = meter
        self.load_labels = [m.label for m in self.meters.values()]
        toolbar.bind("<Configure>", lambda e: self._fit_meters(e.width))
        for row in (tools, actions):  # buttons added or taken away: the meters again
            row.bind("<Configure>", lambda e: self._fit_meters(toolbar.winfo_width()), add=True)

        # the status bar: one line. At the left recording, MIDI and the
        # keyboard; at the right the message, the clock, session and connection
        self.bar = bar = tk.Frame(root, bg=theme["panel"])
        bar.pack(side=tk.BOTTOM, fill=tk.X)
        tk.Frame(root, bg=themes.edge(theme), height=1).pack(side=tk.BOTTOM, fill=tk.X)
        self.status_msg = tk.StringVar(value="ready")
        self._said_offline = getattr(self, "_said_offline", False)
        self.status_clock = tk.StringVar(value="")
        self.status_piece = tk.StringVar(value="")
        self.status_conn = tk.StringVar(value="")
        self.status_session = tk.StringVar(value="")

        def label(var: tk.StringVar, side: str, fg: str = "muted", **pack) -> tk.Label:
            found = tk.Label(
                bar, textvariable=var, bg=theme["panel"], fg=theme[fg], font=ui_font,
                padx=0, pady=0, borderwidth=0, highlightthickness=0,
            )  # fmt: skip
            found.pack(side=side, pady=STATUS_PADY, **pack)
            return found

        self.conn_label = label(self.status_conn, tk.RIGHT, padx=(12, 18))
        session_label = tk.Label(
            bar, textvariable=self.status_session, bg=theme["panel"], fg=theme["knob"],
            font=ui_font, padx=0, pady=0, borderwidth=0, highlightthickness=0,
        )  # fmt: skip

        def show_session(*_args) -> None:  # empty, it would still take room
            if self.status_session.get():
                session_label.pack(side=tk.RIGHT, padx=(12, 0), after=self.conn_label)
            else:
                session_label.pack_forget()

        self.status_session.trace_add("write", show_session)
        show_session()
        Tooltip(label(self.status_piece, tk.RIGHT, padx=(12, 0)), piece_time.TIP, theme, ui_font)
        clock_label = label(self.status_clock, tk.RIGHT, padx=(12, 0))
        self.status_after = tk.StringVar(value="")  # while after() counts: "d1 2/4 → drop"
        after_label = tk.Label(
            bar, textvariable=self.status_after, bg=theme["panel"], fg=theme["knob"],
            font=ui_font, padx=0, pady=0, borderwidth=0, highlightthickness=0,
        )  # fmt: skip
        Tooltip(after_label, lambda: "after(): runs counted → what starts next", theme, ui_font)

        def show_after(*_args) -> None:
            if self.status_after.get():
                after_label.pack(side=tk.RIGHT, padx=(12, 0), pady=STATUS_PADY, after=clock_label)
            else:
                after_label.pack_forget()

        self.status_after.trace_add("write", show_after)
        # an Entry so the text can be copied; as wide as its text, up to a limit
        self.msg_label = tk.Entry(
            bar,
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
        self.msg_label.pack(side=tk.RIGHT, pady=STATUS_PADY)
        self.status_msg.trace_add(
            "write",
            lambda *a: self.msg_label.configure(width=message_width(self.status_msg.get())),
        )
        self._copy_menu(self.msg_label, self.status_msg.get)
        self.status_rec = tk.StringVar(value="")
        # while recording: a stop button at the far left, red like panic; else nothing
        self.rec_button = tk.Label(
            bar, textvariable=self.status_rec, bg=theme["panel"], fg=theme["error"],
            font=(UI_FONT_FAMILY, UI_FONT_SIZE, "bold"), padx=0, cursor="hand2",
        )  # fmt: skip
        self.rec_button.pack(side=tk.LEFT, padx=(6, 0), pady=2)
        self.rec_button.bind("<Button-1>", lambda e: self.recorder.stop())
        self.recorder.show()  # after a theme change: still there if a recording runs
        self.status_midi = tk.StringVar(value="")
        self.status_keys = tk.StringVar(value=keys_text(self._keyboard_state))
        self.midi_label = label(self.status_midi, tk.LEFT, padx=(12, 0))
        keys_label = label(self.status_keys, tk.LEFT, fg="muted", padx=(12, 0))
        for found in (self.midi_label, keys_label):  # too narrow: cut at the end, not both
            found.configure(anchor="w")
        self.midi_label.configure(cursor="hand2")
        self.midi_label.bind("<Button-1>", lambda e: self.show_settings())
        keys_label.configure(cursor="hand2")
        keys_label.bind("<Button-1>", lambda e: self.show_keyboard())
        self._show_midi()
        self._show_load()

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
        # in the middle of each side, as the views' arrow at the bottom: the
        # players' buttons at the left edge, the right dock beside its handle
        self.fold_arrows = {}
        for edge, command in (("left", self.fold_strip), ("right", self.fold_right)):
            arrow = tk.Label(root, bg=theme["panel"], fg=theme["fg"], font=FOLD_FONT,
                             padx=1, pady=6, cursor="hand2")  # fmt: skip
            arrow.bind("<Button-1>", lambda e, c=command: c())
            Tooltip(arrow, lambda e=edge: self._fold_tip(e), theme, ui_font)
            self.fold_arrows[edge] = arrow
        split.bind("<Configure>", lambda e: self._place_fold_arrows(), add=True)
        self.docks["right"].bind("<Configure>", lambda e: self._place_fold_arrows(), add=True)
        self._show_fold_arrows()
        self.osc_dock = None
        self._build_console()
        self._place_osc()
        for paned in (pane, split, *self.docks.values()):
            paned.bind("<ButtonRelease-1>", lambda e: self._remember_size(), add=True)
            paned.bind("<Motion>", sash_hover, add=True)
            paned.bind("<Leave>", lambda e: e.widget.state(["!active"]), add=True)
        for sequence, command in self._panel_keys():
            root.bind(sequence, breaking(command))

    def _build_console(self) -> None:
        """The log, as a child of the pane it is docked in (right or bottom)."""
        theme = self.theme
        self.log_frame = log_frame = ttk.Frame(self._console_pane())
        bar = ttk.Frame(log_frame, style="Panel.TFrame", padding=(8, 4))  # says what this is
        bar.pack(side=tk.TOP, fill=tk.X)
        # as the views' heads: the title bold, a small flat button
        tk.Label(bar, text="Console", font=HEAD_FONT, bg=theme["panel"], fg=theme["fg"]).pack(
            side=tk.LEFT
        )
        clear = tk.Label(bar, text="clear", font=VALUE_FONT, bg=theme["bg"], fg=theme["fg"],
                         padx=4, cursor="hand2")  # fmt: skip
        clear.pack(side=tk.RIGHT)
        clear.bind("<Button-1>", lambda e: self.clear_log())
        Tooltip(clear, "View › Clear console", theme, VALUE_FONT)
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
        # while empty: what it is for, in grey, not in the text
        self.log_hint = tk.Label(
            self.logbox, text=LOG_HINT, bg=theme["panel"], fg=theme["gutter"],
            font=(FONT_FAMILY, UI_FONT_SIZE), padx=0, pady=0,
        )  # fmt: skip
        self._log_hint()
        # read-only, but it takes the focus so that Ctrl+C and Ctrl+A work
        self.logbox.bind("<Button-1>", lambda e: self.logbox.focus_set(), add=True)
        self.logbox.bind("<Control-a>", breaking(self._select_log))
        for sequence, command in self._panel_keys():
            self.logbox.bind(sequence, breaking(command))
        self._copy_menu(self.logbox, lambda: self.logbox.get("1.0", "end-1c"))
        log_scroll = ttk.Scrollbar(log_frame, orient=tk.VERTICAL, command=self.logbox.yview)
        self._log_at_end = True  # it showed its last line: a smaller console keeps it

        def scrolled(first: str, last: str) -> None:
            log_scroll.set(first, last)
            if self.logbox.winfo_height() > 1:
                self._log_at_end = float(last) >= 0.999

        def resized(_event) -> None:
            if self._log_at_end:
                self.logbox.see("end")

        self.logbox.configure(yscrollcommand=scrolled)
        self.logbox.bind("<Configure>", resized, add=True)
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
            font=(UI_FONT_FAMILY, UI_FONT_SIZE),
        )
        menu.add_command(label="Copy", command=lambda: widget.event_generate("<<Copy>>"))
        menu.add_command(label="Copy all", command=lambda: self.copy(everything()))
        widget.bind("<Button-3>", lambda e: menu_guard.popup(menu, e.x_root, e.y_root))

    def copy(self, text: str) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(text)

    def log_text(self) -> str:
        """All of the log (the projection shows its end)."""
        return self.logbox.get("1.0", "end-1c")

    def log(self, text: str) -> None:
        self.log_serial += 1
        self._log_recent.extend((self.log_serial, line) for line in text.split("\n"))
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
        self._log_hint()

    def _log_hint(self) -> None:
        if self.logbox.compare("end-1c", "==", "1.0"):
            self.log_hint.place(x=8, y=4)
        else:
            self.log_hint.place_forget()

    def clear_log(self) -> None:
        self.log_serial += 1
        self.logbox.configure(state="normal")
        self.logbox.delete("1.0", "end")
        self.logbox.configure(state="disabled")
        self._log_hint()

    def say(self, text: str, error: bool = False) -> None:
        self._info_shown = False
        self.status_msg.set(text)
        self.msg_label.configure(fg=self.theme["error"] if error else self.theme["muted"])

    def _failed(self, what: str, exc: OSError) -> None:
        """Status line after a file operation went wrong, e.g. "cannot save: …"."""
        self.say(f"{what}: {exc.strerror or exc}", error=True)

    def fold_strip(self) -> None:
        """The status row's left arrow: the players' buttons in the margin off or on."""
        self.show_player_strip.set(not self.show_player_strip.get())
        self._player_strip_toggled()

    def fold_right(self, fold: bool | None = None) -> None:
        """The status row's right arrow: the right dock (console, OSC) away or back."""
        self.right_folded = (not self.right_folded) if fold is None else fold
        self.settings["right_folded"] = self.right_folded
        self._place_docks()
        self._show_fold_arrows()
        self._save_settings()

    def _fold_tip(self, edge: str) -> str:
        if edge == "left":
            return "player buttons" if not self.show_player_strip.get() else "fold player buttons"
        return "show side panels" if self.right_folded else "fold side panels"

    def _show_fold_arrows(self) -> None:
        arrows = getattr(self, "fold_arrows", {})
        if "left" in arrows:
            arrows["left"].configure(text="◂" if self.show_player_strip.get() else "▸")
        if "right" in arrows:
            arrows["right"].configure(text="◂" if self.right_folded else "▸")
        self._place_fold_arrows()

    def _place_fold_arrows(self) -> None:
        """Left: between the players' buttons and the line numbers (at the
        editor's left edge while they are away); right: just right of the handle of
        the right dock, or, folded, at the editor's right edge (by its scrollbar)."""
        arrows, split = getattr(self, "fold_arrows", {}), getattr(self, "split", None)
        if not arrows or split is None or self._closed:
            return
        tab, strip = self.tab, 0
        if tab is not None and tab.winfo_ismapped():
            strip = max(0, tab._sized_strip)
            edge = tab.gutter.winfo_rootx() - split.winfo_rootx() + strip
        if strip:  # just right of the strip, before the numbers: clear of its B
            arrows["left"].place(in_=split, x=edge + 2, rely=0.5, anchor="w")
        else:
            arrows["left"].place(in_=split, x=0, rely=0.5, anchor="w")
        dock = self.docks["right"]
        if str(dock) in split.panes() and dock.winfo_ismapped():
            arrows["right"].place(in_=split, relx=0.0, x=dock.winfo_x(), rely=0.5, anchor="w")
        else:
            arrows["right"].place(in_=split, relx=1.0, x=-SCROLL_W, rely=0.5, anchor="e")
        for arrow in arrows.values():
            arrow.lift()

    def _player_strip_toggled(self) -> None:
        """View > Player switches in the margin: ○ S B M left of the line numbers, every tab."""
        shown = self.show_player_strip.get()
        for tab in self.tabs:
            tab.set_gutter(strip=shown)
        self.settings["player_strip"] = shown
        self._show_fold_arrows()
        self._save_settings()

    def toggle_visuals(self) -> None:
        """Ctrl+Alt+U: the cards that show what the players play, all on or off."""
        self.visuals.set(not self.visuals.get())
        self.visuals_changed()
        text = f"visuals {'on' if self.visuals.get() else 'off'}"
        tab = self.tab
        if self.visuals.get() and tab is not None and not tab.cards.pictures:
            text += " · # [punchcard p1] places one"
        self.say(text)

    def visuals_changed(self) -> None:
        """View > Visuals: on or off, where, what, and what moves; every tab."""
        self.settings["visuals"] = self.visuals.get()
        self.settings["visuals_at"] = self.visuals_at.get()
        self.settings["visuals_show"] = self.visuals_show.get()
        self.settings["visuals_move"] = self.visuals_move.get()
        for tab in self.tabs:
            self.configure_visuals(tab)
        self._mark_visuals()
        self._save_settings()

    def _mark_visuals(self) -> None:
        """The toolbar's button: lit while they are on, amber while they pause."""
        colour = None
        if self.visuals.get():
            colour = "warn" if self.relief.paused else ON
        self.tools_row.mark("visuals", colour, self.relief.reason if colour else "")

    def _relieve(self) -> None:
        """The sound comes first: visuals pause while it is at its limit."""
        paused = self.relief.paused
        if paused == self._paused_visuals:
            return
        changed, self._paused_visuals = paused ^ self._paused_visuals, paused
        for tab in self.tabs:
            tab.cards.pause(paused)
        self._mark_visuals()
        if self.tab is not None and any(p.kind in changed for p in self.tab.cards.pictures):
            self.say(self.relief.reason or "visuals back")

    def configure_visuals(self, tab: EditorTab) -> None:
        tab.cards.configure(
            self.visuals.get(),
            self.visuals_at.get(),
            self.visuals_show.get(),
            self.visuals_move.get(),
        )
        tab.cards.pause(self.relief.paused)

    def tempo(self) -> float:
        return float(self._clock_state.get("bpm") or 120)

    def loop_file(self, name: str, on_done: Callable[[str], None]) -> None:
        self.backend.find_sample(name, on_done)

    def toggle_fullscreen(self) -> None:
        """F11: the main window over the whole screen, for the stage."""
        self.fullscreen = not getattr(self, "fullscreen", False)
        self.root.attributes("-fullscreen", self.fullscreen)

    def _panel_keys(self) -> list[tuple[str, Callable]]:
        """F4, Shift+F4, F6 to F9, Shift+F6, Shift+F7, Shift+F9, F11 and Shift+F11 work everywhere:
        window, editor, log and the views (Caps Lock or not: keys.caps_safe)."""
        found = [
            ("<F4>", self.toggle_console),
            ("<Shift-F4>", self.toggle_osc),
            ("<F6>", lambda: self.toggle_view("mixer")),
            ("<F7>", lambda: self.toggle_view("player")),
            ("<Shift-F7>", lambda: self.toggle_view("controls")),
            ("<F8>", lambda: self.toggle_view("launcher")),
            ("<Control-F8>", lambda: self.toggle_view("sequence")),
            ("<Control-Shift-F8>", self.toggle_sequence),
            ("<Shift-F6>", self.switch_control_view),
            ("<F9>", self.toggle_keyboard),
            ("<Shift-F9>", lambda: self.step_live_synth(1)),
            ("<Control-Shift-F9>", lambda: self.step_live_synth(-1)),
            ("<Alt-F9>", self.toggle_arp),
            ("<Alt-Shift-F9>", self.arp_to_code),
            ("<F11>", self.toggle_fullscreen),
            ("<Shift-F11>", self.toggle_loop_record),  # else <F11> takes it, Shift or not
            ("<Shift-F8>", self.open_sample_editor),
            ("<Control-R>", self.restart_key),
            ("<F5>", self.projection_key),  # closing wants a second press
            # the sound stops from every window (the piano roll's too)
            ("<Control-period>", self.stop_all),
            *((key, self.panic) for key in PANIC_KEYS),
            # KDE has Ctrl+F10 (all windows): Ctrl+Shift+F10, beside F10's player keys
            ("<Control-Shift-F10>", self.restart_players),
            ("<F12>", self.toggle_metronome),
        ] + [
            # a free Ctrl+Alt letter falls back to Ctrl+letter in Tk (W closed
            # the tab, X cut): it does nothing
            (f"<Control-Alt-{key}>", lambda: None) for key in FREE_LETTERS
        ] + [
            (f"<Control-Alt-{key}>", command) for key, command in self._letter_keys()
        ] + [
            (f"<Control-Key-{n}>", lambda n=n: self.select_tab(n)) for n in range(1, 10)
        ] + [
            (f"<Alt-Key-{n % 10}>", lambda n=n: self.launch(n)) for n in range(1, 11)
        ]  # fmt: skip
        found += self._global_menu_keys()
        return [(each, command) for sequence, command in found for each in caps_safe(sequence)]

    def _global_menu_keys(self) -> list[tuple[str, Callable]]:
        """The keys of the menu entries that are not about the text at the
        cursor (save, commands, browser …): they work in every window too."""

        def walk(entries: list):
            for entry in entries:
                if entry is None:
                    continue
                if len(entry) == 2:  # a submenu
                    yield from walk(entry[1])
                elif entry[0] in GLOBAL_LABELS:
                    yield from ((sequence, entry[3]) for sequence in entry[2])

        return [key for _title, entries in self._commands() for key in walk(entries)]

    def window_keys(self, *widgets: tk.Misc) -> None:
        """The keys that work everywhere (`_panel_keys`), on a window of its own."""
        for widget in widgets:
            for sequence, command in self._panel_keys():
                widget.bind(sequence, breaking(command))

    def _letter_keys(self) -> list[tuple[str, Callable]]:
        """Ctrl+Alt and a telling letter, beside the F keys (as in Ableton);
        not L, T, Del or Esc: the desktop has them."""
        return [
            ("m", lambda: self.toggle_view("mixer")),
            ("p", lambda: self.toggle_view("player")),
            ("c", lambda: self.toggle_view("controls")),
            ("g", lambda: self.toggle_view("launcher")),  # the grid
            ("v", self.toggle_views),
            ("b", self.show_browser),
            ("k", self.toggle_keyboard),
            ("o", self.toggle_loop_record),
            ("r", self.toggle_record_window),
            ("j", self.toggle_console),
            ("d", self.open_beat_editor),  # drums
            ("i", self.open_piano_roll),  # instrument
            ("u", self.toggle_visuals),
            ("a", lambda: self.toggle_view("sequence")),  # arrangement
            ("f", self.open_fifths),  # the circle of fifths
            ("q", self.open_fifths),  # Quintenzirkel, as it was
            ("w", self.open_sample_editor),  # the waveform
            ("h", self.try_synths),  # hear other sounds on the line
        ]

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

    # --- players, notes, live values (called by the tabs) ---------------------------

    def _strips_of(self, columns: list) -> None:
        """The editor's gutter shows the mixer strip each player is in."""
        bindings = {}
        for column in columns:
            for player in column.get("players") or []:
                bindings.setdefault(str(player), int(column.get("strip") or 0))
        if bindings != self.bindings:  # most mixer events only move a value
            self.bindings = bindings
            self._players_changed()

    def _players_changed(self) -> None:
        for tab in self.tabs:
            tab.set_players(self._states(tab), self.bindings)
        if self.link is not None and self.link.is_host:  # members show the host's players
            message = self.players_message()
            if message != self._players_sent:
                self._players_sent = message
                self.link.send(message)

    def notes_coming(self, items: list[dict], latency: float) -> None:
        """Notes that will sound in `latency` seconds."""
        if self.tab is not None and not self._closed:
            self.tab.cards.coming(items, self.tempo(), latency)

    def _notes(self, items: list[dict]) -> None:
        tab = self.tab
        if self._closed:
            return
        if tab is not None:
            tab.show_notes(items)
        self.beat_notes(items)
        self.piano_notes(items)

    def _conn_colour(self) -> str:
        """Green means sound: a guest has the host's, offline is fine but silent."""
        if self._guest():
            return "ok"
        if self._conn_offline:
            return "muted"
        return "ok" if self._conn_good else "warn"

    def _fit_meters(self, width: int) -> None:
        """The load meters the toolbar has room for: in a narrow window CPU
        goes first, then RAM (half a meter says nothing)."""
        shown = list(self.meters.values())
        others = [w for w in self.toolbar.pack_slaves() if w not in shown]
        room = width - sum(w.winfo_reqwidth() + 14 for w in others)
        for meter in shown:
            meter.pack_forget()
        for meter in shown:
            room -= meter.winfo_reqwidth() + 14
            if room < 0:
                break
            meter.pack(side=tk.RIGHT, padx=(14, 0))

    def _show_load(self) -> None:
        text, _overload = monitor_text(self._system, self._server)
        self.status_load.set(text)
        for name, percent, warn in meters(self._system, self._server):
            self.meters[name].show(percent, warn)

    def tab_failed(self, tab: EditorTab, text: str) -> None:
        self.log(f"caw: {tab.document.title}: {text}")

    def tab_player(self, tab: EditorTab, player: PlayerLine, letter: str) -> None:
        """S: stop / start now. R: stop / start at the bar. M: mute. solo: solo."""
        running = player.name in self._states(tab)
        if letter == "M":
            action = "mute"
        elif letter == "solo":
            action = "solo"
        elif running:
            action = "stop" if letter == "S" else "stop_at_bar"
        elif letter in ("S", "R") and self.cancel_waiting(tab, {player.name}):
            self.say(f"{player.name}: start cancelled")  # it waited for the bar
            return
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

    # --- synths of one's own (.scd) -----------------------------------------------------

    def load_synth(self, tab: EditorTab) -> None:
        """The SynthDef of a .scd tab, loaded: `p1 >> name()` plays it."""
        if self.not_as_guest("loading synths"):
            return
        from .backends.supercollider.language import sclang_error

        path = tab.document.path
        if path is None:
            self.say("save it as name.scd first", error=True)
            return
        last = int(tab.text.index("end-1c").split(".")[0])
        tab.lint_now()
        tab.clear_errors(1, last)
        if tab.problems:
            problem = tab.problems[0]
            tab.mark_error(problem.line)
            self.say(f"line {problem.line}: {problem.message}", error=True)
            return
        tab.flash(1, last)
        since, name = self.log_serial, path.stem

        def done(ok: bool, message: str) -> None:
            if ok:
                self.say(f"{message}: {name}() plays it")
                return
            lines = [line for serial, line in self._log_recent if serial > since]
            found = sclang_error(lines)
            if found is not None and tab in self.tabs:
                text, line, _col = found
                if line:
                    tab.mark_error(line)
                self.say(f"line {line}: {text}" if line else text, error=True)
            else:
                self.say(message, error=True)

        self.say(f"{name}: loading")
        self.backend.load_synth(name, tab.get_text(), done)

    # --- cueing: heard in the headphones first ----------------------------------------

    def run_cue(self) -> None:
        """The block at the cursor, its players cued: the hall does not hear them."""
        tab = self.tab
        if tab is None:
            return
        if self._guest():
            self.say("cue: the host's sound")
            return
        block = find_block(tab.get_text(), tab.cursor_line)
        if block is None:
            return
        tab.lint_now()
        names = sorted(
            {p.name for p in tab.current_players() if block.first_line <= p.line <= block.last_line}
        )
        if not names:
            self.say("no player to cue")
            return
        playing = [n for n in names if n in self._states(tab) and n not in self.cued_names]
        self.backend.cue(names, True)  # before the code: its first note is cued
        self._run_block(tab, block, "now")
        self.say(f"cue: {', '.join(names)}" + (" (at bar)" if playing else ""))

    def cue_key(self) -> None:
        """The player at the cursor: cue / main, at the next bar if it plays."""
        tab = self.tab
        player = tab.player_at_cursor() if tab is not None else None
        if player is None:
            self.say("no player in this line")
            return
        if self._guest():
            self.say("cue: the host's sound")
            return
        cued = player.name in self.cued_names
        self.backend.cue([player.name], not cued)
        when = " at bar" if player.name in self._states(tab) else ""
        self.say(f"{player.name}: {'main' if cued else 'cue'}{when}")

    def cue_source(self, name: str) -> None:
        """The keyboard ("@keyboard"), the looper's input ("@input") or the
        previews ("@preview"): cue / main."""
        cued = name in self.cued_names
        self.backend.cue([name], not cued)
        self.say(f"{name.lstrip('@')}: {'main' if cued else 'cue'}")

    def _cue_keyboard(self) -> None:
        self.cue_source("@keyboard")

    def _cue_input(self) -> None:
        self.cue_source("@input")

    def show_cued(self) -> None:
        """The cue switches of the keyboard and the looper, as the runtime says."""
        windows = (
            (self.keyboard_window, "@keyboard"),
            (self.looper_window, "@input"),
            (self.browser, "@preview"),
        )
        for window, name in windows:
            switch = getattr(window, "cue_switch", None)
            if switch is not None and getattr(window, "window", None) is not None:
                try:
                    switch.show(name in self.cued_names)
                except tk.TclError:  # closed meanwhile
                    pass

    def stop_cued(self) -> None:
        self.backend.cue_stop()
        self.say("cued players stopped")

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

    def _on_tab(self, method: str, *args) -> None:
        """A command for the editor of the current tab, if there is one."""
        if self.tab is not None:
            getattr(self.tab, method)(*args)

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

    def arguments_lines(self) -> None:
        tab = self.tab
        if tab is not None and not tab.arguments_lines():
            self.say("no call here: put the cursor in a player line")

    def midi_learn(self) -> None:
        """Ctrl+L on a number or behind a bare `=`, then move a knob or fader:
        that control is written there, with a range that fits the parameter."""
        if self.not_as_guest("MIDI learn"):
            return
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
        self.say("move a knob or fader, or press a pad (Esc cancels)")  # any device that learns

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

    def tab_learn(self, tab: EditorTab) -> bool:
        """`lpf=:knob`: MIDI learn behind the `=`, where a controller runs."""
        if self.not_as_guest("MIDI learn"):
            return True
        if tab is not self.tab or not self.backend.capabilities.controller:
            return False
        self.midi_learn()
        return True

    def tab_escape(self, tab: EditorTab) -> None:
        if self.sound_trial_key(tab, "Escape"):
            return
        if self._learning is tab or self._learning in ("master", "arp"):
            self._learning = None
            self.backend.controller_learn(None, self._controller_name or None)
            self.say("learn cancelled")

    # --- execution --------------------------------------------------------------

    def run(self, finder, quantize: str = "now") -> None:
        tab = self.tab
        if tab is None:
            return
        if tab.language.name == "supercollider":  # a .scd: the whole synth loads
            self.load_synth(tab)
            return
        tab.fold_here()  # a long line just typed folds first (autofold)
        block: Block | None = finder(tab.get_text(), tab.cursor_line)
        if block is not None:
            self._run_block(tab, block, quantize)

    def show_clock_heard(self, payload: dict, piece: str | None = None) -> None:
        """The beat in the status line when it is heard: the clock event comes
        `latency` ahead of the sound, as the notes do. Played on the "1" it
        shows, a recording's first note is then on its start, not early."""
        latency = payload.get("latency")
        delay = int(float(latency) * 1000) if isinstance(latency, (int, float)) else 0

        def show() -> None:
            self.status_clock.set(documents.clock_text(payload))
            if piece is not None:
                self.status_piece.set(piece)

        if delay > 0:
            self.root.after(min(delay, 2000), show)
        else:
            show()

    def _run_block(
        self, tab: EditorTab, block: Block, quantize: str = "now", flash=True, source=None
    ) -> None:
        """Run `block` of `tab`; `source`: the code that runs in its place
        (a scene's after with the scene's players), the block's own text
        stays in its history."""
        if tab.plain:
            self.say(f"{tab.document.name}: text, nothing runs")
            return
        if self.link is not None and (tab is self.session_tab or self._guest()):
            lines = {"first_line": block.first_line, "last_line": block.last_line}
            tab.flash(block.first_line, block.last_line, colour=collab.colour_for(self.link.id))
            flash = False
            if not self.link.is_host:  # the host has the sound: it runs the block
                tab.flush_local()  # what was typed last goes before it
                ids = [self._slider_id(tab, i) for i in tab.slider_ids(*lines.values())]
                code = (
                    self.backend.language.with_slider_ids(source or block.code, ids)
                    if ids
                    else (source or block.code)
                )
                private = tab is not self.session_tab  # the others do not have this text
                ref = self._run_away(tab, block, quantize) if private else 0
                self.link.send(
                    {"t": "exec", "code": code, "quantize": quantize, "private": private,
                     "ref": ref, **lines}
                )  # fmt: skip
                tab.history.add(block.code)
                self.say("sent to host")
                return
            self.link.send({"t": "flash", **lines})
        if quantize == "bar":
            self.say("next bar")
        elif flash:
            tab.flash(block.first_line, block.last_line)
            if self.projection is not None and tab is self.tab:
                self.projection.flash(block.first_line, block.last_line)
        tab.history.add(block.code)
        ids = tab.slider_ids(block.first_line, block.last_line)
        code = (
            self.backend.language.with_slider_ids(source or block.code, ids)
            if ids
            else (source or block.code)
        )
        self._play_block(
            tab, block, code, quantize,
            lambda mark, result: self._exec_done(tab, block, mark, quantize, result),
        )  # fmt: skip

    def _mark_run(self, tab: EditorTab, block: Block, quantize: str) -> str:
        """A block of `tab` is about to run: its players sound from here, its
        old errors go, and it waits for the bar if it is to. Returns the mark
        that knows where the block is when it has run."""
        self._run_id += 1
        mark = f"run{self._run_id}"
        tab.mark_block(mark, block.first_line)
        tab.note_started(block.first_line, block.last_line)  # its notes light up there
        tab.clear_errors(block.first_line, block.last_line)
        if quantize == "bar":
            tab.set_pending(block.first_line, block.last_line, True)
        self._note_clips(tab, block)
        return mark

    def _play_block(self, tab: EditorTab, block: Block, code: str, quantize: str, on_done) -> None:
        """Run a block of `tab` here, whoever asked for it (a guest, too)."""
        names = frozenset(
            p.name for p in tab.current_players() if block.first_line <= p.line <= block.last_line
        )
        if quantize == "bar" and names:  # a newer launch of a player replaces its waiting one
            self.cancel_waiting(tab, names)
        mark = self._mark_run(tab, block, quantize)
        self.piece.change()
        at = self._launch_at if quantize == "bar" else None  # an after's end
        run = self.backend.execute(
            code, block.first_line, quantize=quantize, on_done=lambda result: on_done(mark, result),
            **({"at": at} if at is not None else {}),
        )  # fmt: skip
        if quantize == "bar" and run is not None:
            self._waiting[mark] = (tab, run, names)
        self.send_run_marks()

    def cancel_waiting(self, tab: EditorTab, names) -> bool:
        """Blocks of these players that still wait for the bar do not run:
        a stop pressed before the bar. True if there was one."""
        if self._guest():  # they wait at the host
            waiting = set(names) & self.host_waiting if tab is self.session_tab else set()
            if waiting:
                self.link.send(
                    {"t": "do", "action": "cancel", "args": {"players": sorted(waiting)}}
                )
            return bool(waiting)
        found = [
            (mark, run)
            for mark, (owner, run, players) in list(self._waiting.items())
            if owner is tab and players & set(names)
        ]
        for mark, run in found:
            del self._waiting[mark]
            self.backend.cancel(run)
        return bool(found)

    def _block_done(
        self, tab: EditorTab, block: Block, mark: str, quantize: str, result: ExecResult,
        see: bool = True,
    ) -> int | None:  # fmt: skip
        """A block has run, or failed: what its lines show now. Returns the
        line of the error (else the block's first); None: the tab is gone.
        `see`: the editor goes to the error."""
        # what the code made (a Group, a player) reaches the controllers'
        # columns with the next launcher tick, even if the grid looks the same
        self._lights_sent.clear()
        self._waiting.pop(mark, None)
        if tab not in self.tabs:  # closed in the meantime
            return None
        first = tab.block_line(mark, block.first_line)  # the block may have moved
        last = first + block.last_line - block.first_line
        if quantize == "bar":
            tab.set_pending(first, last, False)
            if result.ok:
                tab.flash(first, last)
        line = first + (result.line or 1) - 1
        if not result.ok and result.line and result.error_type != "Cancelled":
            tab.mark_error(line, see)
        self.send_run_marks()
        return line

    def _exec_done(
        self, tab: EditorTab, block: Block, mark: str, quantize: str, result: ExecResult
    ) -> None:
        line = self._block_done(tab, block, mark, quantize, result)
        if line is None:  # closed in the meantime
            if not result.ok:
                self.log(result.traceback or f"{result.error_type}: {result.message}")
            return
        if result.ok:
            self.say("ok")
            return
        if result.error_type == "Cancelled":  # whoever cancelled it said so
            return
        hint = self.backend.language.fix(result.error_type or "", result.message or "", block.code)
        tip = f" – {hint}" if hint else ""
        self.say(f"line {line}: {result.error_type}: {result.message}{tip}", error=True)
        self.log(result.traceback or f"{result.error_type}: {result.message}")
        if hint:
            self.log(f"hint: {hint}")

    def stop_all(self) -> None:
        self.leave_sequence()  # stopped: the arrangement does not go on
        self._previews_stopped()
        if not self._guest():
            self.backend.stop_all()
        self._tell_host("stop_all")
        self.say("stop all")

    def panic(self) -> None:
        self.leave_sequence()
        self._previews_stopped()
        if not self._guest():
            self.backend.panic()
        self._tell_host("panic")
        self.say("panic")

    def _previews_stopped(self) -> None:
        """Stop all or panic stops the piano roll's and the beat editor's ▶
        too: they know it, and an edit does not start them again."""
        self._preview_running = False
        for window in (self.piano_window, getattr(self, "beat_window", None)):
            if window is not None:  # its playhead too, when it followed the line's player
                window.playing = False
                if hasattr(window, "hide_head"):
                    window.hide_head()
                else:
                    window.show_step(None)

    def restart_players(self) -> None:
        """Ctrl+Shift+F10: the players that played before the last stop all or
        panic start again at the bar, with their last `>>`."""

        def done(names: list[str]) -> None:
            self.say(f"restart: {' '.join(names)}" if names else "restart: none to start")

        if not self._guest():
            self.backend.restart_players(done)
        else:
            self.say("restart players")
        self._tell_host("restart_players")

    # --- about and settings ------------------------------------------------------

    def toggle_keyboard(self) -> None:
        """F9: the keyboard shows and hides, docked or in a window, as the
        views do (its ×, or Escape in a window, close it too)."""
        window = self.keyboard_window
        if window is not None:
            try:
                if window.window.winfo_exists():
                    window.close()
                    return
            except tk.TclError:
                pass
        self.show_keyboard()

    def show_keyboard(self) -> KeyboardWindow | None:
        """A piano to play with the mouse or the computer keys, at once."""
        if self.not_as_guest("keyboard"):
            return None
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
                self._keyboard_synth,
                self.backend.live_synths(),
                self._keyboard_closed,
                self.toggle_recording,
                scales=getattr(self.backend.language, "scales", None),
                set_hold=self.backend.keyboard_hold,
                dock=self.pane if docked else None,
                arp=self.arp_changed,
                arp_code=self.arp_to_code,
                arp_learn=self.arp_learn,
                arp_prefs=self.arp_prefs(),
                set_fx=self.keyboard_fx,
                regrid=self.regrid_take,
                trim=bool(self.settings.get("keyboard_trim", True)),
                set_trim=self.keyboard_trim,
                then={n: bool(self.settings.get(f"keyboard_then_{n}")) for n in ("loop", "roll")},
                set_then=self.keyboard_then,
                bars=str(self.settings.get("keyboard_bars") or "free"),
                set_bars=self.keyboard_bars,
                click=str(self.settings.get("keyboard_click") or "count-in"),
                set_click=self.keyboard_click,
                fx=str(self.settings.get("keyboard_fx") or ""),
                cue=self._cue_keyboard if self.backend.capabilities.cue else None,
                presets=lambda synth: getattr(self.backend.language, "presets", {}).get(synth, {}),
                chord=self.chord_to_code,
                heard=self.heard_fx,
            )
            self.keep_on_top("keyboard")
            self.show_cued()
            if self.keyboard_window.effects():  # a Renardo started anew hears them too
                self.backend.keyboard_fx(self.keyboard_window.effects())
            if docked:  # under the editor, above the bottom dock, as the controller
                below = self._dock_shown("bottom")
                where = self.docks["bottom"] if below else "end"
                self.pane.insert(where, self.keyboard_window.window, weight=0)
                self.keyboard_tabs()
            # F4, F6 to F9 and the rest, also docked, where the editor's bindings
            # do not reach (before its own <KeyPress>, which plays notes)
            keys = {self.keyboard_window.window, self.keyboard_window.canvas}
            for widget in keys:
                for sequence, command in self._panel_keys():
                    widget.bind(sequence, breaking(command))
            self.arp_restore()
            if not getattr(self.backend.language, "scales", None):
                self.backend.fetch("scales", self._keyboard_scales)
            self.keyboard_window.show_scale(self._clock_state)
            if self._keyboard_state is not None:
                self.keyboard_window.show_state(self._keyboard_state)
        return self.keyboard_window

    def keyboard_fx(self, fx: str) -> None:
        """The keyboard window's *fx*: heard at once, kept for the next start."""
        self.settings["keyboard_fx"] = fx
        self._save_settings()
        self.backend.keyboard_fx(fx)

    def keyboard_then(self, name: str, on: bool) -> None:
        """What follows a take: "loop" it plays on at once, "roll" it opens
        in the piano roll."""
        self.settings[f"keyboard_then_{name}"] = bool(on)
        self._save_settings()

    def keyboard_trim(self, on: bool) -> None:
        """*trim* in the keyboard window: kept for the next start, the last
        take written anew."""
        self.settings["keyboard_trim"] = on
        self._save_settings()
        window = self.keyboard_window
        self.regrid_take(window.grid.get() if window is not None else "off")

    def keyboard_effects(self, synth: str = "") -> str:
        """The live effects as code ("" for none), for what goes into the text;
        with `synth`, only what it hears."""
        window = self.keyboard_window
        if window is not None:
            text = window.effects()
        else:
            text = str(self.settings.get("keyboard_fx") or "").strip()
            text = "" if fx_problem(text) else text
        return self.heard_fx(synth, text) if synth else text

    def heard_fx(self, synth: str, fx: str) -> str:
        """`fx` without what `synth` does not hear."""
        language = self.backend.language
        return sounds.heard(fx, lambda names: language.unheard_names(synth, names))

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
            window.keep_heard()
        else:
            fx = str(self.settings.get("keyboard_fx") or "")
            if self.heard_fx(name, fx) != fx:
                self.keyboard_fx(self.heard_fx(name, fx))
        warning = self.synth_warning(name)
        self.say(
            f"live synth: {name}" + (f" · ⚠ {warning}" if warning else ""), error=bool(warning)
        )

    def _keyboard_scales(self, scales: dict) -> None:
        if self.keyboard_window is not None and scales:
            self.keyboard_window.set_scales(scales)

    def _keyboard_closed(self) -> None:
        self.keyboard_window = None  # a recording goes on: REC on a device ends it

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

    metronome_on = False

    def toggle_metronome(self) -> None:
        """F12: a click on every beat, higher on the one, until F12 again."""
        if self.not_as_guest("metronome"):
            return
        if not self.backend.capabilities.keyboard:
            self.say(f"{self.backend.name}: no metronome")
            return
        self._metronome(not self.metronome_on)
        self.backend.metronome(self.metronome_on)
        self.say("metronome on · F12: off" if self.metronome_on else "metronome off")

    def _metronome(self, on: bool) -> None:
        self.metronome_on = on
        if getattr(self, "tools_row", None) is not None:
            self.tools_row.mark("metronome", ON if on else None)

    def toggle_recording(self) -> None:
        """Start recording the keyboard from the next bar, or stop it. The
        runtime decides which (the REC button may have started it) and sends
        the take as a `recorded` event, which puts it into the editor."""
        if self.not_as_guest("keyboard recording"):
            return
        loop = bool(self.settings.get("keyboard_then_loop"))  # played on at once (agent)
        self.backend.keyboard_record("toggle", click=self.record_click(), bars=self.record_bars(),
                                     loop=loop)  # fmt: skip

    def record_bars(self) -> int:
        """The length a take is asked for (the keyboard's *bars*), 0: free."""
        value = str(self.settings.get("keyboard_bars") or "free")
        return int(value) if value.isdigit() else 0

    def keyboard_click(self, value: str) -> None:
        self.settings["keyboard_click"] = value
        self._save_settings()

    def record_click(self) -> str:
        """count-in, through or off: the keyboard's *click*."""
        window = self.keyboard_window
        if window is not None:
            return window.click.get()
        return str(self.settings.get("keyboard_click") or "count-in")

    def keyboard_bars(self, value: str) -> None:
        self.settings["keyboard_bars"] = value
        self._save_settings()

    def _recorded(self, take: dict) -> None:
        """The take as a new player, on a line of its own after the cursor's;
        recorded from the piano roll, into the roll."""
        if self._roll_recording:
            self._roll_recording = False
            if self.piano_window is not None:
                self.piano_take(take)
                return
        tab, window = self.tab, self.keyboard_window
        grid = recording.GRIDS.get(window.grid.get(), 0.0) if window is not None else 0.0
        synth = (self._keyboard_state or {}).get("synth") or (
            window.synth.get() if window is not None else "pluck"
        )
        used = {p.name for p in tab.players} | set(self.player_states) if tab else set()
        name = recording.free_player(used)
        fx = self.keyboard_effects(synth)
        code = self._take_code(take, name, synth, grid, fx) if take and tab else ""
        if not code:
            self.say("nothing recorded")
            return
        text = tab.text
        if text.get("insert linestart", "insert lineend").strip():
            text.mark_set("insert", "insert lineend")
            text.insert("insert", "\n")
        else:
            text.mark_set("insert", "insert linestart")
        text.mark_set(TAKE_START, "insert")
        text.mark_gravity(TAKE_START, "left")
        text.insert("insert", code)
        text.mark_set(TAKE_END, "insert")
        text.see("insert")
        tab.lint_now()
        # another grid or trim in the keyboard window writes it anew (see regrid_take)
        self._last_take = {"take": take, "name": name, "synth": synth, "fx": fx,
                           "tab": tab, "code": code}  # fmt: skip
        count = self._trimmed(take)["bars"]
        bars = f"{count} bar" + ("s" if count != 1 else "")
        self.say(f"{name}: {bars} recorded · Ctrl+Enter plays it · grid: again")
        line = int(text.index(TAKE_START).split(".")[0])
        if self.settings.get("keyboard_then_loop"):  # on at the next bar, where the take ends
            block = find_block(tab.get_text(), line)
            if block is not None:
                # counted from the take's first bar, as a DAW's loop: it goes on from there
                cut = float(self._trimmed(take).get("cut") or 0.0)
                origin = float(take.get("start") or 0.0) + cut
                self.phases = {**self.phases, name: origin}  # its own, not the class's
                # at once, its next note in step (the keyboard plays it on till then)
                self.backend.phase(name, origin, join=True)
                self._run_block(tab, block, "now")
                self.say(f"{name}: {bars} recorded · plays on as a loop")
        if self.settings.get("keyboard_then_roll"):
            text.mark_set("insert", f"{line}.0")
            self.open_piano_roll()

    _roll_recording = False  # the take goes into the piano roll, not the code

    _last_take: dict | None = None  # the take inserted last, while its text is as written

    def _trimmed(self, take: dict) -> dict:
        """The take without its empty bars at the start and the end, unless
        *trim* in the keyboard window is off."""
        if take.get("fixed"):  # its length was asked for: kept whole
            return take
        return recording.trim(take) if self.settings.get("keyboard_trim", True) else take

    def _take_code(self, take: dict, name: str, synth: str, grid: float, fx: str) -> str:
        take = self._trimmed(take)
        if take.get("arp"):  # the arpeggio played it
            code = self.arp_take_code(take, name, synth, grid)
        else:
            code = recording.to_code(take, name, synth, grid)
        return recording.with_fx(code, fx)

    def regrid_take(self, label: str) -> None:
        """The keyboard's grid or *trim* changed: the take inserted last
        written anew, in its place (unless its text was changed meanwhile); playing,
        it plays so at once."""
        last = self._last_take
        if last is None:
            return
        tab = last["tab"]
        text = tab.text
        try:
            written = text.get(TAKE_START, TAKE_END)
        except tk.TclError:  # the tab is gone
            written = None
        if tab not in self.tabs or written != last["code"]:
            self._last_take = None
            return
        grid = recording.GRIDS.get(label, 0.25)
        code = self._take_code(last["take"], last["name"], last["synth"], grid, last["fx"])
        if code == written:
            return
        text.delete(TAKE_START, TAKE_END)
        text.insert(TAKE_START, code)
        text.mark_set(TAKE_END, f"{TAKE_START} + {len(code)} chars")
        last["code"] = code
        tab.lint_now()
        line = int(text.index(TAKE_START).split(".")[0])
        if last["name"] in self.player_states:  # it plays: the new grid is heard
            block = find_block(tab.get_text(), line)
            if block is not None:
                self._run_block(tab, block)
        trim = "" if self.settings.get("keyboard_trim", True) else " · empty bars kept"
        self.say(f"{last['name']}: grid {label}{trim}")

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
        self._browse(HOME)

    def open_manual(self) -> None:
        """Help > JamCoder manual: the PDF beside the source (offline too),
        else the one on GitHub."""
        path = about.manual()
        if path is not None and reveal.open_file(str(path)):
            self.say(path.name)
        else:
            self._browse(f"{HOME}/blob/HEAD/{about.MANUAL}")

    def _browse(self, address: str) -> None:
        try:
            opened = webbrowser.open(address)
        except Exception:  # no browser, no display: the address is still of use
            opened = False
        self.status_msg.set(address if opened else f"no browser: {address}")

    def show_about(self) -> AboutDialog:
        if not self._raised(self.about_dialog):
            self.about_dialog = AboutDialog(self.root, self.theme)
        return self.about_dialog

    def show_setup(self) -> SetupDialog:
        """Help > Check setup: SuperCollider, Renardo, samples … and their buttons."""
        if self._raised(self.setup_dialog):
            return self.setup_dialog
        at_start = tk.BooleanVar(value=bool(self.settings.get("setup_check", True)))

        def keep(*_args) -> None:
            self.settings["setup_check"] = at_start.get()
            self._save_settings_soon()

        at_start.trace_add("write", keep)
        engine = self.settings.get(self.backend.name) or {}
        self.setup_dialog = SetupDialog(
            self.root,
            self.theme,
            restart=self.restart_engine,
            at_start=at_start,
            sclang=str(engine.get("sclang") or ""),
        )
        return self.setup_dialog

    def _check_setup_soon(self) -> None:
        """At start, in a thread: if something needed is missing, the window opens."""
        engine = self.settings.get(self.backend.name) or {}

        def look() -> None:
            try:
                found = setup_check.checks(wanted_sclang=str(engine.get("sclang") or ""))
            except Exception as exc:  # the IDE starts in any case
                self.post("log", {"level": "normal", "text": f"setup check: {exc!r}"})
                return
            missing = [c.label for c in found if not c.ok and not c.optional]
            if missing:
                self.post("call", {"fn": self._setup_missing, "arg": missing})

        threading.Thread(target=look, name="setup-check", daemon=True).start()

    def _setup_missing(self, missing: list[str]) -> None:
        self.log(f"setup: missing {', '.join(missing)} (Help > Check setup)")
        self.show_setup()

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
            monitor=self.backend.midi_monitor,
            look=self.backend.look_for_choices,
            folders=self.backend.synth_folders(),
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

    def restart_key(self) -> None:
        """Ctrl+Shift+R: the music stops, so only the second press within 2 s
        restarts (the menu entry goes through at once)."""
        now = time.monotonic()
        if now - getattr(self, "_restart_asked", -9.0) < 2.0:
            self._restart_asked = -9.0
            self.restart_engine()
        else:
            self._restart_asked = now
            self.say("Ctrl+Shift+R again: restart (the music stops)")

    def restart_engine(self, tries: int = 50) -> None:
        """Stop the runtime and start it again (the music stops); the presets
        are read again (Check setup may have brought the DX7 sounds)."""
        self.backend.stop()
        self._load_presets()
        self.say("restarting…")

        def again(left: int) -> None:
            if self.backend.restart():
                self.say("starting…")
            elif left > 0:
                self.root.after(100, again, left - 1)
            else:
                self.say("could not start again: Run › Restart engine", error=True)

        self.root.after(100, again, tries)

    def keep_on_top(self, kind: str) -> None:
        """A window of `kind` (ON_TOP_WINDOWS) above the main window or not,
        as the settings say; a docked one or none open: nothing to do."""
        held = getattr(self, ON_TOP_WINDOWS[kind], None)
        window = getattr(held, "window", held)
        if not isinstance(window, tk.Toplevel):
            return
        try:
            if window.winfo_exists():
                window.attributes("-topmost", kind in on_top_setting(self.settings.get("on_top")))
        except tk.TclError:
            pass

    def apply_settings(self, values: dict) -> None:
        """Name, session port and token apply to the next session."""
        theme = values.pop("theme", "")
        resized = values.get("ui_size", 100) != self.settings.get("ui_size", 100)
        live = {key: values.pop(key) for key in LIVE_KEYS if key in values}
        self.settings.update(values)
        self.comment_stops.set(bool(self.settings.get("comment_stops", True)))
        self.keep_runtime.set(bool(self.settings.get("keep_runtime", self.keep_runtime.get())))
        self.apply_live(live)
        self._launcher_shown = self._block_colours_key = None  # the colours may have changed
        self.mixer_players_changed()
        self.player_view_follow()  # the controls' order may have changed
        self.fixed_refresh()  # its pages: one, or side by side
        if self.mixer_view is not None:
            self.mixer_view.set_grow(self.settings.get("mixer_layout", "grow") != "pages")
        self.device_modes_changed()  # the devices' colours may have changed
        for tab in self.tabs:
            tab.auto_complete = self._complete_after()
            tab.auto_pair = bool(self.settings.get("auto_pair", True))
            tab.note_heights = bool(self.settings.get("note_heights", True))
            tab.note_result = str(self.settings.get("note_result") or "layer")
            tab.set_ruler(ruler(self.settings.get("ruler", 80)))
            tab.autofold = bool(self.settings.get("autofold", False))
            tab.set_gutter(numbers=bool(self.settings.get("line_numbers", True)))
        self.backend.configure(self.settings.get(self.backend.name) or {})
        if self._control_view_shown() and self._views_window_wanted() != self._views_in_window():
            self.show_control_view(self._view_mode, again=True)  # into its new place
        if "docked" in values:  # the keyboard moves at once
            self._keyboard_placed()
        for kind in ON_TOP_WINDOWS:  # the open windows too
            self.keep_on_top(kind)
        if (theme and theme != self.theme_name.get()) or resized:
            themes.set_scale(self.root, self.settings.get("ui_size", 100))
            self.set_theme(theme or self.theme_name.get())  # saves the settings, too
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

        self.runtime_ask("inspect", done, code=code)  # a guest's: at the host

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

    def set_toolbar(self, on: bool | None = None) -> None:
        """The toolbar's buttons on or off (View > Toolbar); the row stays."""
        on = self.show_toolbar.get() if on is None else on
        self.show_toolbar.set(on)
        self.tools_row.show(on)

    def _toolbar_commands(self) -> dict[str, tuple]:
        """The menu entries the toolbar can run, by label."""
        labels = {item.label for item in toolbar_items.ITEMS}
        found: dict[str, tuple] = {}

        def walk(entries: list, path: str) -> None:
            for entry in entries:
                if entry is None:
                    continue
                if len(entry) == 2:  # a submenu
                    walk(entry[1], f"{path} › {entry[0]}")
                elif entry[0] in labels and entry[0] not in found:
                    found[entry[0]] = (*entry, f"{path} › {entry[0]}")

        for title, entries in self._commands():
            walk(entries, title)
        found["Console"] = ("Console", "F4", [], self.toggle_console, "View › Console")
        if "Projection" in found:  # on stage: closing it wants a second press, as F5
            found["Projection"] = (*found["Projection"][:3], self.projection_key,
                                   found["Projection"][4])  # fmt: skip
        return found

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
        if not force and self.recorder.kind is not None:  # stopping it is a choice of its own
            text = f"A {self.recorder.kind} recording is running. Stop it first."
            prompts.choose(self.root, "Quit", text, ["ok"], self.theme)
            self.open_record_window()
            return
        if not force and not self._confirm_discard(self.tabs):
            return
        if not force and not self._confirm_quit():
            return
        self._remember_tabs()  # before a shared tab goes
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
