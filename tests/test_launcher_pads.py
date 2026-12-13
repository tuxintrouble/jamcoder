from jamcoder.launcher_panel import pad_texts, shortened


def test_long_labels_end_in_an_ellipsis():
    assert shortened("play('x-o-')", 20) == "play('x-o-')"
    assert shortened("acidbass(var([0, 2]))", 9) == "acidbass…"


def test_a_block_over_several_columns_says_its_label_once():
    cells = {
        (1, 1): ("playing", "red", "drums"),
        (2, 1): ("playing", "red", "drums"),
        (3, 1): ("playing", "red", "drums"),
        (4, 1): ("clip", "", "bass([0])"),
        (1, 2): ("clip", "", "fill"),
    }
    texts = pad_texts(cells, 4, 2)
    assert [texts[(c, 1)] for c in range(1, 5)] == ["drums", "", "", "bass([0])"]
    assert texts[(1, 2)] == "fill"
