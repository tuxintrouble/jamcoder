"""Close open menus when JamCoder loses the focus to another program.

On X11 an open Tk menu holds a grab, so a click elsewhere closes it. Under
Wayland (XWayland) that grab does not reach other programs: one switches to
another window and the menu stays open on top of it. So when no window of
JamCoder has the focus any more, every menu still open is closed, the way
Tk closes it itself (`tk::MenuUnpost`, which also lets go of the grab); when
the focus goes to another window of JamCoder, the menus of the others close.
The open list of a ttk.Combobox (its popdown) is closed the same way, with
`ttk::combobox::Unpost`.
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
proc ::jamcoder_owner {w} {
    set top [winfo toplevel $w]
    while {[winfo class $top] in {Menu ComboboxPopdown} && [winfo parent $top] ne ""} {
        set top [winfo toplevel [winfo parent $top]]
    }
    return $top
}
proc ::jamcoder_open_popdowns {w} {
    set out {}
    foreach child [winfo children $w] {
        if {[winfo class $child] eq "ComboboxPopdown" && [winfo ismapped $child]} {
            lappend out [winfo parent $child]
        }
        lappend out {*}[::jamcoder_open_popdowns $child]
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


def open_lists(root: tk.Misc) -> list[str]:
    """Path names of the comboboxes whose list is open now."""
    try:
        root.tk.eval(_OPEN_MENUS)
        return list(root.tk.splitlist(root.tk.call("::jamcoder_open_popdowns", ".")))
    except tk.TclError:
        return []


def owner(root: tk.Misc, path: str) -> str:
    """The window a menu, a list or a widget belongs to (a menu is a
    window of its own: the one it was opened from)."""
    try:
        root.tk.eval(_OPEN_MENUS)
        return str(root.tk.call("::jamcoder_owner", path))
    except tk.TclError:
        return ""


def close_open_menus(root: tk.Misc, keep: str = "") -> int:
    """Close every open menu and combobox list, but those of the window
    `keep`; returns how many were closed."""
    boxes = [b for b in open_lists(root) if not keep or owner(root, b) != keep]
    for box in boxes:
        try:
            root.tk.call("ttk::combobox::Unpost", box)
        except tk.TclError:
            pass  # gone already
    menus = [m for m in open_menus(root) if not keep or owner(root, m) != keep]
    for menu in menus:
        try:
            root.tk.call("tk::MenuUnpost", menu)
        except tk.TclError:
            try:
                root.tk.call(menu, "unpost")
            except tk.TclError:
                pass  # gone already
    return len(menus) + len(boxes)


def has_focus(root: tk.Misc) -> bool:
    """A window of this program has the keyboard focus."""
    try:
        return bool(root.tk.call("focus"))
    except tk.TclError:
        return False


def install(root: tk.Tk) -> None:
    """Watch the focus: once it has left the program, close the menus; once
    it is in another of its windows, close those of the others."""
    pending: list[str] = []

    def check() -> None:
        pending.clear()
        try:
            focus = str(root.tk.call("focus"))
        except tk.TclError:
            focus = ""
        close_open_menus(root, keep=owner(root, focus) if focus else "")

    def focus_out(event=None) -> None:
        if not pending:  # a burst of FocusOut events: one look is enough
            pending.append(root.after(CHECK_MS, check))

    root.bind_all("<FocusOut>", focus_out, add="+")


LEAVE_MS = 400  # the pointer off a right-click menu this long: it closes
POLL_MS = 100


def close_on_leave(menu: tk.Menu) -> None:
    """The menu (and its open submenus) closes once the pointer, having been
    on it, is off it for LEAVE_MS: it would cover the window otherwise. The
    pointer is polled, as Wayland sends no Enter for a menu under it."""
    state = {"inside": False, "off": 0}

    def on(widget: tk.Misc, x: int, y: int) -> bool:
        try:
            if not widget.winfo_ismapped():
                return False
            left, top = widget.winfo_rootx(), widget.winfo_rooty()
            return (
                left <= x < left + widget.winfo_width() and top <= y < top + widget.winfo_height()
            )
        except tk.TclError:
            return False

    def menus(widget: tk.Misc) -> list:
        found = [widget]
        for child in widget.winfo_children():
            if isinstance(child, tk.Menu):
                found += menus(child)
        return found

    def check() -> None:
        try:
            if not menu.winfo_exists() or not menu.winfo_ismapped():
                if state["inside"]:
                    return  # closed by a choice or a click
                menu.after(POLL_MS, check)  # not shown yet
                return
            x, y = menu.winfo_pointerxy()
        except tk.TclError:
            return
        if any(on(m, x, y) for m in menus(menu)):
            state["inside"], state["off"] = True, 0
        elif state["inside"]:
            state["off"] += POLL_MS
            if state["off"] >= LEAVE_MS:
                try:
                    menu.unpost()
                    menu.tk.call("::tk::MenuUnpost", str(menu))
                except tk.TclError:
                    pass
                return
        menu.after(POLL_MS, check)

    menu.after(POLL_MS, check)


def popup(menu: tk.Menu, x: int, y: int) -> None:
    """Open a right-click menu at (x, y) that stays open when the button
    comes up: a left click chooses, another click (left or right, on it or
    elsewhere) closes it. Tk would take the release of the button that
    opened it for a choice or, with the pointer on no entry yet (Wayland
    sends no Enter for a menu that appears under it), for a click off it."""
    opening = [True]

    def release(event) -> str | None:
        if opening[0]:
            opening[0] = False
            return "break"  # the release of the click that opened it
        return None

    def press(event) -> None:
        opening[0] = False  # a new click: its release counts

    menu.bind("<ButtonRelease-3>", release)
    menu.bind("<ButtonPress>", press)
    menu.tk_popup(x, y)
