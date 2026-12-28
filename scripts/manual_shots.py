"""Take the pictures of the user manual (docs/manual.md) from the running
IDE, offline, so they can be made again whenever the IDE changes:

    scripts/headless.sh .venv/bin/python scripts/manual_shots.py

Needs ImageMagick's `import` and Pillow. Writes to docs/images/.
"""

from __future__ import annotations

import math
import random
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
b1 >> bass([0, 0, 3, 4], dur=[1, 1/2, 2], lpf=800, amp=0.2)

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
    print(f"wrote {path}")


def until_lit(app: App, marks: int = 8) -> None:
    """A moment where that many places (names and notes) light up in the code."""
    for _ in range(80):
        if len(app.tab.lit()) >= marks:
            break
        pump(app, 0.05)


GRID_SET = """\
d1 >> play("x   ", sample=2)  # [kick]

d2 >> play("  - ", amp=0.4)  # [hat]

b1 >> bass([0, 0, 0, -2], dur=2, amp=0.2)  # [bass]

p1 >> pluck([0, 4, 7, 4], amp=0.3)  # [pluck]

d1 >> play("x-o-x-o-", sample=2)  # [groove]

d2 >> play("[--]-[--]-", amp=0.5)  # [hats]

b1 >> bass([0, 0, 3, 4], dur=1/2, amp=0.2)  # [run]

p1 >> pluck([0, 2, 4, 7], dur=1/4)  # [arp pink]

d1 >> play("x       ", sample=2)  # [one]

b1 >> bass([0, -3], dur=4, amp=0.2)  # [drop]
"""

GROUP_SET = (
    GRID_SET
    + """
drums = Group(d1, d2)  # [strip]
"""
)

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
    launching and the nanoKONTROL2 mixing and playing."""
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
        dialog.pages.select(names.index("Devices"))
        chosen = {  # kind, modes ticked
            "apc mini mk2": ("device", ("Launcher",)),
            "nanokontrol2": ("device", ("Mixer", "Player")),
            "keystation mini 32 mk3": ("keyboard", ()),
        }
        for key, (kind, ticks) in dialog.fields["midi_roles"].roles.items():
            role, modes = next((r for k, r in chosen.items() if key.startswith(k)), ("", ()))
            for mode, tick in ticks.items():
                tick.set(mode in modes)
            kind.set(role or "not used")
        roles_field = dialog.fields["midi_roles"]
        for key, text in (
            ("nanokontrol2", "cc 16 = 87"),
            ("keystation", "note 60"),
        ):
            port = next(k for k in roles_field.roles if k.startswith(key))
            roles_field.heard(port, text)  # what the monitor shows beside each input
        shot(app, "settings_devices", dialog.window)
        dialog.close()
    finally:
        app.backend.options = options


# the three views under the editor: mixer (F2), player view (F6), launcher (F10)
VIEWS_SET = """\
Clock.bpm = 124

d1 >> play("x-o-", amp=0.9)

d1 >> play("x-o[--]", amp=0.9)  # [fill orange]

b1 >> bass([0, 0, 3, 4], dur=1/2, lpf=800, room=0.3, amp=0.2)

p1 >> pluck([0, 2, 4, 7], dur=1/4, echo=0.5)
"""


def note_heights_shot(app: App) -> None:
    """A pattern being typed: the notes typed pale, what plays as a layer
    over them; a plain list below with its chord."""
    tab = app.tab
    end = tab.text.index("end-1c")
    tab.text.insert(end, "\np2 >> pluck(P[0, 2, 4] + [0, 1], dur=1/2)")
    tab.text.mark_set("insert", "end-1c linestart+20c")
    tab.text.see("insert")
    tab.text.focus_force()
    tab.note_heights_follow()
    shot(app, "note_heights", around=app.root)
    from PIL import Image

    text, line = tab.text, int(tab.text.index("insert").split(".")[0])
    top, bottom = text.bbox(f"{line - 2}.0"), text.bbox(f"{line}.end")
    x0 = text.winfo_rootx() - app.root.winfo_rootx()
    y0 = text.winfo_rooty() - app.root.winfo_rooty()
    box = (x0, y0 + top[1] - 4, x0 + bottom[0] + 24, y0 + bottom[1] + bottom[3] + 6)
    path = OUT / "note_heights.png"
    picture = Image.open(path).crop(box)
    picture.resize((picture.width * 2, picture.height * 2), Image.NEAREST).save(path)
    tab.heights.hide()
    tab.text.delete(end, "end-1c")


def record_shot(app: App) -> None:
    """The recording window while a recording runs (sound, named gig)."""
    app.settings.update(record_format="flac", record_folder="~/Music/JamCoder")
    app.recorder.kind, app.recorder.started = "sound", time.monotonic() - 754
    app.open_record_window()
    window = app.record_window
    window.name.set("gig")
    window.update()
    pump(app, 0.3)
    shot(app, "record_window", window.window)
    app.recorder.kind = None
    window.close()


def looper_shot(app: App) -> None:
    """The looper with its input moving and a take of four bars of drums."""
    import math

    from jamcoder.audio_file import Sound, outline

    window = app.show_looper()
    window.gain.set(4.0)
    window.monitor.set(True)
    window.fx.set("lpf=2000, room=0.3")
    window._gain_moved()
    pump(app, 0.6)
    hits = [math.sin(i / 3) * math.exp(-(i % 750) / 90) * (1 if (i // 750) % 2 else 0.6)
            for i in range(12000)]  # fmt: skip
    lows, highs = outline(hits, 2400)
    code = 'l1 >> loop("rec/take1", dur=16, tempo=120, lpf=2000, room=0.3)'
    window.show_take({"sample": "rec/take1", "beats": 16.0, "bar": 4.0, "code": code},
                     Sound("take1.wav", 8.0, 1500, 1, lows, highs))  # fmt: skip
    window.state_text.set("rec/take1 saved")
    shot(app, "looper", window.window)
    window.close()


def sample_shot(app: App) -> None:
    """The sample editor: a bar of drums in four slices, shuffled, one backwards, the last
    left out."""
    import math

    from jamcoder import sample_edit as se
    from jamcoder.audio_file import Sound, outline
    from jamcoder.sample_window import SampleWindow

    hits = [math.sin(i / (2 + (i // 1500) % 3)) * math.exp(-(i % 1500) / 160)
            for i in range(12000)]  # fmt: skip
    lows, highs = outline(hits, 2400)
    sound = Sound("take1.wav", 4.0, 3000, 1, lows, highs)
    window = SampleWindow(app.root, app.theme, lambda cut: None, lambda *a: None,
                          lambda cut: None, lambda: None, lambda: None, lambda: None)  # fmt: skip
    cut = se.Cut(8.0, 120.0, 0.0, 8.0, 4, (0, 2, 2, None), (False, False, True, False))
    window.show("rec/take1", sound, cut, "l1", dirty=True)
    window.window.geometry("1080x260")
    pump(app, 0.5)
    shot(app, "sample_editor", window.window)
    window.window.destroy()


def piano_shot(app: App) -> None:
    """The piano roll: a bass line with a chord, an octave jump and pan."""
    from jamcoder import piano_edit as pe
    from jamcoder.piano_window import PianoWindow

    nothing = lambda *a: None  # noqa: E731
    window = PianoWindow(app.root, app.theme, nothing, nothing, nothing, nothing, cue=nothing)
    code = (
        "p1 >> pluck([0, 4, (2, 4), 7, 5, 4], dur=[1, 1/2, 1, 1/2, 1/2, 1/2], "
        "sus=[1/2, 1/2, 1, 1/4, 1/2, 1/2], amp=[1, 0.6, 0.9, 0.7, 0.8, 0.6])"
    )
    roll = pe.parse(pe.find(code, 1))
    window.show(roll, "p1", [0, 2, 4, 5, 7, 9, 11], 0, 5, "major")
    window.window.geometry("960x360")
    pump(app, 0.5)
    window._select([n for n in window.roll.notes if n.start >= 2.5])  # two selected
    pump(app, 0.2)
    shot(app, "piano_roll", window.window)
    window._select([])
    code = "p1 >> pluck([0, 1.5, 2, 4, (0, 4)], dur=[1/2, 1/2, 1, 1, 1])"
    window.show(pe.parse(pe.find(code, 1)), "p1", [0, 2, 4, 5, 7, 9, 11], 0, 5, "major")
    window.set_scales({"major": [0, 2, 4, 5, 7, 9, 11], "minor": [0, 2, 3, 5, 7, 8, 10],
                       "chromatic": list(range(12))})  # fmt: skip
    window.window.geometry("960x420")
    pump(app, 0.3)
    window._explain(pe.Fraction(3, 2))
    pump(app, 0.2)
    shot(app, "piano_keys", window.window)
    window.window.destroy()


VISUALS = """\
d1 >> play("x-o-", sample=2)  # [punchcard]

b1 >> bass([0, 0, 3, 4], dur=1/2, lpf=600, amp=0.2)  # [scope]

# [punchcard names spectrum p2]
p2 >> pluck(PRand(8), dur=1/4, oct=6)

k1 >> pads([(0, 2, 4), (3, 5, 7)], dur=4)  # [keyboard level]
"""


class HandFed(StagedBackend):
    """Its notes and sound come from visuals_shot."""

    def beat_events(self, beat: int) -> list:
        fed = ("notes", "spectrum", "scope", "levels")
        return [e for e in super().beat_events(beat) if e[0] not in fed]


def visuals_shot(tmp: Path) -> None:
    """A picture of each kind at its player's line, while four players play: the
    notes and the sound are made up here, in real time."""
    root = tk.Tk()
    tk._default_root = root
    app = App(root, HandFed, autosave_dir=tmp / "v" / "a", config_dir=tmp / "v" / "c")
    root.geometry("960x600+0+0")  # no larger than the code needs
    if app.show_console.get():
        app.toggle_console()
    tab = app.tab
    pump(app)  # the backend has told its players, none
    tab.set_text(VISUALS)
    tab.lint_now()
    app.player_states = {name: {"name": name} for name in ("d1", "b1", "k1", "p2")}
    app._players_changed()
    beat, latency = 0.5, 0.25
    chance = random.Random(2)
    plays = {  # the length of a note, what the nth one sends, its lowest band
        "d1": (0.5, lambda n: [[0, 0.5, "x-o-"[n % 4]]], 3),
        "b1": (0.5, lambda n: [[0, 0.5, (36, 36, 41, 43)[n % 4]]], 5),
        "k1": (4, lambda n: [[0, 4, note] for note in ((60, 64, 67), (65, 69, 72))[n % 2]], 11),
        "p2": (0.25, lambda n: [[0, 0.25, 72 + chance.choice((0, 2, 4, 5, 7, 9, 11))]], 15),
    }
    sent = dict.fromkeys(plays, 0)
    start, heard = time.monotonic(), 0.0
    while (now := (time.monotonic() - start) / beat) < 24:
        items = []
        for name, (length, parts, _) in plays.items():
            while sent[name] * length <= now + latency / beat:
                n = sent[name]
                sent[name] = n + 1
                items.append({"player": name, "n": n, "beat": n * length, "parts": parts(n),
                              "sec": length * beat})  # fmt: skip
        if items:
            app._dispatch("notes", {"items": items, "latency": latency})
        if now - heard > 0.1:
            heard = now
            spectra = {}
            for name, (length, _, low) in plays.items():
                loud, top = 95 * (1 - now / length % 1 * 0.6), low + int(now / length) % 4
                spectra[name] = [max(0, int(loud - 9 * abs(b - top))) for b in range(24)]
            app._dispatch("spectrum", {"spectra": spectra})
            turns = [k / 127 * 4 * math.pi for k in range(128)]  # a saw without its highs
            saw = [sum(math.sin(n * x) / n for n in range(1, 6)) for x in turns]
            app._dispatch("scope", {"waves": {"b1": [round(54 * v) for v in saw]}})
            swell = min(1.0, now % 4) * (1 - now % 4 / 5)  # a chord comes and goes
            rms = 0.02 + 0.3 * swell
            app._dispatch("levels", {"levels": {"k1": [rms * chance.uniform(1.5, 2.2), rms]}})
        root.update()
        time.sleep(0.003)
    shot(app, "visuals", settle=0.02)
    app.close(force=True)


def beat_shot(app: App) -> None:
    """The beat editor: kick, snare, hi-hats split in two, a clap, the amp row."""
    from jamcoder import beat_edit as be
    from jamcoder.beat_window import BeatWindow

    nothing = lambda *a: None  # noqa: E731
    window = BeatWindow(app.root, app.theme, nothing, nothing, nothing, nothing, cue=nothing,
                        pick=nothing)  # fmt: skip
    beat = be.parse("<x...x.x.><..|o2|...|o2|.><[--].[--].[--].[--].><.......*>",
                    {"amp": [1, 0.6, 0.9, 0.6, 1, 0.6, 0.9, 0.7]})  # fmt: skip
    window.show(beat, 0.5, "d1")
    window.window.geometry("760x320")
    pump(app, 0.5)
    shot(app, "beat_editor", window.window)
    window.window.destroy()


def arp_shot(app: App) -> None:
    """The keyboard with the arpeggiator on and a chord held."""
    window = app.keyboard_window
    window.toggle_arp()
    window.arp_pattern.set("up-down")
    window.arp_octaves.set("2")
    window._arp_changed()
    for note in (60, 64, 67):
        window._note(note, True)
    shot(app, "keyboard_arp", window.window)
    for note in (60, 64, 67):
        window._note(note, False)
    window.toggle_arp()


def try_synths_shot(app: App) -> None:
    """Try synths on the bass line, with the list of synths over the code."""
    tab = app.tab
    tab.text.mark_set("insert", "7.3")
    tab.text.focus_force()
    app.try_synths()
    pump(app, 0.5)
    picker = app.sound_picker
    if picker is not None:
        picker.move(2)  # a few down, playing that one
    shot(app, "try_synths", around=app.root)
    if app.sound_picker is not None:  # Esc in the list, where the focus is
        app.sound_picker.cancel()
    pump(app)


def bounce_shot(app: App) -> None:
    """The bounce window for drums and bass, while it records."""
    tab = app.tab
    tab.text.tag_add("sel", "2.0", "7.end")
    window = app.open_bounce()
    deadline = time.time() + 5
    while not window.target.get() and time.time() < deadline:
        pump(app, 0.1)
    window.dur.set("8")
    window._changed()
    pump(app, 0.5)
    window.go()
    deadline = time.time() + 20
    while "recording" not in window.said.get() and time.time() < deadline:
        pump(app, 0.1)
    pump(app, 1.0)
    shot(app, "bounce", window.window, settle=0.05)
    window.cancel()
    pump(app, 0.3)
    window.close()
    tab.text.tag_remove("sel", "1.0", "end")


def theme_shot(app: App) -> None:
    """The theme maker with colours from a photo: a KDE wallpaper where there is
    one (only its colours are in the picture), else the recipe as it opens."""
    import glob

    app.show_theme_maker()
    pump(app, 0.5)
    maker = app.theme_maker
    maker.name.set("honeywave")
    found = sorted(glob.glob("/usr/share/wallpapers/Honeywave/contents/images/*"))
    if found:
        maker.from_photo(found[0])
    shot(app, "theme_maker", maker.window)
    maker.cancel()
    pump(app)


def view_shots(app: App) -> None:
    """Mixer, Player, Controls and launcher with the Showcase example playing
    its scene "groove", a nanoKONTROL2 in the mode controls."""
    if app.show_console.get():
        app.toggle_console()
    app.root.geometry("1180x760+0+0")
    app.root.event_generate("<Motion>", warp=True, x=2, y=2)  # no tooltip under the pointer
    tab = app.tab
    tab.set_text((PROJECT / "src/jamcoder/learn/examples/showcase.py").read_text())
    tab.lint_now()
    pump(app, 0.2)
    first = tab.text.search("Clock.bpm", "1.0").split(".")[0]
    tab.text.mark_set("insert", f"{first}.0")
    app.run(blocks.find_block)
    app.launch_scene(2)  # the groove
    pump(app, 0.5)
    app.device_mode_heard({"device": "nanoKONTROL2", "mode": "controls"})
    app.settings["controls_layout"] = "pages"  # one page, the device's frame round it
    line = tab.text.search("b1 >> bass([0, 0, 3", "1.0").split(".")[0]
    tab.text.mark_set("insert", f"{line}.0")  # Player shows b1
    tab._cursor_moved()
    for name in ("mixer", "player", "controls", "launcher"):
        app.show_control_view(name)
        pump(app, 0.3)
        tab.text.yview(f"{int(line) - 6}.0")  # the scene that plays, round the cursor
        pump(app, 1.0)
        until_lit(app)
        shot(app, f"view_{name}", settle=0)
    # the scenes: the groove's heading and blocks above, the break's heading below
    app.root.geometry("1180x940+0+0")  # the virtual screen is 1000 high
    head = tab.text.search("# [scene groove]", "1.0").split(".")[0]
    tab.text.mark_set("insert", f"{head}.0")
    pump(app, 0.3)
    tab.text.yview(f"{int(head) - 1}.0")
    pump(app, 1.0)
    until_lit(app)
    shot(app, "launcher_scenes", settle=0)
    app._close_control_views()
    app.device_mode_heard({"device": "nanoKONTROL2", "mode": ""})
    app.backend.stop_all()
    app.root.geometry("960x500+0+0")


def sequence_shot(app: App) -> None:
    """The sequence view with the arranging lesson playing: the plan of its
    afters, the line in the verse."""
    app.root.geometry("1180x760+0+0")
    app.root.event_generate("<Motion>", warp=True, x=2, y=2)
    tab = app.tab
    tab.set_text((PROJECT / "src/jamcoder/learn/tutorials/12_arranging.py").read_text())
    tab.lint_now()
    first = tab.text.search("Clock.bpm", "1.0").split(".")[0]
    tab.text.mark_set("insert", f"{first}.0")
    app.run(blocks.find_block)
    app.show_control_view("sequence")
    pump(app, 0.5)
    app.play_sequence()
    deadline = time.time() + 30
    while time.time() < deadline and (app.sequence_view._data.get("now") or 0) < 10:
        pump(app, 0.1)  # into the verse
    head = tab.text.search("[scene verse]", "1.0").split(".")[0]
    tab.text.yview(f"{int(head) - 1}.0")
    pump(app, 0.5)
    shot(app, "view_sequence", settle=0)
    app.leave_sequence()
    app._close_control_views()
    app.backend.stop_all()
    app.root.geometry("960x500+0+0")


def grid_shots(app: App) -> None:
    """The clip launcher (F8): a set above it, the clips that play lit;
    then in a window of its own, and with a group column."""
    app.backend.stop_all()
    pump(app, 0.3)
    tab = app.tab
    tab.set_text(GRID_SET)
    tab.lint_now()
    app.root.geometry("1180x900+0+0")

    def play(*marks: str) -> None:
        for words in marks:
            line = tab.text.search(words, "1.0").split(".")[0]
            tab.text.mark_set("insert", f"{line}.0")
            app.run(blocks.find_block)
            pump(app, 0.3)

    play("[groove]", "[hats]", "[bass]", "[pluck]")
    tab.text.mark_set("insert", "1.0")
    app.show_control_view("launcher")
    pump(app, 1.0)
    shot(app, "grid")
    app._close_control_views()
    app.settings["views_window"] = True  # the launcher in a window of its own
    app.show_control_view("launcher")
    app._views_win.geometry("760x330+0+0")
    pump(app, 1.0)
    # a group column: d1 and d2 share a column, its fader and its stop button
    app.backend.stop_all()
    pump(app, 0.3)
    tab.set_text(GROUP_SET)
    tab.lint_now()
    play("drums = ", "[groove]", "[hats]", "[run]", "[arp pink]")
    pump(app, 1.0)
    shot(app, "grid_groups", app._views_win)
    app._close_control_views()
    app.settings["views_window"] = False
    app.root.geometry("960x500+0+0")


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
    root.geometry("960x500+0+0")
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
    until_lit(app)
    shot(app, "window", settle=0.02)

    end = tab.text.index("end-1c")
    tab.text.insert(end, "\ns1 >> p")
    tab.text.mark_set("insert", "end-1c")
    tab.text.focus_force()
    app.complete()
    shot(app, "completion", around=root)
    tab.popup.hide()
    tab.text.delete(end, "end-1c")

    note_heights_shot(app)

    tab.text.mark_set("insert", tab.text.search("800", "1.0") + "+1c")
    app.value_slider()
    shot(app, "slider", around=root)
    app.tab_escape(tab)

    app.snippet_palette()
    app.palette.move(7)  # drums, with the whole list above and below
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
    app.show_browser("Synths")  # the synths with their load, below the presets of one
    browser.synths.selection_set("pads")
    pump(app, 0.1)
    browser._to_presets()
    shot(app, "browser_synths", browser.window)
    app.browser.close()
    app.save_scene()
    app.scene_palette()
    shot(app, "scenes", app.palette.window)
    app.palette.close()

    # the projection's picture is a real one (projection_video.png: code, Markdown,
    # the camera): only its settings are taken here
    app.toggle_projection()
    pump(app, 1.0)
    root.geometry("1180x560+0+0")  # a dialog is never taller than the main window
    pump(app)
    dialog = app.projection_settings()
    shot(app, "projection_settings", dialog.window)
    dialog.close()
    root.geometry("1180x720+0+0")
    pump(app)
    app.toggle_projection()

    dialog = app.show_settings()
    shot(app, "settings", dialog.window)
    dialog.close()
    theme_shot(app)
    devices_shot(app)

    try_synths_shot(app)
    bounce_shot(app)

    app.show_keyboard()
    shot(app, "keyboard", app.keyboard_window.window)
    arp_shot(app)
    app.keyboard_window.close()
    looper_shot(app)
    record_shot(app)
    sample_shot(app)
    beat_shot(app)
    piano_shot(app)

    view_shots(app)
    sequence_shot(app)
    grid_shots(app)
    app.close(force=True)
    visuals_shot(tmp)
    session_shot(tmp)


SHARED = """\
Clock.bpm = 124

d1 >> play("x-o-", amp=0.9)

d2 >> play("  * ", room=0.3)

b1 >> bass([0, 0, 3, 4], dur=1/2, lpf=800, amp=0.2)

p1 >> pluck([0, 2, 4, 7], dur=1/4, echo=0.5)
"""


def session_shot(tmp: Path) -> None:
    """Two JamCoders in one session, side by side: each sees what the other
    has selected, with a name tag at the other's cursor."""
    from PIL import Image

    def start(name: str) -> App:
        root = tk.Tk()
        tk._default_root = root  # two windows in one program: each its own variables
        app = App(root, StagedBackend, autosave_dir=tmp / name / "a", config_dir=tmp / name / "c")
        root.geometry("780x400+0+0")
        app.settings["name"] = name
        app.toggle_console()  # the picture is about the text
        return app

    ada, bea = start("ada"), start("bea")
    ada.settings["session_ask"] = False  # nobody is there to let bea in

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
