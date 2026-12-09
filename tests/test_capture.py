"""Recording: commands, names and the finishing step (ffmpeg only where it is)."""

import shutil
import subprocess
import wave
from pathlib import Path

import pytest

from jamcoder import capture, recorder

FFMPEG = shutil.which("ffmpeg")


def test_names_and_time():
    assert recorder.elapsed(65).endswith("● rec 1:05") and recorder.elapsed(65).startswith("■ stop")
    assert recorder.elapsed(3725).endswith("● rec 1:02:05")
    assert capture.stamp(0).startswith("jamcoder-19")


def test_names_never_meet_an_older_file(tmp_path):
    wav, kept, base = recorder.names(tmp_path, "flac", now=0)
    assert wav.suffix == ".wav" and kept.suffix == ".flac" and wav.stem == kept.stem == base
    kept.write_text("")
    wav2, kept2, base2 = recorder.names(tmp_path, "flac", now=0)
    assert base2 == f"{base}-2" and not kept2.exists()
    assert capture.free_path(kept) == kept.with_name(f"{base}-2.flac")


def test_folder():
    assert capture.folder("~/x") == Path.home() / "x"
    assert capture.folder("").name == "JamCoder"


def test_grab_commands_per_system(tmp_path):
    out = tmp_path / "v.mkv"
    linux = capture.grab_command("ffmpeg", out, 25, 0x1400144, "P", "linux", ":1")
    assert linux[linux.index("-f") + 1] == "x11grab" and "0x1400144" in linux
    assert ":1" in linux and "-copyts" in linux and linux[-1] == str(out)
    assert "-draw_mouse" in linux  # the pointer query fails under XWayland
    windows = capture.grab_command("ffmpeg", out, 25, 1, "Projection – JamCoder", "win32")
    assert "gdigrab" in windows and "title=Projection – JamCoder" in windows
    assert capture.grab_command("ffmpeg", out, 25, 1, "P", "darwin") is None
    assert capture.can_grab("linux") and not capture.can_grab("darwin")


def test_mux_lays_the_sound_where_it_started(tmp_path):
    v, a, out = tmp_path / "v.mkv", tmp_path / "a.wav", tmp_path / "o.mp4"
    later = capture.mux_command("ffmpeg", v, a, 0.25, out)
    assert later[later.index("-itsoffset") + 1] == "0.250" and "-shortest" in later
    earlier = capture.mux_command("ffmpeg", v, a, -0.5, out)
    assert earlier[earlier.index("-ss") + 1] == "0.500"
    alone = capture.mux_command("ffmpeg", v, None, 0, out)
    assert "-map" not in alone and alone[-1] == str(out)


def silence(path: Path, seconds: float) -> None:
    with wave.open(str(path), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(44100)
        out.writeframes(bytes(4 * int(seconds * 44100)))


def test_without_ffmpeg_the_wav_stays(tmp_path):
    wav = tmp_path / "a.wav"
    silence(wav, 0.2)
    said = []
    capture.finish(None, wav, tmp_path / "a.flac", None, None, None, said.append)
    assert wav.exists() and "no ffmpeg" in said[0]
    capture.finish(None, tmp_path / "gone.wav", None, None, None, None, said.append)
    assert "no sound file" in said[-1]


@pytest.mark.skipif(not FFMPEG, reason="needs ffmpeg")
def test_sound_converted_and_laid_under_a_picture(tmp_path):
    wav, flac = tmp_path / "a.wav", tmp_path / "a.flac"
    silence(wav, 1.0)
    video = tmp_path / "v-picture.mkv"
    subprocess.run(
        [FFMPEG, "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25",
         "-t", "1", "-c:v", "libx264", "-preset", "ultrafast", str(video)],
        check=True,
    )  # fmt: skip
    said = []
    out = tmp_path / "a.mp4"
    capture.finish(FFMPEG, wav, flac, video, out, None, said.append)
    assert said == [f"recording: {out}", f"recording: {flac}"]
    assert flac.exists() and not wav.exists() and not video.exists()
    streams = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0",
         str(out)],
        capture_output=True, text=True, check=True,
    ).stdout.split()  # fmt: skip
    assert sorted(streams) == ["audio", "video"]
