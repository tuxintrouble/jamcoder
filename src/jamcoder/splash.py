"""The splash screen: a small window without a frame while the IDE starts."""

from __future__ import annotations

import ctypes
import ctypes.util
import math
import time
import tkinter as tk

from . import __version__, icon
from .theme import UI_FONT_FAMILY

WIDTH, HEIGHT, RADIUS = 520, 250, 26
MIN_SECONDS = 3.0  # shown at least this long, or it only flickers
OVER_SECONDS = 2.0  # and this long over the main window once that is up
PLACED_SECONDS = 0.4  # how long to wait for the desktop to say where a new window is
FOLLOW_MS = 100  # how often the splash looks where its window has gone
BACK, LIGHT, MUTED, AMBER = "#000000", "#f0f0f0", "#9a9da6", "#f0a030"
TITLE_FONT = "DejaVu Sans"


def corner_rows(width: int, height: int, radius: int) -> list[tuple[int, int, int, int]]:
    """A rectangle with round corners as rows: (x, y, width, height) each."""
    radius = max(0, min(radius, width // 2, height // 2))
    rows = []
    for y in range(radius):
        cut = radius - math.sqrt(radius**2 - (radius - y - 0.5) ** 2)
        inset = int(round(cut))
        rows.append((inset, y, width - 2 * inset, 1))
        rows.append((inset, height - 1 - y, width - 2 * inset, 1))
    if height > 2 * radius:
        rows.append((0, radius, width, height - 2 * radius))
    return rows


class _XRectangle(ctypes.Structure):
    _fields_ = [
        ("x", ctypes.c_short),
        ("y", ctypes.c_short),
        ("width", ctypes.c_ushort),
        ("height", ctypes.c_ushort),
    ]


def _parent(x11, display, window: int) -> int:
    """The X parent of a window, or 0 for a child of the root window."""
    root, parent = ctypes.c_ulong(), ctypes.c_ulong()
    children, count = ctypes.POINTER(ctypes.c_ulong)(), ctypes.c_uint()
    x11.XQueryTree.argtypes = [
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.POINTER(ctypes.c_ulong),
        ctypes.POINTER(ctypes.c_ulong),
        ctypes.POINTER(ctypes.POINTER(ctypes.c_ulong)),
        ctypes.POINTER(ctypes.c_uint),
    ]
    found = x11.XQueryTree(
        display,
        window,
        ctypes.byref(root),
        ctypes.byref(parent),
        ctypes.byref(children),
        ctypes.byref(count),
    )
    if not found:
        return 0
    if children:
        x11.XFree.argtypes = [ctypes.c_void_p]
        x11.XFree(children)
    return 0 if parent.value == root.value else parent.value


def round_corners(window: tk.Misc, radius: int) -> bool:
    """Cut the corners off a window (X11 shape extension). Tk cannot do it
    itself; where it does not work the window just stays rectangular."""
    try:
        if window.tk.call("tk", "windowingsystem") != "x11":
            return False
        x11 = ctypes.CDLL(ctypes.util.find_library("X11"))
        xext = ctypes.CDLL(ctypes.util.find_library("Xext"))
        x11.XOpenDisplay.restype = ctypes.c_void_p
        x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
        x11.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
        xext.XShapeCombineRectangles.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.POINTER(_XRectangle),
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
        ]
        window.update_idletasks()
        rows = corner_rows(window.winfo_width(), window.winfo_height(), radius)
        rectangles = (_XRectangle * len(rows))(*[_XRectangle(*row) for row in rows])
        display = x11.XOpenDisplay(window.winfo_screen().encode())
        if not display:
            return False
        try:
            # the toplevel and Tk's wrapper window around it, which is its X parent
            targets = {window.winfo_id(), int(window.frame(), 16)}
            targets.add(_parent(x11, display, window.winfo_id()))
            for target in targets - {0}:
                xext.XShapeCombineRectangles(display, target, 0, 0, 0, rectangles, len(rows), 0, 0)
            x11.XSync(display, 0)
        finally:
            x11.XCloseDisplay(display)
        return True
    except (OSError, AttributeError, TypeError, ValueError, tk.TclError):
        return False


def centred(outer: tuple[int, int, int, int], width: int, height: int) -> tuple[int, int]:
    """Top left corner that puts width x height in the middle of outer (x, y, w, h)."""
    x, y, outer_width, outer_height = outer
    return x + (outer_width - width) // 2, y + (outer_height - height) // 2


def placed(window: tk.Misc) -> tuple[int, int, int, int] | None:
    """`box_of` a window that was just made. The desktop puts it somewhere
    and says so a moment later; until then Tk reports the corner 0, 0."""
    end = time.monotonic() + PLACED_SECONDS
    box = box_of(window)
    while box is not None and box[:2] == (0, 0) and time.monotonic() < end:
        time.sleep(0.02)
        box = box_of(window)
    return box


def box_of(window: tk.Misc, update: bool = True) -> tuple[int, int, int, int] | None:
    """Where a window is on the screen (x, y, w, h); None while it is not shown."""
    try:
        if update:
            window.update()  # the desktop places the window only now
        if not window.winfo_viewable() or window.winfo_width() < WIDTH:
            return None
        return (
            window.winfo_rootx(),
            window.winfo_rooty(),
            window.winfo_width(),
            window.winfo_height(),
        )
    except tk.TclError:
        return None


class Splash:
    """Icon, name and one line of status in the middle of the window `over`,
    or of the screen without one."""

    def __init__(self, root: tk.Misc, over: tk.Misc | None = None) -> None:
        self.root = root
        self.started = time.monotonic()
        self.closed = False
        self.window = window = tk.Toplevel(root, bg=BACK)
        window.overrideredirect(True)
        self.over = over
        self._at: tuple[int, int] | None = None
        screen = (0, 0, window.winfo_screenwidth(), window.winfo_screenheight())
        self._at = centred((placed(over) if over is not None else None) or screen, WIDTH, HEIGHT)
        window.geometry(f"{WIDTH}x{HEIGHT}+{self._at[0]}+{self._at[1]}")
        try:
            window.attributes("-topmost", True)
        except tk.TclError:
            pass
        self.canvas = canvas = tk.Canvas(window, bg=BACK, highlightthickness=0, bd=0)
        canvas.pack(fill=tk.BOTH, expand=True)
        self._mark = None
        try:
            mark = tk.PhotoImage(master=window, file=str(icon.ASSETS / "mark_256.png"))
            self._mark = mark.subsample(2)
            # the lockup of scripts/make_icon.py: the brackets reach from the
            # top of the name to the foot of the amber line
            canvas.create_image(117, 119, image=self._mark)
        except tk.TclError:
            pass
        canvas.create_text(
            212, 92, text="JamCoder", fill=LIGHT, font=(TITLE_FONT, -46, "bold"), anchor="w"
        )
        canvas.create_text(
            209,  # flush with the J, which reaches 3 left of 212
            136,
            text="live coding audio workstation",
            fill=MUTED,
            font=(TITLE_FONT, -17),
            anchor="w",
        )
        canvas.create_rectangle(209, 160, 209 + 44, 164, fill=AMBER, width=0)
        self._status = canvas.create_text(
            32, HEIGHT - 26, text="starting", fill=MUTED, font=(UI_FONT_FAMILY, -13), anchor="w"
        )
        canvas.create_text(
            WIDTH - 32,
            HEIGHT - 26,
            text=__version__,
            fill=MUTED,
            font=(UI_FONT_FAMILY, -13),
            anchor="e",
        )
        window.bind("<Button-1>", lambda e: self.close())
        window.update()
        self.rounded = round_corners(window, RADIUS)
        window.update()
        if over is not None:
            self._follow()

    def _follow(self) -> None:
        """Stay in the middle of the window: the desktop may say late where
        it put that, and the window may still change its size."""
        if self.closed:
            return
        self.centre_on(self.over, update=False)
        self.root.after(FOLLOW_MS, self._follow)

    def centre_on(self, other: tk.Misc, update: bool = True) -> None:
        """Move to the middle of another window, wherever the desktop put it."""
        if self.closed:
            return
        self.over = other
        box = box_of(other, update)
        if box is None or centred(box, WIDTH, HEIGHT) == self._at:
            return
        try:
            self._at = centred(box, WIDTH, HEIGHT)
            self.window.geometry(f"+{self._at[0]}+{self._at[1]}")
            self.window.lift()
            if update:
                self.window.update()
        except tk.TclError:
            pass

    def close_soon(self) -> None:
        """Close once it has been up for MIN_SECONDS, OVER_SECONDS of them
        from now on (the main window is there by now)."""
        left = max(MIN_SECONDS - (time.monotonic() - self.started), OVER_SECONDS)
        self.root.after(int(left * 1000), self.close)

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        self._mark = None
        try:
            self.window.destroy()
        except tk.TclError:
            pass
