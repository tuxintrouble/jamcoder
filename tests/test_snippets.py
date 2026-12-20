import dataclasses

from jamcoder import snippets
from jamcoder.snippets import Stop, expand, fuzzy, search


def test_expand_orders_stops_and_puts_zero_last():
    text, stops = expand('d1 >> play("${1:x-o-}", amp=${2:0.8})$0 # $3')
    assert text == 'd1 >> play("x-o-", amp=0.8) # '
    assert stops == [Stop(1, 12, 16), Stop(2, 23, 26), Stop(3, 30, 30), Stop(0, 27, 27)]
    assert expand("plain") == ("plain", [])


def test_snippet_files(tmp_path):
    (tmp_path / "a.py").write_text("# kick: four on the floor\nd1 >> play('${1:x}')\n")
    (tmp_path / "b.py").write_text("x = 1\n")
    (tmp_path / "c.txt").write_text("ignored")
    other = tmp_path / "user"
    other.mkdir()
    (other / "mine.py").write_text("# kick: my own\npass\n")
    found = snippets.load([tmp_path, other, tmp_path / "missing"])
    assert [(s.name, s.description, s.body) for s in found] == [
        ("b", "", "x = 1"),
        ("kick", "my own", "pass"),  # the later directory wins
    ]


def test_builtin_snippets_are_valid():
    builtin = snippets.load([snippets.BUILTIN_DIR])
    assert {"drums", "bassline", "tempo"} <= {s.name for s in builtin}
    for snippet in builtin:
        text, stops = expand(snippet.body)
        compile(text, snippet.name, "exec")
        assert stops and snippet.description


def test_fuzzy_search():
    assert fuzzy("", "anything") == 0
    assert fuzzy("stop", "Stop all") == 0 and fuzzy("all", "Stop all") == 5
    assert fuzzy("spa", "Stop all") > 100 and fuzzy("xyz", "Stop all") is None
    entries = [("Run block", 1), ("Run line", 2), ("Clear log", 3), ("Reset font", 4)]
    found = [v for _, v in search("r l", entries)]
    assert found[0] == 2 and sorted(found) == [1, 2, 3]
    assert [v for _, v in search("", entries)] == [1, 2, 3, 4]


def test_own_snippets_are_files_one_can_create_and_edit(tmp_path):
    from jamcoder import snippets

    own = tmp_path / "mine"
    path = snippets.create(own, "Acid Bass!", "b1 >> bass(${1:[0]})$0")
    assert path == own / "Acid_Bass.py"
    assert path.read_text() == "# Acid Bass!:\nb1 >> bass(${1:[0]})$0\n"
    assert snippets.create(own, "Acid Bass!", "other") == path  # kept as it is
    assert "other" not in path.read_text()
    assert snippets.NEW_BODY in snippets.create(own, " x ").read_text()
    assert snippets.file_stem("  ") == "snippet"

    found = {s.name: s for s in snippets.load([snippets.BUILTIN_DIR, own])}
    assert found["Acid Bass!"].path == path and found["Acid Bass!"].body == "b1 >> bass(${1:[0]})$0"
    drums = found["drums"]
    assert drums.path.parent == snippets.BUILTIN_DIR
    copy = snippets.own_copy(drums, own)  # a built-in one is edited as a copy
    assert copy == own / "drums.py" and snippets.own_copy(found["Acid Bass!"], own) == path
    copy.write_text(copy.read_text().replace("drums:", "drums: mine,"))
    again = {s.name: s for s in snippets.load([snippets.BUILTIN_DIR, own])}
    assert again["drums"].path == copy and again["drums"].description.startswith("mine,")
    assert again["drums"].body == drums.body


def test_the_launcher_snippets_say_what_the_launcher_reads():
    from jamcoder import launcher, visuals

    found = {s.name: s for s in snippets.load([snippets.BUILTIN_DIR])}
    assert {"scene", "keep", "colour", "strip", "off controller"} <= set(found)
    scene, _stops = snippets.expand(found["scene"].body)
    assert launcher.scenes(scene) == [(1, "chorus", "")]
    keep, _stops = snippets.expand(found["keep"].body)
    assert launcher.scene_keeps("# [scene chorus]\n" + keep) == {1: {"h1"}}  # under a heading
    colour, _stops = snippets.expand(found["colour"].body)
    assert launcher.parse_mark(colour).colour == "red"
    for kind in launcher.VISUALS:
        ((_, players, kinds, span, _names),) = map(
            dataclasses.astuple, visuals.views(snippets.expand(found[kind].body)[0])
        )
        assert (players, kinds, span) == (("p1",), (kind,), 8)
    strip, _stops = snippets.expand(found["strip"].body)
    assert launcher.parse_mark(strip).strip
