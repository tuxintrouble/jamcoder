from jamcoder.splash import centred, corner_rows


def test_round_corners_as_rows():
    rows = corner_rows(100, 60, 10)
    assert len(rows) == 21  # ten rows at the top, ten at the bottom, the middle
    assert rows[-1] == (0, 10, 100, 40)
    top = rows[0]
    assert top[1] == 0 and 0 < top[0] <= 10 and top[2] == 100 - 2 * top[0]
    insets = [row[0] for row in rows[:-1:2]]
    assert insets == sorted(insets, reverse=True)  # narrowest at the very top
    assert sum(w * h for _, _, w, h in rows) < 100 * 60
    assert corner_rows(100, 60, 0) == [(0, 0, 100, 60)]
    assert all(w > 0 for _, _, w, _ in corner_rows(20, 20, 50))  # radius larger than the window


def test_centred_over_another_window():
    assert centred((0, 0, 1920, 1080), 520, 250) == (700, 415)
    assert centred((2100, 140, 1200, 800), 520, 250) == (2440, 415)  # second screen
    assert centred((50, 50, 400, 200), 520, 250) == (-10, 25)  # smaller window: still its middle
