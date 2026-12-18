"""The fixed controls as the set's code says them (fixed.py)."""

from jamcoder import fixed

SET = """# my set
from foo import bar

jcctl.page(1, knobs=["b1.lpf", None, "p1.room"], faders=["b1.atk"])
jcctl.page(3,
    knobs=["d1.amp"],
)

b1 >> bass([0])
"""


def test_pages_are_read_from_the_text():
    pages = fixed.parse(SET)
    assert sorted(pages) == [1, 3]
    one = pages[1]
    assert one.knobs[:3] == ["b1.lpf", None, "p1.room"] and one.knobs[3:] == [None] * 5
    assert one.faders[0] == "b1.atk" and (one.line, one.end_line) == (4, 4)
    assert pages[3].knobs[0] == "d1.amp" and (pages[3].line, pages[3].end_line) == (5, 7)


def test_what_is_no_page_is_left_out():
    text = 'jcctl.page(1, knobs=["b1.lpf", 3, "nonsense", "x.y.z"])\njcctl.page(\njcctl.page("a")\n'
    pages = fixed.parse(text)
    assert list(pages) == [1] and pages[1].knobs[:4] == ["b1.lpf", None, None, None]
    assert fixed.target(" b1 . lpf ") == ("b1", "lpf") and fixed.target("b1") is None


def test_a_page_is_written_back_short():
    page = fixed.parse(SET)[1]
    assert (
        fixed.render(page) == 'jcctl.page(1, knobs=["b1.lpf", None, "p1.room"], faders=["b1.atk"])'
    )
    assert fixed.render(fixed.Page(2, faders=["p1.rel"] + [None] * 7)) == (
        'jcctl.page(2, faders=["p1.rel"])'
    )


def test_a_name_goes_to_the_first_free_place_of_its_row():
    pages = fixed.parse(SET)
    page, at = fixed.place(pages, 1, "knobs", "p1.echo")
    assert (page.number, at) == (1, 1)
    page, at = fixed.place(pages, 1, "faders", "b1.lpf")  # already there: stays
    assert (page.number, at) == (1, 0)
    full = {1: fixed.Page(1, knobs=[f"p{i}.lpf" for i in range(8)], line=1, end_line=1)}
    page, at = fixed.place(full, 1, "knobs", "b1.room")  # full: the next page
    assert (page.number, at, page.line) == (2, 0, 0)


def test_where_a_page_goes_in_the_text():
    pages = fixed.parse(SET)
    one = pages[1]
    assert fixed.change(SET, pages, one)[:2] == (4, 4)  # in its place
    assert fixed.change(SET, pages, fixed.Page(2, knobs=["x.y"] + [None] * 7)) == (
        5, 4, 'jcctl.page(2, knobs=["x.y"])',
    )  # fmt: skip
    assert fixed.change(SET, pages, fixed.Page(9, knobs=["x.y"]))[:2] == (8, 7)  # after page 3
    emptied = fixed.Page(3, line=5, end_line=7)
    assert fixed.change(SET, pages, emptied) == (5, 7, "")  # the line goes


def test_the_first_page_goes_to_the_end_before_the_mix():
    page = fixed.Page(1, knobs=["d1.lpf"])
    line = 'jcctl.page(1, knobs=["d1.lpf"])'
    block = f"{fixed.COMMENT}\n{line}\n"
    plain = "# a set\n\nd1 >> play('x')\n"
    assert fixed.change(plain, {}, page) == (4, 4, "\n" + block)
    assert fixed.change(plain + "\n\n", {}, page) == (4, 6, "\n" + block)  # no pile of blanks
    assert fixed.change(plain.rstrip(), {}, page) == (4, 3, "\n" + block.rstrip())
    assert fixed.change("", {}, page) == (1, 1, block)
    mixed = plain + "\n# the mixer …\njcmix.levels(d1=-3)\n"
    assert fixed.change(mixed, {}, page) == (5, 4, block)  # above the mix and its comment
    # emptied: the comment and the blank line above go with the only page
    text = f"d1 >> play('x')\n\n{block}"
    assert fixed.change(text, fixed.parse(text), fixed.Page(1, line=4, end_line=4)) == (2, 4, "")


def test_two_places_change_over():
    page = fixed.Page(1)
    page.knobs[0], page.knobs[1], page.faders[0] = "b1.lpf", "b1.room", "p1.atk"
    assert fixed.swap(page, 0, 1)
    assert page.knobs[:2] == ["b1.room", "b1.lpf"]
    assert fixed.swap(page, 1, fixed.ROW + 1)  # to the other row, a free place
    assert page.knobs[1] is None and page.faders[1] == "b1.lpf"
    assert not fixed.swap(page, 5, 6)  # two free places
    assert not fixed.swap(page, 0, 0) and not fixed.swap(page, 0, 99)
