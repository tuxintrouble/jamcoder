"""The camera picture: sizes, cutting, tint, and the feed with a stand-in camera
(the real one is never opened by the tests)."""

import time

import pytest

from jamcoder import camera


def test_sizes_turn_and_the_capture_is_as_small_as_it_can_be():
    assert camera.turned((640, 480), 90) == (480, 640)
    assert camera.turned((640, 480), 180) == (640, 480)
    assert camera.capture_size(camera.View((400, 300))) == (640, 480)
    assert camera.capture_size(camera.View((300, 200))) == (320, 240)
    assert camera.capture_size(camera.View((1920, 1080))) == (1920, 1080)
    assert camera.capture_size(camera.View((4000, 3000))) == (1920, 1080)  # the largest
    # turned: a tall place needs the camera's width as its height
    assert camera.capture_size(camera.View((300, 600), rotate=90)) == (640, 480)  # 480x640
    assert camera.capture_size(camera.View((300, 700), rotate=90)) == (1280, 720)
    assert camera.capture_size(camera.View((300, 700))) == (1280, 720)
    assert camera.capture_size(camera.View((300, 800))) == (1920, 1080)
    assert camera.capture_size(camera.View((300, 200), zoom=200)) == (640, 480)


def test_cover_cuts_the_edges_contain_shows_it_whole():
    box, out = camera.cut((640, 480), (1600, 900), "cover", 100)
    assert out == (1600, 900) and box == (0, 60, 640, 360)  # 16:9 out of 4:3
    box, out = camera.cut((640, 480), (1600, 900), "contain", 100)
    assert out == (1200, 900) and box == (0, 0, 640, 480)
    box, out = camera.cut((640, 480), (640, 480), "cover", 200)
    assert out == (640, 480) and box == (160, 120, 320, 240)  # the middle, twice as big


def test_tint_tables_go_from_black_to_the_colour():
    red, green, blue = camera.tint_tables("#ff8000", 0)
    assert (red[0], green[0], blue[0]) == (0, 0, 0)
    assert (red[255], green[255], blue[255]) == (255, 128, 0)
    red, _, _ = camera.tint_tables("#ffffff", 50)
    assert red[255] == 128
    assert camera.ppm(2, 1, b"\0" * 6) == b"P6 2 1 255\n" + b"\0" * 6


def test_devices_have_names_on_linux(tmp_path, monkeypatch):
    for node, index, name in (("video0", "0", "Webcam"), ("video1", "1", "Webcam"),
                              ("video2", "0", "")):  # fmt: skip
        (tmp_path / node).mkdir()
        (tmp_path / node / "index").write_text(index)
        (tmp_path / node / "name").write_text(name)
    real = camera.Path

    def path(value):
        return tmp_path if value == "/sys/class/video4linux" else real(value)

    monkeypatch.setattr(camera, "Path", path)
    monkeypatch.setattr(camera.sys, "platform", "linux")
    assert camera.devices() == [(0, "Webcam"), (2, "camera 2")]
    monkeypatch.setattr(camera.sys, "platform", "win32")
    assert camera.devices()[0] == (0, "camera 1")


def test_without_opencv_the_feed_says_so():
    feed = camera.Feed(0, camera.View((10, 10)), cv2=None)
    feed.cv2 = None
    feed.error = "camera: needs OpenCV (the extra camera)"
    feed.start()  # does nothing
    assert feed.latest() is None and "OpenCV" in feed.error


cv2 = pytest.importorskip("cv2")
numpy = pytest.importorskip("numpy")


class FakeCapture:
    """Frames of 640x480 BGR, a red left half and a blue right half."""

    def __init__(self):
        self.frame = numpy.zeros((480, 640, 3), dtype=numpy.uint8)
        self.frame[:, :320] = (0, 0, 255)
        self.frame[:, 320:] = (255, 0, 0)
        self.grabs = 0
        self.released = False
        self.sizes = []

    def isOpened(self):
        return True

    def set(self, prop, value):
        self.sizes.append((prop, value))
        return True

    def grab(self):
        self.grabs += 1
        time.sleep(0.002)
        return True

    def retrieve(self):
        return True, self.frame.copy()

    def release(self):
        self.released = True


def test_render_turns_mirrors_cuts_and_tints():
    frame = FakeCapture().frame
    size, rgb = camera.render(cv2, frame, camera.View((64, 48)), None)
    pixels = numpy.frombuffer(rgb, dtype=numpy.uint8).reshape(48, 64, 3)
    assert size == (64, 48)
    assert tuple(pixels[10, 2]) == (255, 0, 0) and tuple(pixels[10, 60]) == (0, 0, 255)  # RGB
    size, rgb = camera.render(cv2, frame, camera.View((64, 48), mirror=True), None)
    pixels = numpy.frombuffer(rgb, dtype=numpy.uint8).reshape(48, 64, 3)
    assert tuple(pixels[10, 2]) == (0, 0, 255)  # mirrored: blue on the left
    size, rgb = camera.render(cv2, frame, camera.View((48, 64), rotate=90), None)
    pixels = numpy.frombuffer(rgb, dtype=numpy.uint8).reshape(64, 48, 3)
    assert size == (48, 64) and tuple(pixels[2, 10]) == (255, 0, 0)  # red now on top
    tables = tuple(numpy.array(t, dtype=numpy.uint8) for t in camera.tint_tables("#00ff00", 0))
    size, rgb = camera.render(cv2, frame, camera.View((64, 48), tint="#00ff00"), tables)
    pixels = numpy.frombuffer(rgb, dtype=numpy.uint8).reshape(48, 64, 3)
    red, green, blue = (int(v) for v in pixels[10, 2])
    assert red == 0 and blue == 0 and green > 0  # only shades of green
    size, rgb = camera.render(cv2, frame, camera.View((64, 48), dim=50), None)
    assert numpy.frombuffer(rgb, dtype=numpy.uint8).max() == 128


def test_the_feed_decodes_only_what_it_shows_and_lets_go_of_the_camera():
    capture = FakeCapture()
    feed = camera.Feed(0, camera.View((32, 24)), fps=10, opener=lambda device: capture)
    feed.start()
    assert cv2.getNumThreads() == 1  # no spinning worker threads
    deadline = time.monotonic() + 2
    while feed.latest() is None and time.monotonic() < deadline:
        time.sleep(0.01)
    serial, size, rgb = feed.latest()
    assert size == (32, 24) and len(rgb) == 32 * 24 * 3
    time.sleep(0.35)
    feed.stop()
    deadline = time.monotonic() + 2
    while not capture.released and time.monotonic() < deadline:
        time.sleep(0.01)
    assert capture.released
    last = feed.latest()[0]
    assert last <= 6  # about 10 a second, though the camera gave far more
    assert capture.grabs > 3 * last
    assert (cv2.CAP_PROP_FRAME_WIDTH, 320) in capture.sizes  # the smallest that covers 32x24


def video(path, frames: int, fps: int = 20):
    """A small video whose frames get brighter: frame i has grey 10 * i."""
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, (64, 48))
    for i in range(frames):
        writer.write(numpy.full((48, 64, 3), 10 * i, dtype=numpy.uint8))
    writer.release()
    return path


def wait(condition, seconds=3.0):
    deadline = time.monotonic() + seconds
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.01)
    return condition()


def grey(feed) -> int:
    return feed.latest()[2][0]


def test_frames_are_shown_evenly_under_the_limit():
    def shown(native, fps, seconds=2):
        count, due = 0, 0.0
        for i in range(int(native * seconds)):
            show, due = camera.frame_shown(i / native, due, fps)
            count += show
        return count / seconds

    assert shown(30, 25) == 25 and shown(30, 30) == 30 and shown(25, 30) == 25
    assert shown(60, 10) == 10 and shown(29.97, 15) == 15


def test_a_video_plays_once_and_keeps_its_last_picture(tmp_path):
    path = video(tmp_path / "once.avi", 10)
    feed = camera.Feed(str(path), camera.View((16, 12)), fps=30, loop=False)
    assert feed.source == str(path) and feed.video
    feed.start()
    try:
        assert wait(lambda: feed.ended)  # 10 frames at 20 a second: half a second
        assert grey(feed) > 70  # the last frames are the brightest
        serial = feed.latest()[0]
        time.sleep(0.3)
        assert feed.latest()[0] == serial and not feed.error  # nothing new, no error
    finally:
        feed.stop()


def test_a_looped_video_starts_again(tmp_path):
    path = video(tmp_path / "loop.avi", 6)
    feed = camera.Feed(str(path), camera.View((16, 12)), fps=30, loop=True)
    feed.start()
    try:
        assert wait(lambda: feed.latest() is not None and grey(feed) > 40)
        assert wait(lambda: grey(feed) < 20)  # back at the dark start
        assert not feed.ended
    finally:
        feed.stop()


def test_a_missing_video_says_so(tmp_path):
    feed = camera.Feed(str(tmp_path / "gone.mp4"), camera.View((16, 12)))
    feed.start()
    try:
        assert wait(lambda: "not found" in feed.error or "no picture" in feed.error)
        assert "gone.mp4" in feed.error
    finally:
        feed.stop()
