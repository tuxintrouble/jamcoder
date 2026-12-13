from jamcoder.blocks import Block, find_block, line_at, whole

TEXT = "Clock.bpm = 120\n\nd1 >> play('x-o-')\nd2 >> play('  * ')\n\n   \nb1 >> acidbass([0,3])"


def test_block_in_middle():
    b = find_block(TEXT, 4)
    assert (b.first_line, b.last_line) == (3, 4)
    assert b.code == "d1 >> play('x-o-')\nd2 >> play('  * ')"


def test_first_and_last_block():
    assert find_block(TEXT, 1).code == "Clock.bpm = 120"
    assert find_block(TEXT, 7).first_line == 7


def test_blank_lines_give_none():
    assert find_block(TEXT, 2) is None
    assert find_block(TEXT, 6) is None  # whitespace-only counts as blank
    assert find_block(TEXT, 99) is None


def test_line_at():
    assert line_at(TEXT, 3).code == "d1 >> play('x-o-')"
    assert line_at(TEXT, 2) is None


def test_from_block_to_block():
    from jamcoder.blocks import block_starts, neighbour_block

    text = "a\nb\n\n\nc\n  \nd\ne"
    assert block_starts(text) == [1, 5, 7]
    assert neighbour_block(text, 1, 1) == 5 and neighbour_block(text, 3, 1) == 5
    assert neighbour_block(text, 8, 1) is None
    assert neighbour_block(text, 8, -1) == 7  # inside a block: first to its start
    assert neighbour_block(text, 7, -1) == 5 and neighbour_block(text, 1, -1) is None
    assert block_starts("") == [] and neighbour_block("", 1, 1) is None


def test_whole_is_all_of_the_text():
    assert whole("d1 >> play('x')\n\nb1 >> bass()\n", 3) == Block(
        1, 3, "d1 >> play('x')\n\nb1 >> bass()"
    )
    assert whole("\n  \n", 1) is None
