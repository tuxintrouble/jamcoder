from jamcoder.indent import after_return, backspace


def test_return_keeps_and_adds_indentation():
    assert after_return("p1 >> pluck([0])") == ""
    assert after_return("    x = 1") == "    "
    assert after_return("def drop():") == "    "
    assert after_return("    if x:  # why") == "        "
    assert after_return("p1 >> pluck(") == "    "
    assert after_return("p1 >> pluck([0, 2],") == "    "
    assert after_return("    dur=1,") == "    "
    assert after_return("    dur=1)") == ""  # the call is closed
    assert after_return('print("a: (")') == ""  # brackets and colons in strings do not count
    assert after_return("    ") == ""  # a line of blanks ends the block


def test_backspace_goes_back_one_step_in_the_indentation():
    assert backspace("        ") == 4 and backspace("      ") == 2 and backspace(" ") == 1
    assert backspace("    x") == 1 and backspace("") == 1


def test_tabs_stay_tabs():
    assert after_return("\tif x:") == "\t\t"
    assert after_return("\t\tx = 1") == "\t\t"
    assert after_return("\t\t)") == "\t"


def test_lines_go_in_and_out_one_step():
    from jamcoder.indent import shift_lines

    lines = ["def bass():", "    b1 >> bass([0])", "", "  p1.stop()"]
    assert shift_lines(lines) == [
        "    def bass():",
        "        b1 >> bass([0])",
        "",
        "      p1.stop()",
    ]
    assert shift_lines(lines, out=True) == ["def bass():", "b1 >> bass([0])", "", "p1.stop()"]
    assert shift_lines(["\tx = 1", "y = 2"]) == ["\t\tx = 1", "\ty = 2"]
    assert shift_lines(["\tx = 1"], out=True) == ["x = 1"]


def test_comments_go_on_and_off_together():
    from jamcoder.indent import toggle_comments

    block = ["def drop():", "    b1 >> bass([0])", "", "    p1.stop()"]
    commented, on = toggle_comments(block)
    assert on and commented == ["# def drop():", "#     b1 >> bass([0])", "", "#     p1.stop()"]
    assert toggle_comments(commented) == (block, False)  # and back
    inner = ["    b1 >> bass([0])", "        x = 1"]
    assert toggle_comments(inner)[0] == ["    # b1 >> bass([0])", "    #     x = 1"]
    mixed = ["# d1 >> play('x')", "p1 >> pluck()"]  # not all comments: all become comments
    assert toggle_comments(mixed) == (["# # d1 >> play('x')", "# p1 >> pluck()"], True)
    assert toggle_comments(["#x"]) == (["x"], False)
    assert toggle_comments(["", "  "]) == (["", "  "], False)
