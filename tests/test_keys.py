from jamcoder import keys


def test_menu_letters_are_unique_and_prefer_word_starts():
    titles = ["File", "Edit", "Run", "View", "Help", "Renardo", "Session"]
    assert keys.underlines(titles) == [0, 0, 0, 0, 0, 2, 0]  # Renardo: R is Run's, n is free
    items = ["New", "Open…", None, "Save", "Save as…", "Close tab"]
    assert keys.underlines(items) == [0, 0, -1, 0, 5, 0]  # "as", then the C of Close
    assert keys.underlines(["ab", "ab", "ab"]) == [0, 1, -1]


def test_letters_to_avoid_are_never_underlined():
    bar = ["File", "Edit", "Code", "Run", "View", "Tools", "Session", "Help"]
    letters = [label[i] for label, i in zip(bar, keys.underlines(bar, "gi"), strict=True)]
    assert letters == ["F", "E", "C", "R", "V", "T", "S", "H"]  # Alt+I inspects
