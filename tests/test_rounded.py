from jamcoder.rounded import RADIUS, SIZE, check_mark, pixels


def test_a_rounded_box_is_fill_inside_border_round_and_outside_in_the_corners():
    rows = pixels(SIZE, RADIUS, "#ffffff", "#ff0000", "#000000")
    assert len(rows) == SIZE and all(len(row) == SIZE for row in rows)
    middle = SIZE // 2
    assert rows[middle][middle] == "#ffffff"
    assert rows[middle][0] == "#ff0000" and rows[0][middle] == "#ff0000"  # the rim
    assert rows[0][0] == "#000000"  # the corner is round: outside shows
    corner = rows[1][1]  # on the curve: a mix, not a step
    assert corner not in ("#000000", "#ff0000", "#ffffff")


def test_a_tick_darkens_where_it_runs():
    rows = pixels(SIZE, RADIUS, "#ffffff", "#ffffff", "#ffffff")
    check_mark(rows, "#000000")
    inked = sum(cell != "#ffffff" for row in rows for cell in row)
    assert 0 < inked < SIZE * SIZE / 2
