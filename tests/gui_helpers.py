"""What the GUI tests share: pumping Tk, keys, screenshots."""

import contextlib
import os
import time
from pathlib import Path

from jamcoder import session, shared

SHOTS = os.environ.get("GUI_SHOTS")  # directory for screenshots, optional
SET = Path(__file__).parents[1] / "src" / "jamcoder" / "learn" / "examples" / "demo_set.py"


def pump(app, seconds=0.1):
    deadline = time.time() + seconds
    while time.time() < deadline:
        app.root.update()
        time.sleep(0.005)


def until(app, condition, timeout=3.0):
    """Pump Tk until `condition()` holds; fail after `timeout` seconds.
    Faster and less flaky than a fixed pump before an assert."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        app.root.update()
        with contextlib.suppress(Exception):  # not there yet (a key, a widget)
            if condition():
                return
        time.sleep(0.005)
    assert condition(), f"not within {timeout} s"


def shot(app, name, widget=None):
    if SHOTS:
        pump(app, 0.2)
        app.screenshot(str(Path(SHOTS) / f"{name}.png"), widget)


def type_text(app, text):
    app.tab.text.insert("insert", text)
    pump(app)


def tagged(tab, tag):
    """[(start, end)] of a tag; "note" stands for the note tags of all players."""
    tags = [t for t in tab.text.tag_names() if t.startswith("note:")] if tag == "note" else [tag]
    ranges = [str(i) for t in tags for i in tab.text.tag_ranges(t)]
    pairs = zip(ranges[::2], ranges[1::2], strict=True)
    return sorted(pairs, key=lambda pair: [float(part) for part in pair[0].split(".")])


def press(app, *keys):
    app.tab.text.focus_force()
    for key in keys:
        if "-" in key:  # with a modifier, e.g. Alt-Up
            app.tab.text.event_generate(f"<{key}>")
        else:
            app.tab.text.event_generate(f"<KeyPress-{key}>")
            app.tab.text.event_generate(f"<KeyRelease-{key}>")
    pump(app)


def selection(tab):
    return tab.text.get("sel.first", "sel.last") if tab.text.tag_ranges("sel") else None


def gutter_texts(tab):
    gutter = tab.gutter
    return [gutter.itemcget(i, "text") for i in gutter.find_all() if gutter.type(i) == "text"]


def gutter_click(app, tab, letter, nth=0):
    gutter = tab.gutter
    item = [
        i
        for i in gutter.find_all()
        if gutter.type(i) == "text" and gutter.itemcget(i, "text") == letter
    ][nth]
    x, y = gutter.coords(item)
    gutter.event_generate("<Button-1>", x=int(x), y=int(y))
    pump(app, 0.2)


class Peer:
    """A member without a window: a session link and its own shared text."""

    def __init__(self, name):
        self.name, self.events, self.text = name, [], shared.SharedText()
        self.link = session.Client(lambda kind, payload: self.events.append((kind, payload)), name)
        self.text.on_update = lambda data: self.link.send(
            {"t": "update", "data": session.encode(data)}
        )

    def sync(self):
        """Take in what has arrived; returns the other kinds of messages."""
        rest = []
        while self.events:
            kind, payload = self.events.pop(0)
            if kind == "welcome":
                self.text.apply(session.decode(payload["state"]))
            elif kind == "update":
                self.text.apply(session.decode(payload["data"]))
            else:
                rest.append((kind, payload))
        return rest
