from pathlib import Path

from jamcoder.highlight import START, Highlighter, State, tokenize_line

SYNTHS = {"pluck", "play", "pads"}


def tags(line, state=START):
    tokens, _ = tokenize_line(line, state, SYNTHS)
    return [(line[t.start : t.end], t.tag) for t in tokens]


def test_player_line():
    assert tags("d1 >> play('x-o-', dur=1/2, amp=0.8)  # drums") == [
        ("d1", "player"),
        ("play", "synth"),
        ("'x-o-'", "string"),
        ("dur", "param"),
        ("1", "number"),
        ("2", "number"),
        ("amp", "param"),
        ("0.8", "number"),
        ("# drums", "comment"),
    ]


def test_unknown_synth_after_shift_and_known_synth_in_call():
    assert ("mysynth", "synth") in tags("p1 >> mysynth([0])")
    assert ("pluck", "synth") in tags("x = pluck([0, 2])")
    assert ("pluck", "synth") not in tags("pluck = 3")


def test_player_methods_and_keywords():
    assert tags("p1.stop()") == [("p1", "player")]
    assert tags("if x in y: pass") == [("if", "keyword"), ("in", "keyword"), ("pass", "keyword")]
    assert tags("np.array") == [("np", "player")]  # every two-char name is a player in Renardo


def test_numbers_and_names_with_digits():
    assert tags("x1 = 0x1F + 1.5e3 + .5 + 10_000") == [
        ("0x1F", "number"),
        ("1.5e3", "number"),
        (".5", "number"),
        ("10_000", "number"),
    ]


def test_renardo_and_builtin_names():
    assert tags("Clock.bpm = var([120, 140], 8)") == [
        ("Clock", "renardo"),
        ("var", "renardo"),
        ("120", "number"),
        ("140", "number"),
        ("8", "number"),
    ]
    assert tags("print(PRand(4)[:2], P[0, 1])")[:2] == [("print", "builtin"), ("PRand", "renardo")]


def test_param_only_inside_brackets_and_not_comparison():
    assert tags("amp = 1") == [("1", "number")]
    assert ("amp", "param") not in tags("f(amp == 1)")


def test_strings_with_hash_escape_and_prefix():
    assert tags("a = 'it\\'s # no comment' # yes") == [
        ("'it\\'s # no comment'", "string"),
        ("# yes", "comment"),
    ]
    assert tags('f"{x}" rb"y"') == [('f"{x}"', "string"), ('rb"y"', "string")]
    assert tags("s = 'open") == [("'open", "string")]


def test_triple_quoted_string_spans_lines():
    tokens, state = tokenize_line('x = """start', START)
    assert state.quote == '"""'
    tokens, state = tokenize_line("d1 >> play('x')", state)
    assert [t.tag for t in tokens] == ["string"] and state.quote == '"""'
    tokens, state = tokenize_line('end""" + 1', state)
    assert [t.tag for t in tokens] == ["string", "number"] and state.quote == ""


def test_depth_carries_over_lines_but_not_over_blank_line():
    _, state = tokenize_line("p1 >> pluck([0, 2],", START)
    assert state == State("", 1)
    assert tags("    dur=4)", state) == [("dur", "param"), ("4", "number")]
    assert tokenize_line("", state) == ([], START)


def test_update_reports_only_changed_lines():
    hl = Highlighter(SYNTHS)
    lines = ["d1 >> play('x')", "", "p1 >> pluck([0])", "x = 1"]
    assert [n for n, _ in hl.update(lines)] == [1, 2, 3, 4]
    assert hl.update(lines) == []
    lines[2] = "p1 >> pluck([0, 2])"
    assert [n for n, _ in hl.update(lines)] == [3]


def test_update_after_insert_and_delete_reports_only_new_lines():
    hl = Highlighter(SYNTHS)
    lines = ["a = 1", "b = 2", "c = 3"]
    hl.update(lines)
    lines = ["a = 1", "new = 0", "b = 2", "c = 3"]
    assert [n for n, _ in hl.update(lines)] == [2]
    lines = ["a = 1", "c = 3"]
    assert hl.update(lines) == []
    assert [n for n, _ in hl.update(lines + ["d = 4"])] == [3]


def test_update_follows_a_state_change_downwards():
    hl = Highlighter()
    lines = ["a = 1", "b = 2", "", "c = 3"]
    hl.update(lines)
    lines[0] = 'a = """'
    changed = dict(hl.update(lines))
    assert sorted(changed) == [1, 2, 3, 4]
    assert [t.tag for t in changed[4]] == ["string"]
    lines[0] = "a = ("  # bracket: stops at the blank line
    assert sorted(dict(hl.update(lines))) == [1, 2, 3, 4]
    lines[0] = "a = (("
    assert sorted(dict(hl.update(lines))) == [1, 2, 3]


def test_set_synths_invalidates():
    hl = Highlighter()
    hl.update(["x = pluck(1)"])
    assert hl.set_synths(["pluck"]) is True
    assert hl.set_synths(["pluck"]) is False
    assert hl.update(["x = pluck(1)"])[0][1][0].tag == "synth"


def test_real_set_tokenizes_cleanly():
    lines = (
        (Path(__file__).parents[1] / "src" / "jamcoder" / "learn" / "examples" / "demo_set.py")
        .read_text()
        .split("\n")
    )
    changed = Highlighter(SYNTHS).update(lines)
    assert len(changed) == len(lines)
    for number, tokens in changed:
        line = lines[number - 1]
        assert all(0 <= t.start < t.end <= len(line) for t in tokens)
        assert all(a.end <= b.start for a, b in zip(tokens, tokens[1:], strict=False))
    all_tags = {t.tag for _, tokens in changed for t in tokens}
    assert {"player", "synth", "number", "comment", "param"} <= all_tags


def test_a_touched_line_is_coloured_again_with_its_text_the_same():
    highlighter = Highlighter()
    lines = ["p1 >> pluck([0])", "d1 >> play('x')"]
    highlighter.update(lines)
    assert highlighter.update(lines) == []
    highlighter.touch(2)
    assert [n for n, _ in highlighter.update(lines)] == [2]
    highlighter.touch(1, 9)  # past the end: as far as there are lines
    assert [n for n, _ in highlighter.update(lines)] == [1, 2]
