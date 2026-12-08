from jamcoder import banner


def test_own_font_in_comment_lines():
    lines = banner.render("Hi!")
    assert len(lines) == 5 and lines[0] == "█   █ ███ █"  # H, I, ! with a blank between
    text = banner.banner("Hi!", "ascii")
    assert text.endswith("\n") and all(line.startswith("# ") for line in text.splitlines())
    assert "█" not in text and "#   # ###" in text


def test_frame_like_the_set_and_odd_input():
    framed = banner.banner("ab", "block", frame=True).splitlines()
    assert framed[0] == framed[-1] and set(framed[0][1:-1]) == {"="}
    assert all(line.startswith("#") and line.endswith("#") for line in framed)
    assert len({len(line) for line in framed}) == 1  # straight right edge
    assert banner.render("   ") == [] and banner.banner("") == ""
    assert banner.render("ü") == banner.render("UE")  # umlauts spelled out
    assert banner.render("~") == banner.render("?")  # unknown: a question mark
    assert banner.fonts()[:2] == ["block", "ascii"]


def test_figlet_fonts_when_pyfiglet_is_there(monkeypatch):
    import sys
    import types

    fake = types.ModuleType("pyfiglet")
    fake.figlet_format = lambda text, font, width: f"\n  /{text}/ {font}  \n\n"
    monkeypatch.setitem(sys.modules, "pyfiglet", fake)
    assert "slant" in banner.fonts()
    assert banner.render("Jam", "slant") == ["  /Jam/ slant"]  # blank rows and ends cut
