from jamcoder import editing


def test_ctrl_backspace_takes_a_word_or_a_run_of_signs():
    assert editing.word_left("d1 >> pluck", 11) == 6
    assert editing.word_left("d1 >> pluck", 6) == 3  # the blank and >>
    assert editing.word_left("pluck(dur", 9) == 6
    assert editing.word_left("pluck(", 6) == 5
    assert editing.word_left("    ", 4) == 0
    assert editing.word_left("x = 1", 0) == -1  # joins with the line before


def test_ctrl_delete_takes_a_word_forward():
    assert editing.word_right("d1 >> pluck", 0) == 2
    assert editing.word_right("d1 >> pluck", 2) == 5
    assert editing.word_right("ab   ", 2) == 5
    assert editing.word_right("ab", 2) == -1


def test_home_goes_to_the_code_then_to_the_line_start():
    assert editing.smart_home("    d1 >> pluck()", 10) == 4
    assert editing.smart_home("    d1 >> pluck()", 4) == 0
    assert editing.smart_home("    d1 >> pluck()", 0) == 4
    assert editing.smart_home("d1", 2) == 0


def test_lines_move_up_and_down_but_not_past_the_edge():
    lines = ["a", "b", "c", "d"]
    assert editing.move_lines(lines, 1, 2, -1) == ["b", "c", "a", "d"]
    assert editing.move_lines(lines, 1, 2, 1) == ["a", "d", "b", "c"]
    assert editing.move_lines(lines, 0, 0, -1) is None
    assert editing.move_lines(lines, 3, 3, 1) is None


def test_brackets_find_their_partner_outside_strings_and_comments():
    text = 'd1 >> pluck([0, (1, 2)], dur=")")  # (\n'
    pairs = editing.brackets(text)
    assert pairs[11] == 32 and pairs[32] == 11
    assert pairs[12] == 22 and pairs[16] == 21
    assert editing.matching(pairs, text, 16) == (16, 21)  # the bracket after the cursor
    assert editing.matching(pairs, text, 23) == (22, 12)  # else the one before
    assert editing.matching(pairs, text, 3) is None
    assert 36 not in pairs  # in the comment


def test_an_unclosed_bracket_does_not_steal_a_partner():
    pairs = editing.brackets("f([0, 1)")
    assert pairs == {1: 7, 7: 1}


def test_typed_brackets_pair_and_step_over():
    assert editing.typed("(", "d1 >> pluck", "") == "pair"
    assert editing.typed("(", "f", "x") == "plain"  # before a word: alone
    assert editing.typed(")", "f(a", ")") == "over"
    assert editing.typed(")", "f(g(a", ")") == "plain"  # one is missing
    assert editing.typed("]", "x", "") == "plain"
    assert editing.typed('"', "x = ", "") == "pair"
    assert editing.typed('"', 'x = "abc', '"') == "over"
    assert editing.typed("'", "it", "") == "plain"  # it's
    assert editing.typed('"', 'play("x', "") == "plain"  # closes the string


def test_backspace_in_an_empty_pair_and_the_word_at_the_cursor():
    assert editing.empty_pair("f(", ")") and editing.empty_pair('x = "', '"')
    assert not editing.empty_pair("f(", "]") and not editing.empty_pair("", ")")
    assert editing.closing("[") == "]" and editing.closing('"') == '"'
    assert editing.word_at("d1 >> pluck()", 1) == (0, 2)
    assert editing.word_at("d1 >> pluck()", 11) == (6, 11)
    assert editing.word_at("x = 1", 0) is None  # too short
    assert editing.word_at("dur=12", 6) is None  # a number
    assert editing.occurrences("d1 >> x\nd1.stop() # d12", "d1") == [(0, 2), (8, 10)]


def test_pasted_lines_take_the_indentation_of_the_cursor():
    pasted = "d1 >> pluck([0, 1],\n    dur=1)"
    assert editing.reindent(pasted, "    ") == "d1 >> pluck([0, 1],\n        dur=1)"
    assert editing.reindent("    a\n    b\n\n    c", "") == "a\nb\n\nc"
    assert editing.reindent("a\nb", "x = ") == "a\nb"  # after code: as it is
    assert editing.reindent("one line", "    ") == "one line"
    assert editing.kind(" ") == 0 and editing.kind("a") == 1 and editing.kind(">") == 2


def test_the_ruler_setting():
    from jamcoder.settings_dialog import ruler

    assert ruler("80") == 80 and ruler("off") == 0 and ruler("5") == 0 and ruler(None) == 80
