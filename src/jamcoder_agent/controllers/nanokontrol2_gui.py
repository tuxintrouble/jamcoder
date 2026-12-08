"""The on-screen nanoKONTROL2: a tkinter window that mirrors the device.

Split off from `nanokontrol2` so that module, which runs inside Renardo for
the IDE, never touches tkinter. This one is imported only by
`NanoKontrol2(gui=True)` and `show_gui()`; the IDE has its own panel.
"""

import atexit
import gc
import threading
import weakref

from .nanokontrol2 import _log, _player_name


def _clamp(v: float) -> float:
    return max(0.0, min(1.0, v))


class _Control:
    """What knob and fader share: value, dimmed state, mouse wheel, show/set."""

    rest = 0.0  # where a control without a value starts

    def __init__(self, canvas, on_change):
        self.canvas = canvas
        self.on_change = on_change
        self.value = None
        self.untouched = False
        self.dragging = False
        canvas.bind("<ButtonPress-1>", self._press)
        canvas.bind("<B1-Motion>", self._drag)
        canvas.bind("<ButtonRelease-1>", self._release)
        canvas.bind("<Button-4>", lambda e: self._step(+0.02))
        canvas.bind("<Button-5>", lambda e: self._step(-0.02))
        canvas.bind("<MouseWheel>", lambda e: self._step(0.02 if e.delta > 0 else -0.02))
        self._draw(None)

    def show(self, v, untouched=False):
        if self.dragging or (v == self.value and untouched == self.untouched):
            return
        self.value = v
        self.untouched = untouched
        self._draw(v)

    def _set(self, v):
        self.value = v
        self.untouched = False
        self._draw(v)
        self.on_change(v)

    def _release(self, e):
        self.dragging = False

    def _step(self, delta):
        self._set(_clamp((self.rest if self.value is None else self.value) + delta))


class _Knob(_Control):
    """Rotary knob on a canvas: drag up/down or use the mouse wheel."""

    SIZE = 46
    rest = 0.5

    def __init__(self, tk, parent, bg, on_change):
        s = self.SIZE
        c = tk.Canvas(
            parent, width=s, height=s, bg=bg, highlightthickness=0, cursor="sb_v_double_arrow"
        )
        self._start = (0, 0.5)
        c.create_oval(5, 5, s - 5, s - 5, fill="#141414", outline="#5a5a5a", width=2)
        self.arc = c.create_arc(
            3, 3, s - 3, s - 3, start=225, extent=0, style="arc", outline="#f0a020", width=3
        )
        self.needle = c.create_line(s / 2, s / 2, s / 2, 9, fill="#eeeeee", width=2)
        super().__init__(c, on_change)

    def _draw(self, v):
        import math

        s = self.SIZE
        shown = 0.5 if v is None else v
        angle = math.radians(225 - 270 * shown)
        r = s / 2 - 9
        cx = cy = s / 2
        self.canvas.coords(self.needle, cx, cy, cx + r * math.cos(angle), cy - r * math.sin(angle))
        dim = v is None or self.untouched
        self.canvas.itemconfigure(self.needle, fill="#808080" if dim else "#eeeeee")
        self.canvas.itemconfigure(
            self.arc, extent=0 if v is None else -270 * v, outline="#8a6a30" if dim else "#f0a020"
        )

    def _press(self, e):
        self.dragging = True
        self._start = (e.y, 0.5 if self.value is None else self.value)

    def _drag(self, e):
        y0, v0 = self._start
        self._set(_clamp(v0 + (y0 - e.y) / 150.0))


class _Fader(_Control):
    """Vertical fader on a canvas: click, drag or use the mouse wheel."""

    W, H = 30, 132

    def __init__(self, tk, parent, bg, on_change):
        c = tk.Canvas(
            parent, width=self.W, height=self.H, bg=bg, highlightthickness=0, cursor="hand2"
        )
        x = self.W / 2
        c.create_line(x, 10, x, self.H - 10, fill="#0e0e0e", width=6)
        self.fill = c.create_line(x, self.H - 10, x, self.H - 10, fill="#f0a020", width=2)
        self.thumb = c.create_rectangle(3, 0, self.W - 3, 14, fill="#d8d8d8", outline="#9a9a9a")
        super().__init__(c, on_change)

    def _y(self, v):
        return (self.H - 10) - v * (self.H - 20)

    def _draw(self, v):
        y = self._y(0.0 if v is None else v)
        x = self.W / 2
        self.canvas.coords(self.thumb, 3, y - 7, self.W - 3, y + 7)
        dim = v is None or self.untouched
        self.canvas.itemconfigure(self.thumb, fill="#6a6a6a" if dim else "#d8d8d8")
        self.canvas.itemconfigure(self.fill, fill="#8a6a30" if dim else "#f0a020")
        self.canvas.coords(self.fill, x, self.H - 10, x, y)

    def _from_y(self, y):
        return _clamp(((self.H - 10) - y) / (self.H - 20))

    def _press(self, e):
        self.dragging = True
        self._set(self._from_y(e.y))

    def _drag(self, e):
        self._set(self._from_y(e.y))


class _Tooltip:
    """Small help text that appears when the mouse rests on a widget."""

    DELAY_MS = 500

    def __init__(self, tk, widget, text_func, font):
        self.tk = tk
        self.widget = widget
        self.text_func = text_func  # called each time, so the text can change
        self.font = font
        self.tip = None
        self.job = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress-1>", self._hide, add="+")  # same event as the button itself

    def _schedule(self, event=None):
        self._cancel()
        self.job = self.widget.after(self.DELAY_MS, self._show)

    def _cancel(self):
        if self.job is not None:
            try:
                self.widget.after_cancel(self.job)
            except Exception:
                pass
            self.job = None

    def _show(self):
        self.job = None
        try:
            text = self.text_func()
        except Exception:
            text = ""
        if not text:
            return
        x = self.widget.winfo_rootx()
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        self.tip = tw = self.tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        self.tk.Label(
            tw,
            text=text,
            bg="#fff6cc",
            fg="#202020",
            font=self.font,
            relief="solid",
            bd=1,
            padx=4,
            pady=1,
            justify="left",
        ).pack()

    def _hide(self, event=None):
        self._cancel()
        if self.tip is not None:
            try:
                self.tip.destroy()
            except Exception:
                pass
            self.tip = None


_OPEN_GUIS = weakref.WeakSet()


@atexit.register
def _close_guis_at_exit():
    # Close windows in their own thread before Python shuts down.
    for gui in list(_OPEN_GUIS):
        try:
            gui.wait_closed(1.0)
        except Exception:
            pass


class Gui:
    """The on-screen nanoKONTROL2. Runs its own thread; every Tk call stays in it."""

    BG = "#1b1c1e"
    PANEL = "#2a2b2e"
    FG = "#ececec"
    DIM = "#7d7d7d"
    LED_ON = "#ff4a3d"
    LED_OFF = "#3d3e42"
    FONT = ("DejaVu Sans", 8)
    BOLD = ("DejaVu Sans", 9, "bold")

    def __init__(self, nk):
        self.nk = nk
        self.root = None
        self._thread = None
        self._want_show = False
        self._want_close = False
        self.strips = []
        self.buttons = {}
        self.tooltips = []

    def close(self):
        self._want_close = True  # picked up by the GUI thread

    def start(self):
        self._want_close = False
        _OPEN_GUIS.add(self)
        if self._thread is not None and self._thread.is_alive():
            self._want_show = True  # picked up by the GUI thread
            return
        self._thread = threading.Thread(target=self._run, name="nanokontrol2-gui", daemon=True)
        self._thread.start()

    # ---- setup ---------------------------------------------------------------

    def _run(self):
        try:
            import tkinter as tk
        except Exception as exc:
            _log(
                0,
                f"[nk] on-screen controller not available, tkinter is missing ({exc}). "
                f"Debian/Ubuntu: sudo apt install python3-tk",
            )
            return
        try:
            self.tk = tk
            self.root = tk.Tk()
        except Exception as exc:
            _log(0, f"[nk] on-screen controller could not start: {exc}")
            return
        self.root.title("nanoKONTROL2 – Renardo")
        self.root.configure(bg=self.BG)
        self.root.resizable(False, False)
        self.root.protocol("WM_DELETE_WINDOW", self.root.withdraw)
        self._build()
        self._tick()
        self._tick_labels()
        try:
            self.root.mainloop()
        except Exception as exc:
            _log(0, f"[nk] on-screen controller stopped: {exc}")
        finally:
            self._release_tk()

    def _release_tk(self):
        """Drop every Tk object here, in the GUI thread. Tcl must not be torn down
        from another thread (that aborts the whole process)."""
        self.root = None
        self.status = None
        self.mode_label = None
        self.strips = []
        self.buttons = {}
        self.tooltips = []
        gc.collect()

    def wait_closed(self, timeout: float = 1.0):
        if self._thread is not None and self._thread.is_alive():
            self._want_close = True
            self._thread.join(timeout)

    def _tip(self, widget, text_func):
        self.tooltips.append(_Tooltip(self.tk, widget, text_func, self.FONT))

    def _fixed_tip(self, cc):
        nk = self.nk
        names = {v: k for k, v in nk.BUTTON_CCS.items()}

        def text():
            if cc == nk.CYCLE_CC:
                return "mixer / parameter"
            if cc == nk.TRACK_PREV_CC:
                return "prev bank / page"
            if cc == nk.TRACK_NEXT_CC:
                return "next bank / page"
            if cc in names:
                return nk.button_help(names[cc])
            return ""

        return text

    def _button(self, parent, text, cc, width=3):
        b = self.tk.Label(
            parent,
            text=text,
            width=width,
            bg=self.LED_OFF,
            fg=self.FG,
            font=self.FONT,
            relief="raised",
            bd=1,
            cursor="hand2",
            pady=2,
        )
        b._on = False
        b.bind("<ButtonPress-1>", lambda e: self._press(cc, True, b))
        b.bind("<ButtonRelease-1>", lambda e: self._press(cc, False, b))
        self.buttons[cc] = b
        return b

    def _build(self):
        tk, nk = self.tk, self.nk
        outer = tk.Frame(self.root, bg=self.PANEL, padx=12, pady=10)
        outer.pack(fill="both", expand=True)

        # ---- left: status, transport, track, cycle, marker
        left = tk.Frame(outer, bg=self.PANEL)
        left.grid(row=0, column=0, sticky="nsw", padx=(0, 14))
        self.status = tk.Label(
            left,
            text="",
            bg=self.PANEL,
            fg=self.DIM,
            font=self.FONT,
            justify="left",
            anchor="w",
            width=24,
        )
        self.status.pack(anchor="w")
        self.mode_label = tk.Label(
            left, text="", bg=self.PANEL, fg=self.FG, font=self.BOLD, anchor="w"
        )
        self.mode_label.pack(anchor="w", pady=(2, 10))

        def section(title, items):
            tk.Label(left, text=title, bg=self.PANEL, fg=self.DIM, font=self.FONT).pack(anchor="w")
            row = tk.Frame(left, bg=self.PANEL)
            row.pack(anchor="w", pady=(1, 8))
            for text, cc, width in items:
                b = self._button(row, text, cc, width)
                b.pack(side="left", padx=2)
                self._tip(b, self._fixed_tip(cc))

        section("TRACK  (bank / page)", [("◀", nk.TRACK_PREV_CC, 3), ("▶", nk.TRACK_NEXT_CC, 3)])
        section(
            "CYCLE  (mode)   MARKER",
            [
                ("CYCLE", nk.CYCLE_CC, 6),
                ("SET", nk.BUTTON_CCS["marker_set"], 4),
                ("◀", nk.BUTTON_CCS["marker_prev"], 2),
                ("▶", nk.BUTTON_CCS["marker_next"], 2),
            ],
        )
        section(
            "TRANSPORT",
            [
                ("◀◀", nk.BUTTON_CCS["rew"], 3),
                ("▶▶", nk.BUTTON_CCS["ff"], 3),
                ("■", nk.BUTTON_CCS["stop"], 3),
                ("▶", nk.BUTTON_CCS["play"], 3),
                ("●", nk.BUTTON_CCS["rec"], 3),
            ],
        )

        # ---- 8 channel strips
        for i in range(8):
            fr = tk.Frame(outer, bg=self.PANEL, padx=3)
            fr.grid(row=0, column=i + 1, sticky="n")
            head = tk.Label(
                fr, text=f"Ch{i + 1}", bg=self.PANEL, fg=self.FG, font=self.BOLD, width=11
            )
            head.pack()
            knob = _Knob(tk, fr, self.PANEL, lambda v, slot=i: self._control(slot, v))
            knob.canvas.pack(pady=(4, 0))
            klabel = tk.Label(
                fr,
                text="",
                bg=self.PANEL,
                fg=self.DIM,
                font=self.FONT,
                width=15,
                height=2,
                wraplength=104,
                justify="center",
            )
            klabel.pack()
            mid = tk.Frame(fr, bg=self.PANEL)
            mid.pack(pady=(4, 2))
            btns = tk.Frame(mid, bg=self.PANEL)
            btns.pack(side="left", padx=(0, 8), anchor="n")
            s = self._button(btns, "S", nk.SOLO_CCS[i], 2)
            s.pack(pady=(6, 4))
            m = self._button(btns, "M", nk.MUTE_CCS[i], 2)
            m.pack(pady=4)
            r = self._button(btns, "R", nk.REC_CCS[i], 2)
            r.pack(pady=4)
            self._tip(s, lambda: "stop / start")
            self._tip(m, lambda: "mute")
            self._tip(r, lambda: "stop / restart")
            fader = _Fader(tk, mid, self.PANEL, lambda v, slot=8 + i: self._control(slot, v))
            fader.canvas.pack(side="left")
            flabel = tk.Label(
                fr,
                text="",
                bg=self.PANEL,
                fg=self.DIM,
                font=self.FONT,
                width=15,
                height=2,
                wraplength=104,
                justify="center",
            )
            flabel.pack()
            self.strips.append(
                {
                    "head": head,
                    "knob": knob,
                    "klabel": klabel,
                    "fader": fader,
                    "flabel": flabel,
                    "s": s,
                    "m": m,
                    "r": r,
                }
            )

    # ---- input ---------------------------------------------------------------

    def _control(self, slot, v):
        try:
            self.nk.gui_control(slot, v)
        except Exception as exc:
            _log(0, f"[nk] GUI control error: {exc}")

    def _press(self, cc, pressed, widget):
        nk = self.nk
        stateful = cc in nk.SOLO_CCS or cc in nk.MUTE_CCS or cc in nk.REC_CCS or cc == nk.CYCLE_CC
        if not stateful:
            self._led(widget, pressed)  # transport etc. light while pressed
        try:
            nk.gui_button(cc, pressed)
        except Exception as exc:
            _log(0, f"[nk] GUI button error: {exc}")

    # ---- display -------------------------------------------------------------

    def _led(self, widget, on):
        if widget._on != on:
            widget._on = on
            widget.configure(bg=self.LED_ON if on else self.LED_OFF)

    def _tick(self):
        """Fast refresh: control positions and LEDs."""
        nk = self.nk
        if self._want_close:
            try:
                self.root.destroy()
            except Exception:
                pass
            return
        try:
            if self._want_show:
                self._want_show = False
                self.root.deiconify()
                self.root.lift()
            for i, st in enumerate(self.strips):
                st["knob"].show(*nk._display_norm(i))
                st["fader"].show(*nk._display_norm(8 + i))
                for letter, on in zip("smr", nk._strip_channel(i).lights, strict=True):
                    self._led(st[letter], on)
            self._led(self.buttons[nk.CYCLE_CC], nk.param_mode)
        except Exception as exc:
            _log(3, f"[nk] GUI refresh: {exc}")
        self.root.after(60, self._tick)

    def _tick_labels(self):
        """Slower refresh: texts (finding targets costs more)."""
        nk = self.nk
        try:
            self.status.configure(
                text="nanoKONTROL2\nconnected"
                if nk.connected
                else "nanoKONTROL2\nnot connected\n(on-screen only)"
            )
            if nk.param_mode:
                self.mode_label.configure(
                    text=f"PARAMETER  Pg{nk.page + 1}/{nk.PAGES}", fg=self.LED_ON
                )
            else:
                self.mode_label.configure(text=f"MIXER  Bk{nk.bank + 1}/{nk.PAGES}", fg=self.FG)
            for i, st in enumerate(self.strips):
                ch = nk._strip_channel(i)
                name = _player_name(ch.player) if ch.player is not None else ""
                st["head"].configure(text=f"Ch{ch.number} {name}".strip())
                ktext, ftext, klinked, flinked = nk._gui_texts(i)
                st["klabel"].configure(text=ktext, fg=self.FG if klinked else self.DIM)
                st["flabel"].configure(text=ftext, fg=self.FG if flinked else self.DIM)
        except Exception as exc:
            _log(3, f"[nk] GUI labels: {exc}")
        self.root.after(400, self._tick_labels)
