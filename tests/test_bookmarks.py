from jamcoder import bookmarks


def test_jumps_go_round():
    lines = [12, 3, 30]
    assert bookmarks.step(lines, 1, 1) == 3
    assert bookmarks.step(lines, 12, 1) == 30
    assert bookmarks.step(lines, 30, 1) == 3  # round to the first
    assert bookmarks.step(lines, 12, -1) == 3
    assert bookmarks.step(lines, 3, -1) == 30  # round to the last
    assert bookmarks.step([], 5, 1) is None


def test_kept_per_file():
    settings = {}
    bookmarks.store(settings, "/sets/a.py", [9, 2, 9])
    assert bookmarks.stored(settings, "/sets/a.py") == [2, 9]
    assert bookmarks.stored(settings, "/sets/b.py") == []
    bookmarks.store(settings, "/sets/a.py", [])
    assert settings["bookmarks"] == {}
    assert bookmarks.stored({"bookmarks": {"x": [0, "3", 4]}}, "x") == [4]
    assert bookmarks.stored({"bookmarks": ["broken"]}, "x") == []
