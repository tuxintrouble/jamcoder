from jamcoder import arg_lines

LINE = '    p1 >> pluck([0, 2], dur=1/2, lpf=var([400, 800], 4)).every(4, "stutter")'
SPREAD = """    p1 >> pluck(
        [0, 2],
        dur=1/2,
        lpf=var([400, 800], 4),
    ).every(4, "stutter")"""


def test_one_argument_a_line_and_back():
    assert arg_lines.toggle(LINE) == SPREAD
    assert arg_lines.toggle(SPREAD) == LINE


def test_strings_and_the_call_after_the_arrow():
    assert arg_lines.toggle('d1 >> play("x-(o), ", sample=2)') == (
        'd1 >> play(\n    "x-(o), ",\n    sample=2,\n)'
    )
    assert arg_lines.toggle("print(1, 2)") == "print(\n    1,\n    2,\n)"  # no arrow: the first


def test_nothing_to_do():
    assert arg_lines.toggle("Clock.bpm = 120") is None
    assert arg_lines.toggle("p1.stop()") is None  # no arguments
    commented = "p1 >> pluck(\n    [0],  # the notes\n    dur=1,\n)"
    assert arg_lines.toggle(commented) is None  # joined, the comment would eat the rest


def test_the_statement_around_a_line():
    lines = ["Clock.bpm = 120", *SPREAD.split("\n"), "", "d1 >> play('x')"]
    assert arg_lines.statement(lines, 3) == (2, 6)
    assert arg_lines.statement(lines, 2) == (2, 6)
    assert arg_lines.statement(lines, 1) == (1, 1)
    assert arg_lines.statement(lines, 8) == (8, 8)


def test_fold_long_folds_only_a_long_line_of_one_statement():
    long = "p1 >> pluck([0, 2, 4, 7], dur=1/2, amp=0.8, lpf=1500, room=0.4)"
    folded = arg_lines.fold_long([long], 1, 40)
    assert folded == (1, arg_lines.toggle(long)) and "\n" in folded[1]
    assert arg_lines.fold_long([long], 1, 80) is None  # short enough
    assert arg_lines.fold_long([long], 1, 0) is None  # no line length: off
    spread = arg_lines.toggle(long).split("\n")
    assert arg_lines.fold_long(spread, 1, 10) is None  # spread already
    assert arg_lines.fold_long(["# " + "x" * 60], 1, 40) is None  # no call
    assert arg_lines.fold_long([long], 2, 40) is None
