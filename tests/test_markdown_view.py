from pathlib import Path

from jamcoder import markdown_view as md


def test_blocks_of_a_small_note():
    text = """# Tonight
Live code with **Renardo** and *friends*,
on two lines.

## Set
- drums: `d1`
- bass

![logo](logo.png)
---
```
p1 >> pluck([0, 2])
```"""
    blocks = md.parse(text, Path("/notes"))
    assert [b.kind for b in blocks] == ["h1", "p", "h2", "li", "li", "image", "rule", "code"]
    assert blocks[1].runs == (
        ("Live code with ", ""),
        ("Renardo", "b"),
        (" and ", ""),
        ("friends", "i"),
        (", on two lines.", ""),
    )
    assert blocks[3].runs == (("drums: ", ""), ("d1", "code"))
    assert blocks[5].path == "/notes/logo.png"
    assert blocks[7].runs == (("p1 >> pluck([0, 2])", "code"),)


def test_words_keep_their_style_and_blank():
    assert md.words((("a b", ""), ("c", "b"))) == [("a ", ""), ("b", ""), ("c", "b")]
    assert md.runs("2 * 3 and 4 * 5") == (("2 * 3 and 4 * 5", ""),)  # no italics from math
