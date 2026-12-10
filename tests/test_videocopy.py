"""Light copies of videos (ffmpeg stood in for, or real when it is there)."""

import shutil
import time

import pytest

from jamcoder import videocopy


def test_a_copy_is_as_high_as_the_place_needs():
    assert videocopy.height_for(300) == 360 and videocopy.height_for(361) == 540
    assert videocopy.height_for(5000) == 1080
    assert videocopy.needed_height((640, 360)) == 360
    assert videocopy.needed_height((1280, 300)) == 720  # wide: 16:9 must cover the width
    assert videocopy.needed_height((300, 640), rotate=90) == 360  # turned: 640 wide


def test_the_name_changes_with_the_file_the_size_and_the_rate(tmp_path):
    video = tmp_path / "a.mp4"
    video.write_bytes(b"x")
    one = videocopy.copy_name(str(video), 360, 15)
    assert one != videocopy.copy_name(str(video), 720, 15)
    assert one != videocopy.copy_name(str(video), 360, 10)
    video.write_bytes(b"xy")
    assert one != videocopy.copy_name(str(video), 360, 15)
    assert videocopy.copy_name(str(tmp_path / "gone.mp4"), 360, 15) is None


def wait(condition, seconds=10.0):
    deadline = time.monotonic() + seconds
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.02)
    return condition()


def test_the_original_plays_until_the_copy_is_made(tmp_path):
    video = tmp_path / "a.mp4"
    video.write_bytes(b"x")
    made = []

    def runner(args):
        made.append(args)
        open(args[-1], "wb").close()  # ffmpeg wrote it
        return ""

    copies = videocopy.Copies(tmp_path / "cache", program="ffmpeg", runner=runner)
    assert copies.path(str(video), 300, 15) == str(video)  # started, not ready
    assert wait(lambda: copies.path(str(video), 300, 15) != str(video))
    copy = copies.path(str(video), 300, 15)
    assert copy.endswith(".mp4") and "cache" in copy and len(made) == 1
    assert "scale=-2:'min(360,ih)':flags=bilinear,fps=15" in made[0]
    assert not list((tmp_path / "cache").glob(".*"))  # no part left


def test_a_failed_copy_is_not_tried_again_and_without_ffmpeg_the_original(tmp_path):
    video = tmp_path / "a.mp4"
    video.write_bytes(b"x")
    calls = []
    copies = videocopy.Copies(tmp_path / "c", program="ffmpeg",
                              runner=lambda a: calls.append(a) or "no codec")  # fmt: skip
    copies.path(str(video), 300, 15)
    assert wait(lambda: not copies.making)
    assert copies.path(str(video), 300, 15) == str(video) and len(calls) == 1
    assert videocopy.Copies(tmp_path / "c", program=None).path(str(video), 300, 15) == str(video)


def test_ffmpeg_makes_a_smaller_slower_copy(tmp_path):
    cv2 = pytest.importorskip("cv2")
    numpy = pytest.importorskip("numpy")
    if shutil.which("ffmpeg") is None:
        pytest.skip("no ffmpeg")
    video = tmp_path / "big.avi"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"MJPG"), 30, (1280, 720))
    for i in range(30):
        writer.write(numpy.full((720, 1280, 3), i * 8, dtype=numpy.uint8))
    writer.release()
    copies = videocopy.Copies(tmp_path / "cache")
    copies.path(str(video), 300, 10)
    assert wait(lambda: not copies.making, 30) and not copies.failed
    capture = cv2.VideoCapture(copies.path(str(video), 300, 10))
    size = (capture.get(cv2.CAP_PROP_FRAME_WIDTH), capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = capture.get(cv2.CAP_PROP_FPS)
    capture.release()
    assert size == (640, 360) and round(fps) == 10
