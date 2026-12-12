"""Take the pictures of the user manual (docs/manual.md) from the running
IDE, offline, so they can be made again whenever the IDE changes:

    scripts/headless.sh .venv/bin/python scripts/manual_shots.py

Needs ImageMagick's `import` and Pillow. Writes to docs/images/.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import time
import tkinter as tk
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT / "src"))

from jamcoder import blocks  # noqa: E402
from jamcoder.app import App  # noqa: E402
from jamcoder.backends.fake import FakeBackend  # noqa: E402


class StagedBackend(FakeBackend):
    """The offline backend dressed as a session with Renardo and the devices
    plugged in: the pictures show JamCoder as it is used, not offline."""

    staged = True


OUT = PROJECT / "docs" / "images"
SET = """\
# ---- drums ----
d1 >> play("x-o-", sample=2)

d2 >> play("--[--]-", amp=0.6)

# ---- bass and chords ----
b1 >> bass([0, 0, 3, 4], dur=[1, 1/2, 2], lpf=800)

p1 >> pluck([0, 2, 4, 7], dur=1/2, amp=0.7)

k1 >> pads([(0, 2, 4), (3, 5, 7)], dur=4)
"""


def pump(app: App, seconds: float = 0.3) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        app.root.update()
        time.sleep(0.005)


def shot(
    app: App,
    name: str,
    widget: tk.Misc | None = None,
    around: tk.Misc | None = None,
    settle: float = 0.4,
) -> None:
    """One window; with `around` the part of the screen that window covers,
    so a popup over it is in the picture."""
    pump(app, settle)
    path = OUT / f"{name}.png"
    if around is None:
        app.screenshot(str(path), widget)
    else:
        from PIL import Image

        subprocess.run(["import", "-window", "root", str(path)], check=False, timeout=20)
        x, y = around.winfo_rootx(), around.winfo_rooty()
        box = (x, y, x + around.winfo_width(), y + around.winfo_height())
        Image.open(path).crop(box).save(path)
    print(f"wrote {path.relative_to(PROJECT)}")


# the snippets "nanokontrol" and "nk channel", and a knob in a player line
CONTROLLER_SET = """\
from nanokontrol2 import NanoKontrol2

nk = NanoKontrol2()
nkp, nkf = nk.knobs, nk.faders

d1 >> play("x-o-", amp=nk[1].amp, pan=nk[1].pan)
nk[1].bind(d1)

b1 >> bass([0, 0, 3, 4], dur=1/2, amp=nk[2].amp, lpf=nkp[9].hz(200, 4000))
nk[2].bind(b1)

p1 >> pluck([0, 2, 4, 7], dur=1/4, amp=nk[3].amp, pan=nk[3].pan)
nk[3].bind(p1)
"""

GRID_SET = """\
from apc_mini import ApcMini
apc = ApcMini()

d1 >> play("x   ", sample=2)  # [kick]

d2 >> play("  - ", amp=0.4)  # [hat]

b1 >> bass([0, 0, 0, -2], dur=2)  # [bass green]

p1 >> pluck([0, 4, 7, 4], amp=0.3)  # [pluck cyan]

d1 >> play("x-o-x-o-", sample=2)  # [groove]

d2 >> play("[--]-[--]-", amp=0.5)  # [hats]

b1 >> bass([0, 0, 3, 4], dur=1/2)  # [run green]

p1 >> pluck([0, 2, 4, 7], dur=1/4)  # [arp cyan]

d1 >> play("x       ", sample=2)  # [one orange]

b1 >> bass([0, -3], dur=4)  # [drop orange]
"""

GROUP_SET = (
    GRID_SET
    + """
drums = Group(d1, d2)  # [strip]
"""
)

WALLPAPER = "neon"  # the README's picture of the projection
SETLIST = """\
# tonight

1. **drums**: x-o-
2. **bass**: four notes
3. **chords**: pads
4. *everyone joins in*
"""


def stage_shot(app: App, paper: str, name: str = "projection_2") -> None:
    """The README's projection: one of our papers, the code in a wider
    first column, the OSC stream over notes for the audience; something
    selected."""
    import dataclasses

    from jamcoder import stage

    projection = app.projection
    projection.window.geometry("1280x720")
    notes = Path(tempfile.mkdtemp(prefix="jamcoder-manual-")) / "tonight.md"
    notes.write_text(SETLIST, encoding="utf-8")
    look = dataclasses.replace(
        app.look,
        image=stage.OURS + paper,
        panels=("code", ("osc", "markdown")),
        area_markdown=str(notes),
        split_across=62,
        split_down=60,
        logo="top right",
    )
    app.set_look(look)
    tab = app.tab
    tab.text.tag_remove("sel", "1.0", "end")
    start = tab.text.search("[0, 0, 3, 4]", "1.0")
    tab.text.tag_add("sel", start, f"{start}+12c")
    tab.text.mark_set("insert", f"{start}+12c")
    pump(app, 2.5)  # the OSC stream fills
    shot(app, name, projection.window)
    tab.text.tag_remove("sel", "1.0", "end")


# what the browser shows offline is thin: a few of Renardo's characters for its picture
BROWSER_SAMPLES = {
    "x": "Bass drum",
    "o": "Snare drum",
    "-": "Hi hat closed",
    "=": "Hi hat open",
    "*": "Clap",
    "#": "Crash",
    "~": "Ride cymbal",
    "u": "Bang",
    "v": "Low bass drum",
    "s": "Shaker",
    "t": "Rimshot",
    "k": "Wood shaker",
}


def kick(path: Path, pitch: float) -> None:
    """A short drum sound, for the browser's waveform."""
    import math
    import struct
    import wave

    rate, frames = 22050, 9000
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        phase, data = 0.0, b""
        for n in range(frames):
            t = n / rate
            phase += 2 * math.pi * (pitch + 140 * math.exp(-t * 30)) / rate
            value = math.sin(phase) * math.exp(-t * 9)
            data += struct.pack("<h", int(value * 30000))
        out.writeframes(data)


def browser_samples(app: App, tmp: Path) -> None:
    samples = {}
    for char, description in BROWSER_SAMPLES.items():
        files = [{"index": n, "name": f"{description.split()[-1].lower()}_{n}.wav", "path": ""}
                 for n in range(3 if char in "xo-" else 2)]  # fmt: skip
        samples[char] = {"description": description, "files": files}
    for n, entry in enumerate(samples["x"]["files"]):
        entry["path"] = str(tmp / entry["name"])
        kick(Path(entry["path"]), 45 + 12 * n)
    samples["loops/"] = app.backend.samples["loops/"]
    app.backend.samples = samples


def devices_shot(app: App) -> None:
    """Settings > devices: three MIDI inputs with their roles, the APC mini
    mixing and the nanoKONTROL2 without its mixer, free for effects."""
    from jamcoder.backends.base import Option

    ports = (
        "APC mini mk2:APC mini mk2 Control 24:0",
        "nanoKONTROL2:nanoKONTROL2 _ CTRL 28:0",
        "Keystation Mini 32 MK3:Keystation Mini 32 MK3 MIDI 1 32:0",
    )
    roles_option = Option(
        "midi_roles", "MIDI devices", "roles", {},
        "JamCoder starts them when they are plugged in; a set that makes its own takes its place",
        ports, page="devices",
    )  # fmt: skip
    options = app.backend.options
    app.backend.options = lambda: [*options(), roles_option]
    try:
        dialog = app.show_settings()
        pump(app)
        names = [dialog.pages.tab(i, "text") for i in range(dialog.pages.index("end"))]
        dialog.pages.select(names.index("devices"))
        chosen = {
            "apc mini mk2": "APC mini",
            "nanokontrol2": "nanoKONTROL2 (no mixer)",
            "keystation mini 32 mk3": "keyboard",
        }
        for key, variable in dialog.fields["midi_roles"].roles.items():
            role = next((r for k, r in chosen.items() if key.startswith(k)), "not used")
            variable.set(role)
        shot(app, "settings_devices", dialog.window)
        dialog.close()
    finally:
        app.backend.options = options


def grid_shots(app: App) -> None:
    """The clip launcher: a set below which the APC mini's copy lights the
    clips that play (docked), and the copy in a window of its own."""
    app.backend.stop_all()
    pump(app, 0.3)
    tab = app.tab
    tab.set_text(GRID_SET)
    tab.lint_now()
    app.root.geometry("1180x900+0+0")
    app.settings.setdefault("docked", {})["APC mini mk2"] = True  # first below the code
    app.show_controller.set(True)
    app._controller_toggled()
    for words in ("apc = ", "[groove]", "[hats]", "[bass green]", "[pluck cyan]"):
        line = tab.text.search(words, "1.0").split(".")[0]
        tab.text.mark_set("insert", f"{line}.0")
        app.run(blocks.find_block)
        pump(app, 0.3)
    tab.text.mark_set("insert", "1.0")
    pump(app, 1.0)
    shot(app, "grid")
    app.settings.setdefault("docked", {})["APC mini mk2"] = False
    app._place_controller()
    pump(app, 0.8)
    found = app._windows.get("APC mini mk2")
    if found is not None:
        shot(app, "grid_window", found[0])
    # a group column: d1 and d2 share a column, its fader and its stop button
    app.backend.stop_all()
    pump(app, 0.3)
    tab.set_text(GROUP_SET)
    tab.lint_now()
    for words in ("apc = ", "[groove]", "[hats]", "drums = ", "[run green]", "[arp cyan]"):
        line = tab.text.search(words, "1.0").split(".")[0]
        tab.text.mark_set("insert", f"{line}.0")
        app.run(blocks.find_block)
        pump(app, 0.3)
    pump(app, 1.0)
    found = app._windows.get("APC mini mk2")
    if found is not None:
        shot(app, "grid_groups", found[0])


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="jamcoder-manual-"))
    root = tk.Tk()
    root.geometry("1180x720+0+0")
    app = App(root, StagedBackend, autosave_dir=tmp / "autosave", config_dir=tmp / "config")
    pump(app)
    app.settings["name"] = "ada"  # not the name of whoever takes the pictures
    # the pictures show what they are about: no console (offline it only says
    # "no sound"), and a window no larger than the code needs
    if app.show_console.get():
        app.toggle_console()
    root.geometry("900x500+0+0")
    pump(app)
    tab = app.tab
    tab.set_text(SET)
    tab.lint_now()
    for line in (2, 4, 7, 9):
        tab.text.mark_set("insert", f"{line}.3")
        app.run(blocks.find_block)
        pump(app, 0.1)
    tab.text.mark_set("insert", "9.30")
    pump(app, 1.2)
    for _ in range(40):  # a moment where notes light up in the code
        if len(tab.text.tag_ranges("note")) >= 8:
            break
        pump(app, 0.05)
    shot(app, "window", settle=0.02)

    end = tab.text.index("end-1c")
    tab.text.insert(end, "\ns1 >> p")
    tab.text.mark_set("insert", "end-1c")
    tab.text.focus_force()
    app.complete()
    shot(app, "completion", around=root)
    tab.popup.hide()
    tab.text.delete(end, "end-1c")

    tab.text.mark_set("insert", tab.text.search("800", "1.0") + "+1c")
    app.value_slider()
    shot(app, "slider", around=root)
    app.tab_escape(tab)

    app.command_palette()
    shot(app, "commands", app.palette.window)
    app.palette.close()

    app.snippet_palette()
    app.palette.move(2)  # drums, with the whole list above and below
    pump(app, 0.2)
    shot(app, "snippets", around=root)  # over the code it goes into
    app.palette.close()

    root.geometry("1180x720+0+0")
    pump(app)
    browser_samples(app, tmp)
    app.show_browser("Samples")
    pump(app, 0.5)
    browser = app.browser
    browser.chars.selection_set(f"c{browser._keys.index('x')}")
    pump(app, 0.1)
    browser.files.selection_set("1")
    shot(app, "browser", browser.window)
    app.browser.close()
    app.save_scene()
    app.scene_palette()
    shot(app, "scenes", app.palette.window)
    app.palette.close()

    app.toggle_projection()
    pump(app, 1.0)
    shot(app, "projection", app.projection.window)
    root.geometry("1180x1000+0+0")  # a dialog is never taller than the main window
    pump(app)
    dialog = app.projection_settings()
    shot(app, "projection_settings", dialog.window)
    dialog.close()
    root.geometry("1180x720+0+0")
    pump(app)
    stage_shot(app, WALLPAPER)
    app.toggle_projection()

    dialog = app.show_settings()
    shot(app, "settings", dialog.window)
    dialog.close()
    devices_shot(app)

    app.show_keyboard()
    shot(app, "keyboard", app.keyboard_window.window)
    app.keyboard_window.close()

    # the controller is in a picture only where it is the subject, with code that uses it
    app.backend.stop_all()  # the players of the first set give up their channels
    pump(app, 0.3)
    tab.set_text(CONTROLLER_SET)
    for line in (6, 9, 12):
        tab.text.mark_set("insert", f"{line}.3")
        app.run(blocks.find_block)
        pump(app, 0.1)
    tab.lint_now()
    tab.text.mark_set("insert", "12.0")
    app.toggle_controller()  # without a device it is hidden until F6
    pump(app, 0.8)
    shot(app, "controller")
    if app.show_controller.get():
        app.toggle_controller()
    grid_shots(app)
    app.close(force=True)
    session_shot(tmp)


SHARED = """\
Clock.bpm = 124

d1 >> play("x-o-", amp=0.9)

d2 >> play("  * ", room=0.3)

b1 >> bass([0, 0, 3, 4], dur=1/2, lpf=800)

p1 >> pluck([0, 2, 4, 7], dur=1/4, echo=0.5)
"""


def session_shot(tmp: Path) -> None:
    """Two JamCoders in one session, side by side: each sees what the other
    has selected, with a name tag at the other's cursor."""
    from PIL import Image

    def start(name: str) -> App:
        root = tk.Tk()
        app = App(root, StagedBackend, autosave_dir=tmp / name / "a", config_dir=tmp / name / "c")
        root.geometry("700x400+0+0")
        app.settings["name"] = name
        app.toggle_console()  # the picture is about the text
        return app

    ada, bea = start("ada"), start("bea")

    def both(seconds: float) -> None:
        deadline = time.time() + seconds
        while time.time() < deadline:
            ada.root.update()
            bea.root.update()
            time.sleep(0.005)

    def select(app: App, start_index: str, end_index: str) -> None:
        text = app.tab.text
        text.focus_force()
        text.tag_add("sel", start_index, end_index)
        text.mark_set("insert", end_index)
        text.event_generate("<<Selection>>")
        text.event_generate("<KeyRelease>")
        both(0.6)

    both(0.3)
    ada.tab.set_text(SHARED)
    host = ada.host_session(port=0, name="ada", bind="127.0.0.1")
    both(0.5)
    bea.join_session("127.0.0.1", host.port, host.token, name="bea")
    both(1.5)
    shared = bea.tab
    bea.notebook.select(bea.tabs[0])  # her empty start tab is not part of the picture
    bea.close_tab()
    bea.notebook.select(shared)
    both(0.3)
    bea.tab.text.insert("end-1c", "\nl1 >> pluck([4, 2, 0], dur=2, oct=6)\n")
    both(0.6)
    select(ada, "7.0", "7.42")
    select(bea, "11.0", "11.36")
    both(1.0)
    parts = []
    for app in (ada, bea):
        path = tmp / f"{app.settings['name']}.png"
        app.root.lift()  # the picture is taken from the screen: nothing may cover it
        app.root.focus_force()
        both(0.6)
        app.screenshot(str(path))
        parts.append(Image.open(path).convert("RGB"))
    gap = 16
    width = sum(part.width for part in parts) + gap
    picture = Image.new("RGB", (width, max(part.height for part in parts)), "white")
    picture.paste(parts[0], (0, 0))
    picture.paste(parts[1], (parts[0].width + gap, 0))
    picture.save(OUT / "session.png")
    print("wrote docs/images/session.png")
    bea.close(force=True)
    ada.close(force=True)


if __name__ == "__main__":
    main()
