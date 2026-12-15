"""GUI tests, File > Recording… (FakeBackend: silence).

Opt-in, they need a display:
scripts/headless.sh .venv/bin/python -m pytest -m gui
"""

import shutil
import subprocess

import pytest
from gui_helpers import press, pump, shot, until

pytestmark = pytest.mark.gui


def test_record_sound_shows_the_time_and_keeps_a_file(app, tmp_path):
    app.settings.update(record_folder=str(tmp_path), record_format="wav")
    app.recorder.start("sound")
    pump(app, 0.6)
    assert app.recorder.kind == "sound" and app.status_rec.get().startswith("■ stop")
    assert app.rec_button.winfo_ismapped() and app.rec_button.cget("bg") == app.theme["error_bg"]
    shot(app, "recording", app.root)
    app.rec_button.event_generate("<Button-1>")  # the button stops it
    pump(app, 0.1)
    assert app.recorder.kind is None and app.status_rec.get() == ""
    assert app.rec_button.cget("bg") == app.theme["panel"]
    app.recorder.wait()
    files = list(tmp_path.glob("jamcoder-*.wav"))
    assert len(files) == 1 and files[0].stat().st_size > 44
    until(app, lambda: f"recording: {files[0]}" in app.log_text())


def test_the_recording_window_names_the_file_and_shows_the_time(app, tmp_path, monkeypatch):
    from jamcoder import app as app_module
    from jamcoder import dialogs, record_window

    assert record_window.clean_name(" ../set/my gig.flac ") == "my gig"
    assert record_window.clean_name("a:b") == "a_b" and record_window.clean_name("  ") == ""
    assert record_window.clock(5) == "0:05" and record_window.clock(3725) == "1:02:05"
    app.settings.update(record_format="wav")
    app.open_record_window()
    window = app.record_window
    monkeypatch.setattr(dialogs, "open_directory", lambda *a: str(tmp_path))
    window._choose()  # the folder, kept in the settings
    assert app.settings["record_folder"] == str(tmp_path)
    window.name.set("gig")
    window.update()
    assert window.note.get() == f"→ {tmp_path}/gig.wav"
    window.rec()
    pump(app, 0.6)
    assert app.recorder.kind == "sound" and window.time_text.get().startswith("● 0:0")
    assert "disabled" in window.rec_button.state()
    shot(app, "record_window", window.window)
    window.stop()
    pump(app, 0.1)
    assert app.recorder.kind is None and window.time_text.get() == "0:00"
    app.recorder.wait()
    assert (tmp_path / "gig.wav").stat().st_size > 44
    assert window.name.get() == "" and f"last: {tmp_path / 'gig.wav'}" in window.note.get()
    window.rec()  # no name: date and time
    press(app, "Shift-F12")  # the window closes, the recording runs on
    assert app.record_window is None and app.recorder.kind == "sound"
    assert app.status_rec.get().startswith("■ stop")  # the status bar shows it
    asked = []
    monkeypatch.setattr(app_module.prompts, "choose", lambda *a, **k: asked.append(a[2]))
    app.close()  # not while it records: stop it first
    assert asked and "Stop it first" in asked[0] and not app._closed
    assert app.record_window is not None  # opened, to stop it there
    app.record_window.stop()
    app.recorder.wait()
    assert len(list(tmp_path.glob("jamcoder-*.wav"))) == 1
    press(app, "Shift-F12")
    assert app.record_window is None
    press(app, "Shift-F12")
    assert app.record_window is not None


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_record_video_of_the_projection_with_sound(app, tmp_path):
    app.settings.update(record_folder=str(tmp_path), record_format="flac", record_fps=15)
    app.recorder.start("video")
    assert app.projection is not None  # opened for it
    assert app.recorder.video.parent == tmp_path / ".parts"  # the parts, out of sight
    pump(app, 2.0)
    app.projection.window.event_generate("<Shift-F12>")  # the window, from the projection
    pump(app, 0.1)
    assert app.record_window is not None
    app.record_window.stop()
    assert app.recorder.kind is None
    app.recorder.wait()
    videos = list(tmp_path.glob("jamcoder-*.mp4"))
    assert len(videos) == 1, app.log_text()
    assert not list(tmp_path.glob("*.flac")) and not list(tmp_path.glob("*.wav"))
    assert not (tmp_path / ".parts").exists()  # only the video is left
    streams = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0",
         str(videos[0])],
        capture_output=True, text=True, check=True,
    ).stdout.split()  # fmt: skip
    assert sorted(streams) == ["audio", "video"]


def test_closing_the_projection_ends_a_video(app, tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("needs ffmpeg")
    app.settings.update(record_folder=str(tmp_path))
    app.recorder.start("video")
    pump(app, 0.5)
    app.toggle_projection()  # closed
    until(app, lambda: app.recorder.kind is None)
    app.recorder.wait()


def test_new_text_file(app, tmp_path, monkeypatch):
    from jamcoder import dialogs

    press(app, "Control-N")
    pump(app, 0.1)
    tab = app.tab
    assert tab.plain and tab.document.name.endswith(".txt")
    seen = {}

    def save_file(parent, folder, name, types, extension, confirm=None):
        seen.update(types=types, extension=extension)
        return str(tmp_path / "hello.txt")

    monkeypatch.setattr(dialogs, "save_file", save_file)
    assert app.save_as()
    assert seen["extension"] == ".txt" and seen["types"][0][0] == "Text" and tab.plain
