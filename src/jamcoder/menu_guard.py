"""Close open menus when JamCoder loses the focus to another program.

On X11 an open Tk menu holds a grab, so a click elsewhere closes it. Under
Wayland (XWayland) that grab does not reach other programs: one switches to
another window and the menu stays open on top of it. So when no window of
JamCoder has the focus any more, every menu still open is closed, the way
Tk closes it itself (`tk::MenuUnpost`, which also lets go of the grab).
"""

from __future__ import annotations

import tkinter as tk

CHECK_MS = 120  # after a focus change: time for the focus to land in another of our windows

# The menubar's menus are clones Tk makes itself; Python does not know them,
# so they are looked for on the Tcl side.
_OPEN_MENUS = """
proc ::jamcoder_open_menus {w} {
    set out {}
    foreach child [winfo children $w] {
        if {[winfo class $child] eq "Menu" && [winfo ismapped $child]
                && [$child cget -type] ne "menubar"} {
            lappend out $child
        }
        lappend out {*}[::jamcoder_open_menus $child]
    }
    return $out
}
"""


def open_menus(root: tk.Misc) -> list[str]:
    """Path names of the menus that are open (posted) now."""
    try:
        root.tk.eval(_OPEN_MENUS)
        return list(root.tk.splitlist(root.tk.call("::jamcoder_open_menus", ".")))
    except tk.TclError:
        return []


def close_open_menus(root: tk.Misc) -> int:
    """Close every open menu; returns how many were open."""
    menus = open_menus(root)
    for menu in menus:
        try:
            root.tk.call("tk::MenuUnpost", menu)
        except tk.TclError:
            try:
                root.tk.call(menu, "unpost")
            except tk.TclError:
                pass  # gone already
    return len(menus)


def has_focus(root: tk.Misc) -> bool:
    """A window of this program has the keyboard focus."""
    try:
        return bool(root.tk.call("focus"))
    except tk.TclError:
        return False


def install(root: tk.Tk) -> None:
    """Watch the focus: once it has left the program, close the menus."""
    pending: list[str] = []

    def check() -> None:
        pending.clear()
        if not has_focus(root):
            close_open_menus(root)

    def focus_out(event=None) -> None:
        if not pending:  # a burst of FocusOut events: one look is enough
            pending.append(root.after(CHECK_MS, check))

    root.bind_all("<FocusOut>", focus_out, add="+")
