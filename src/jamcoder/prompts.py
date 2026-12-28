"""Small questions in the IDE's own look instead of Tk's message boxes:
a choice between buttons, and one line of text."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .keys import breaking
from .theme import DARK


class Prompt:
    """A modal window; `result` is None if it was closed or cancelled."""

    def __init__(self, parent: tk.Misc, title: str, text: str, theme: dict = DARK) -> None:
        self.result = None
        self.window = window = tk.Toplevel(parent, bg=theme["panel"], padx=20, pady=16)
        window.title(title)
        window.transient(parent)
        window.resizable(False, False)
        ttk.Label(window, text=text, justify="left").pack(anchor="w")
        self.body = ttk.Frame(window, style="Panel.TFrame")
        self.body.pack(fill=tk.X, pady=(10, 0))
        self.row = ttk.Frame(window, style="Panel.TFrame")
        self.row.pack(anchor="e", pady=(14, 0))
        window.bind("<Escape>", lambda e: self.finish(None))
        window.protocol("WM_DELETE_WINDOW", lambda: self.finish(None))

    def button(self, text: str, result, accent: bool = False) -> ttk.Button:
        button = ttk.Button(
            self.row,
            text=text,
            style="Accent.TButton" if accent else "TButton",
            command=lambda: self.finish(result() if callable(result) else result),
        )
        button.pack(side=tk.RIGHT, padx=(8, 0))  # the first, the main one, at the right
        # ttk buttons take Space only; Return must mean the button that has the focus
        button.bind("<Return>", breaking(button.invoke))
        return button

    def finish(self, result) -> None:
        self.result = result
        self.window.destroy()

    def wait(self):
        window = self.window
        window.update_idletasks()
        parent = window.master.winfo_toplevel()
        x = parent.winfo_rootx() + (parent.winfo_width() - window.winfo_reqwidth()) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - window.winfo_reqheight()) // 3
        window.geometry(f"+{max(0, x)}+{max(0, y)}")
        try:
            window.grab_set()
        except tk.TclError:
            pass  # not on screen yet: it still works, only not modal
        window.wait_window()
        return self.result


def choose(parent: tk.Misc, title: str, text: str, options: list[str], theme: dict = DARK):
    """Buttons to pick from; the first is the default (Return). None = closed."""
    prompt = Prompt(parent, title, text, theme)
    for index, option in enumerate(options):
        button = prompt.button(option, option, accent=index == 0)
        if index == 0:
            button.focus_set()
    prompt.window.bind("<Return>", lambda e: prompt.finish(options[0]))
    return prompt.wait()


def ask_text(
    parent: tk.Misc, title: str, text: str, theme: dict = DARK, initial: str = "", ok: str = "OK"
):
    """One line of text, or None."""
    prompt = Prompt(parent, title, text, theme)
    value = tk.StringVar(value=initial)
    entry = ttk.Entry(prompt.body, textvariable=value, width=36)
    entry.pack(fill=tk.X)
    entry.focus_set()
    prompt.button(ok, value.get, accent=True)
    prompt.button("cancel", None)
    prompt.window.bind("<Return>", lambda e: prompt.finish(value.get()))
    return prompt.wait()


def ask_banner(parent: tk.Misc, theme: dict = DARK, initial: str = ""):
    """Code > Insert banner: text, font and frame with a preview; the comment
    lines to insert, or None."""
    from . import banner
    from .theme import FONT_FAMILY

    prompt = Prompt(parent, "Insert banner", "text in big letters, as comments", theme)
    text = tk.StringVar(value=initial)
    names = banner.fonts()
    font = tk.StringVar(value=names[0])
    frame = tk.BooleanVar(value=False)
    row = ttk.Frame(prompt.body, style="Panel.TFrame")
    row.pack(fill=tk.X)
    entry = ttk.Entry(row, textvariable=text, width=28)
    entry.pack(side=tk.LEFT)
    ttk.Combobox(row, textvariable=font, values=names, state="readonly", width=9).pack(
        side=tk.LEFT, padx=(8, 0)
    )
    ttk.Checkbutton(row, text="frame", variable=frame).pack(side=tk.LEFT, padx=(8, 0))
    preview = tk.Text(
        prompt.body,
        width=72,
        height=9,
        wrap="none",
        bg=theme["bg"],
        fg=theme["muted"],
        font=(FONT_FAMILY, 9),
        borderwidth=0,
        highlightthickness=0,
        padx=6,
        pady=4,
    )
    preview.pack(fill=tk.X, pady=(10, 0))
    width = tk.StringVar()
    ttk.Label(prompt.body, textvariable=width).pack(anchor="w", pady=(4, 0))
    prompt.preview = preview  # for tests

    def made() -> str:
        return banner.banner(text.get(), font.get(), frame.get())

    def show(*args) -> None:
        lines = made().splitlines()
        preview.configure(state="normal")
        preview.delete("1.0", "end")
        preview.insert("1.0", "\n".join(lines))
        preview.configure(state="disabled")
        wide = max((len(line) for line in lines), default=0)
        width.set(f"{wide} columns" + ("  (wider than 80)" if wide > 80 else ""))

    for variable in (text, font, frame):
        variable.trace_add("write", show)
    show()
    entry.focus_set()
    prompt.button("insert", lambda: made() or None, accent=True)
    prompt.button("cancel", None)
    prompt.window.bind("<Return>", lambda e: prompt.finish(made() or None))
    return prompt.wait()
