import random

from jamcoder import collab
from jamcoder.collab import Authors, Change


def test_diff_finds_the_single_edit():
    assert collab.diff("abc", "abc") is None
    assert collab.diff("", "abc") == Change(0, 0, "abc")
    assert collab.diff("abc", "") == Change(0, 3, "")
    assert collab.diff("d1 >> play('x')", "d1 >> play('xo')") == Change(13, 0, "o")
    assert collab.diff("amp=1", "amp=0.5") == Change(4, 1, "0.5")
    assert collab.diff("aaa", "aaaa") == Change(3, 0, "a")
    assert collab.diff("line 1\nline 2\n", "line 2\n") in (Change(5, 7, ""), Change(0, 7, ""))


def test_diff_and_apply_agree_on_random_edits():
    rng = random.Random(7)
    for _ in range(300):
        old = "".join(rng.choice("ab\nä ") for _ in range(rng.randint(0, 12)))
        new = "".join(rng.choice("ab\nä ") for _ in range(rng.randint(0, 12)))
        change = collab.diff(old, new)
        assert (collab.apply(old, change) if change else old) == new


def test_cursor_follows_edits_before_it():
    assert collab.moved(5, Change(2, 0, "abc")) == 8
    assert collab.moved(5, Change(5, 0, "abc")) == 5  # typing at the cursor leaves it
    assert collab.moved(5, Change(7, 2, "")) == 5
    assert collab.moved(5, Change(1, 2, "")) == 3
    assert collab.moved(5, Change(3, 6, "x")) == 4  # the cursor's text was replaced


def test_authors_follow_inserts_and_deletes():
    authors = Authors()
    authors.reset(6)  # "d1 >> " from a file: nobody's
    assert authors.runs() == []
    authors.change(Change(6, 0, "play"), collab.LOCAL)
    authors.change(Change(10, 0, "('x')"), 2)
    assert authors.runs() == [(6, 10, 0), (10, 15, 2)]
    authors.change(Change(8, 4, "!"), 1)  # replaces "ay('"
    assert authors.runs() == [(6, 8, 0), (8, 9, 1), (9, 12, 2)]
    authors.change(Change(0, 12, ""), 1)
    assert authors.ids == [] and authors.runs() == []
    authors.fill(6, [[0, 2, 3], [4, 9, 2], "x", [3, 3, 2]], default=1)  # from someone's copy
    assert authors.runs() == [(0, 2, 3), (2, 6, 1)]
    authors.fill(3, None)
    assert authors.runs() == []


def test_peer_colours_repeat():
    assert collab.colour_for(0) == collab.PEER_COLOURS[0]
    assert collab.colour_for(len(collab.PEER_COLOURS) + 1) == collab.PEER_COLOURS[1]
    assert collab.Peer(2, "Ada", 0).colour == collab.PEER_COLOURS[2]


def test_diff_in_a_long_text_skips_equal_chunks():
    old = "d1 >> play('x-o-')\n" * 5000
    for pos in (0, 1023, 1024, 50_000, len(old) - 1, len(old)):
        new = old[:pos] + "🦊!" + old[pos + 1 :]
        change = collab.diff(old, new)
        assert collab.apply(old, change) == new and len(change.inserted) <= 3
    assert collab.diff(old, old + "x") == collab.Change(len(old), 0, "x")
    assert collab.diff("x" + old, old) == collab.Change(0, 1, "")
    assert collab.diff(old + old, old).inserted == ""


def test_short_tags_are_different_and_short():
    assert collab.shorts(["Ada", "Bob", "Bea"]) == ["Ad", "Bo", "Be"]
    assert collab.shorts(["Seb", "Sebastian"]) == ["Se", "Seb"]
    assert collab.shorts(["Ada", "Ada"]) == ["Ad", "Ada"]  # still apart
    assert collab.shorts(["Al", "Al"]) == ["Al", "Al2"]  # nothing longer to take
    assert collab.shorts(["", "x y"]) == ["?", "Xy"]


def test_a_peer_moves_with_the_text():
    peer = collab.Peer(2, "Ada", 10, (4, 10))
    after = peer.moved(collab.Change(0, 0, "abc"))  # three characters in front
    assert (after.cursor, after.selection) == (13, (7, 13))
    gone = peer.moved(collab.Change(3, 8, ""))  # the selection deleted
    assert gone.selection is None
