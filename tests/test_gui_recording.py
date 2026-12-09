"""GUI tests, File > Record sound / Record video (FakeBackend: silence).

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
    press(app, "F12")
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


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_record_video_of_the_projection_with_sound(app, tmp_path):
    app.settings.update(record_folder=str(tmp_path), record_format="flac", record_fps=15)
    app.recorder.toggle_video()
    assert app.projection is not None  # opened for it
    assert app.recorder.video.parent == tmp_path / ".parts"  # the parts, out of sight
    pump(app, 2.0)
    app.projection.window.event_generate("<Shift-F12>")  # stopped from the projection
    pump(app, 0.1)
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
    app.recorder.toggle_video()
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
