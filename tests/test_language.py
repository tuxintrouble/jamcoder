import pytest

from jamcoder import macros, sounds
from jamcoder.backends.renardo.language import (
    LONELY_AFTER,
    RenardoLanguage,
    free_player,
    load_params,
)
from jamcoder.language import Language

SYNTHS = [
    {"name": "pluck", "args": {"amp": 1, "sus": 1, "pan": 0, "freq": 0, "vib": 0}},
    {"name": "pads", "args": {"amp": 1, "sus": 1}},
    {"name": "acidbass", "args": {"amp": 1, "cutoff": 800, "rq": 0.3}},
    {"name": "play", "args": {"sample": 0}},
]


@pytest.fixture
def lang():
    language = RenardoLanguage()
    language.set_synths(SYNTHS)
    language.set_attributes(
        ["degree", "oct", "dur", "amp", "sample"],
        {"lpf": {"lpf": 0, "lpr": 1}, "room": {"room": 0, "mix": 0.1}, "vib": {"vib": 0, "sus": 1}},
    )
    return language


def labels(completion):
    return [item.label for item in completion.items]


def complete(lang, line, text=None):
    lines = (text or line).split("\n")
    return lang.complete(lines, lines.index(line) + 1, len(line))


def test_base_language_is_silent():
    base = Language()
    assert base.complete(["d1 >> p"], 1, 7) is None and base.hint("lpf=3", 4) == ""
    assert base.template("d1 >> pads", 10) is None and base.lint("x(lpr=0)") == []


def test_synths_after_the_shift(lang):
    done = complete(lang, "d1 >> p")
    assert (done.start, done.auto) == (6, True)
    assert labels(done) == ["pads", "play", "pluck"]
    assert labels(complete(lang, "d1 >> ")) == ["acidbass", "pads", "play", "pluck", "MidiOut"]
    assert labels(complete(lang, "d1 >> bas")) == ["acidbass"]  # contained, not only prefix
    assert complete(lang, "d1 >> zz") is None
    assert complete(lang, "# d1 >> p") is None


def test_parameters_inside_a_player_call(lang):
    done = complete(lang, "b1 >> acidbass([0, 3], ")
    names = labels(done)
    assert done.auto and done.items[1].insert == "cutoff="
    assert names[:3] == ["amp", "cutoff", "rq"]  # the synth's own first
    assert names.index("rq") < names.index("dur") < names.index("lpf")  # keywords, then effects
    assert names.count("amp") == 1 and "sus" in names
    assert labels(complete(lang, "b1 >> acidbass([0, 3], dur=1, l"))[:3] == ["lpf", "lpr", "delay"]
    used = labels(complete(lang, "b1 >> acidbass([0, 3], dur=1, "))
    assert "dur" not in used and "amp" in used
    assert complete(lang, "b1 >> acidbass([0, ") is None  # inside the list
    assert complete(lang, "b1 >> acidbass([0, 3], dur=") is None  # a value, not a name
    assert complete(lang, "print(") is None


def test_parameter_details_come_from_the_reference(lang):
    items = {i.label: i for i in complete(lang, "b1 >> acidbass(").items}
    assert items["lpf"].detail == "Hz · low-pass cutoff in Hz"
    assert items["cutoff"].detail == "default 800"


def test_attributes_after_a_player_dot(lang):
    done = complete(lang, "p1.l")
    assert labels(done)[:3] == ["lpf", "lpr", "sample"] and done.items[0].insert == "lpf"
    assert "solo" in labels(done)  # methods come after the attributes
    assert not done.auto


def test_free_player_names_on_an_empty_line(lang):
    text = "d1 >> play('x')\nd2 >> play('o')\nb1 >> bass()\n"
    done = complete(lang, "", text)
    assert [(i.label, i.insert) for i in done.items][:3] == [
        ("d3", "d3 >> "),
        ("b2", "b2 >> "),
        ("p1", "p1 >> "),
    ]
    assert done.items[0].detail == "next free · drums"
    assert labels(complete(lang, "b", text + "b")) == ["b2"]
    assert free_player("d", "\n".join(f"d{n} >> play('x')" for n in range(1, 10))) is None


def test_words_from_the_buffer_and_renardo_names(lang):
    done = complete(lang, "x = chor", "chords = var([0, 3])\nx = chor")
    assert labels(done) == ["chords"]
    assert "Clock" in labels(complete(lang, "Cl"))
    assert complete(lang, "x = ") is None


def test_hint_shows_type_range_and_meaning(lang):
    line = "l1 >> pluck([0, 2], lpf=2000, lpr=0.3, oct=var([4, 5], 8))"
    assert lang.hint(line, line.index("2000") + 2) == (
        "lpf: Hz · default 0 (off) · try 200–8000 · low-pass cutoff in Hz"
    )
    assert lang.hint(line, line.index("lpr") + 1).startswith("lpr: float · default 1 · try 0.1–1")
    assert lang.hint(line, line.index("[4, 5]") + 2).startswith("oct: int")  # nested value
    assert lang.hint(line, line.index("[0, 2]") + 1) == ""  # in a list: no signature
    assert lang.hint("d1 >> pluck(", 12) == "pluck(degree, dur, oct, amp, …) · own: vib"
    assert lang.hint("d1 >> pluck([0, 2], ", 20).startswith("pluck(degree")
    assert lang.hint('d1 >> play("x-o-", ', 19) == 'play("pattern", dur, oct, amp, …) · own: sample'
    assert lang.hint("x = print(", 10) == ""
    assert lang.hint("p1.room = 0.5", 12).startswith("room: float")
    assert lang.hint("b1 >> acidbass(cutoff=300)", 24) == "cutoff: default 800"
    assert lang.hint("x = 1", 3) == ""


def test_params_file_has_ranges():
    params = load_params()
    assert params["lpf"]["range"] == [200, 8000] and params["pan"]["range"] == [-1, 1]
    assert params["dur"]["range"] is None and len(params) > 40


def test_template_for_a_bare_player_line(lang):
    start, snippet = lang.template("d1 >> pads", 10)
    assert start == 10 and snippet.startswith("(${1:[0, 2, 4]}, dur=${2:4}")
    assert lang.template("b1 >> acidbass", 14)[1].startswith("(${1:[0, 0, 3, 4]}")  # by family
    assert lang.template("d1 >> play", 10)[1].startswith('("${1:x-o-}"')
    assert lang.template("d1 >> nosuch", 12) is None
    assert lang.template("d1 >> pads()", 10) is None  # something follows
    assert lang.template("x = pads", 8) is None


def test_lint(lang):
    text = (
        "d1 >> play('x-o-', lpr=0, att=0.1)\n"
        "\n"
        "p1 >> pluck([0, 2], lpr=0.5)\n"
        "p1.hpr = 0\n"
        "\n"
        "s = var(['saw', 'p'], 4)\n"
        "p1 >> nosuch([0])\n"
        "p1 >> pluck([1])\n"
        "\n"
        "mine = pluck\n"
        "q1 >> mine([0])\n"
        "\n"
        "broken >> (\n"
    )
    found = [(p.line, p.message) for p in lang.lint(text)]
    assert found == [
        (1, "lpr=0 breaks the filter; use 0.1–1"),
        (1, "att is not a keyword; the attack is atk"),
        (4, "hpr=0 breaks the filter; use 0.1–1"),
        (6, "var() splits strings into characters"),
        (7, "unknown synth nosuch"),  # p1 again in another block: that is live coding
        (8, "p1 is already used in line 7"),  # twice in one block is a slip
    ]
    first = lang.lint(text)[0]
    assert text.split("\n")[0][first.start : first.end] == "lpr=0"
    assert RenardoLanguage().lint("p1 >> anything([0])") == []  # synths not known yet


def test_players_with_the_text_positions_of_their_steps(lang):
    text = (
        "# größer\n"
        "d1 >> play('x-[--](ko)', amp=1)\n"
        "\n"
        "p1 >> pluck([0, [2, 4], (0, 2)], dur=P[1, 1/2], oct=5,\n"
        "            amp=[0.5, 1])\n"
        "x = 3\n"
        "d2 >> play('<x-><o->')\n"
    )
    d1, p1, d2 = lang.players(text)
    assert (d1.name, d1.line, d1.end_line, d1.start, d1.end) == ("d1", 2, 2, 0, 2)
    line = text.split("\n")[1]
    assert [line[a:b] for _, a, b in d1.sequences[0]] == ["x", "-", "[--]", "(ko)"]
    assert (p1.line, p1.end_line) == (4, 5)
    line = text.split("\n")[3]
    assert [line[a:b] for _, a, b in p1.sequences[0]] == ["0", "[2, 4]", "(0, 2)"]
    assert [line[a:b] for _, a, b in p1.sequences[1]] == ["1", "1/2"]
    assert [row for row, _, _ in p1.sequences[2]] == [5, 5]
    assert d2.sequences == ()  # layered: only the name lights up
    assert lang.players("d1 >> play('ä-o')")[0].sequences[0][2] == (1, 14, 15)


def test_live_target_is_a_number_that_is_a_whole_keyword_value(lang):
    text = "x = 1\n\np1 >> pluck([0, 2], lpf=2000, pan=-0.5, dur=[1, 2], amp=0.5 * 2)"
    line = text.split("\n")[2]
    assert lang.live_target(text, 3, line.index("2000") + 1) == ("p1", "lpf")
    assert lang.live_target(text, 3, line.index("-0.5") + 4) == ("p1", "pan")
    assert lang.live_target(text, 3, line.index("[1, 2]") + 1) is None  # in a pattern
    assert lang.live_target(text, 3, line.index("0.5 *") + 1) is None  # part of an expression
    assert lang.live_target(text, 3, line.index("[0, 2]") + 1) is None
    assert lang.live_target(text, 1, 5) is None


def test_slider_calls_and_ids(lang):
    line = (
        "p1 >> pluck([0], lpf=slider(2000, 200, 8000), room=slider(0.3, 0, 1))  # slider(1, 0, 2)"
    )
    first, second = lang.sliders(line)
    assert line[first.start : first.end] == "slider(2000, 200, 8000)"
    assert (first.value, first.lo, first.hi) == ("2000", "200", "8000")
    assert line[second.value_start : second.value_end] == "0.3"
    code = "a = slider(1, 0, 2)\nb = slider(5,0,9) + slider(2, 0, 4)"
    assert lang.with_slider_ids(code, ["s1", "s2"]) == (
        'a = slider(1, 0, 2, _id="s1")\nb = slider(5,0,9, _id="s2") + slider(2, 0, 4)'
    )
    assert lang.with_slider_ids(code, ["s1", "s2"]).count("\n") == code.count("\n")


def test_learn_code_uses_the_parameter_reference(lang):
    assert lang.learn_code("knob", 3, "lpf", "2000") == "jcmidi.cc(3).hz(200, 8000, default=2000)"
    assert lang.learn_code("fader", 9, "room", "0.3") == "jcmidi.cc(9).f(0, 1, default=0.3)"
    assert (
        lang.learn_code("knob", 1, "lpf", "12000") == "jcmidi.cc(1).hz(200, 12000, default=12000)"
    )
    assert lang.learn_code("knob", 1, "pan", "0") == "jcmidi.cc(1).pan(default=0)"
    assert lang.learn_code("knob", 2, "chop", "4") == "jcmidi.cc(2).i(0, 16, default=4)"
    assert lang.learn_code("knob", 2, "cutoff", "800") == "jcmidi.cc(2).i(0, 1600, default=800)"
    assert lang.learn_code("knob", 2, None, "0.25") == "jcmidi.cc(2).f(0, 1, default=0.25)"
    assert lang.learn_code("knob", 3, "lpf", "") == "jcmidi.cc(3).hz(200, 8000)"  # no value yet
    assert lang.learn_code("fader", 2, "pan", "") == "jcmidi.cc(2).pan()"
    # a device that names its control: the APC's free faders, the keyboard's knobs
    assert lang.learn_code("fader", 3, "lpf", "", "apf[3]") == "apf[3].hz(200, 8000)"
    assert lang.learn_code("cc", 7, "amp", "", "kb.cc(7)").startswith("kb.cc(7).")
    assert lang.learn_code("knob", 2, "cutoff", "") == "jcmidi.cc(2).f(0, 1)"


def test_help_for_parameters_synths_effects_and_names(lang):
    lang.scales = {"minor": [0, 2, 3, 5, 7, 8, 10]}
    lang.presets = {"pads": {"wide": {"room": "0.9", "mix": "0.5"}}}
    assert lang.help("lpf").split("\n") == [
        "lpf: Hz · default 0 (off) · try 200–8000 · low-pass cutoff in Hz",
        "bind: jcmidi.cc(21).hz(200, 8000, default=8000)",
        "lpf: effect (lpf=0, lpr=1)",
    ]
    assert lang.help("acidbass") == (
        "acidbass: synth · Bass · Subtractive · like TB-303\n"
        "LFPulse → RLPF with filter ADSR, glide by Lag\nno accent\namp=1, cutoff=800, rq=0.3"
    )
    assert lang.help("pads").endswith("preset wide: room=0.9, mix=0.5")
    assert lang.help("minor") == "Scale.minor: [0, 2, 3, 5, 7, 8, 10]"
    assert lang.help("PDur").startswith("PDur: PDur(3, 8): euclidean rhythm")
    lang.attributes.append("spack")
    assert lang.help("spack") == "spack: player keyword"
    assert lang.help("degree").endswith("bind: jcmidi.cc(21).deg(-7, 7)")
    assert lang.help("nonsense") == ""
    assert lang.template("p1 >> pads", 10)[1].startswith("(${1:[0, 2, 4]}, dur=${2:4}")
    names = [i.label for i in lang.complete(["p1 >> pads([0], "], 1, 16).items]
    assert names[0] == "♪ wide"  # the synth's presets first
    assert lang.player_name("play", "d1 >> play('x')") == "d2"
    assert lang.player_name("acidbass", "") == "b1" and lang.player_name("pluck", "") == "p1"


def test_help_for_player_methods(lang):
    from jamcoder.backends.renardo.language import _METHODS, METHOD_HELP

    assert set(_METHODS) == set(METHOD_HELP) and all(METHOD_HELP.values())
    assert lang.help("every").split("\n") == [
        f"every: {METHOD_HELP['every']}",
        "Clock.every: call a function every n beats",
    ]
    assert lang.help("stutter").startswith("stutter: p1.stutter(4)")
    assert lang.help("now") == "Clock.now: the beat now"
    both = lang.help("after").splitlines()  # JamCoder's after(), then the player's method
    assert both[0].startswith('after: after(bars=8, scene="verse")')
    assert both[1].startswith("after: p1.after(")


def test_fix_suggestions():
    lang = RenardoLanguage()
    lang.set_synths([{"name": n, "args": {}} for n in ("pluck", "bass", "pads", "play")])
    lang.set_attributes(["amp", "dur", "lpf", "sus", "room"], {})
    lang.scales = {"minor": [0, 2, 3], "major": [0, 2, 4]}
    fix = lang.fix
    assert (
        fix("NameError", "name 'plukc' is not defined", "p1 >> plukc([0])") == "did you mean pluck?"
    )
    assert (
        fix("NameError", "name 'zzz' is not defined", "p1 >> zzz()")
        == "unknown synth (F2 lists them)"
    )
    assert (
        fix("NameError", "name 'linvr' is not defined", "x = linvr([0, 1])")
        == "did you mean linvar?"
    )
    assert fix("NameError", "name 'mine' is not defined", "p1 >> pluck(mine)").startswith(
        "not defined"
    )
    assert fix("SyntaxError", "'(' was never closed", "p1 >> pluck([0, 2]") == "a ) is missing"
    assert fix("SyntaxError", "unmatched ')'", "p1 >> pluck[0, 2])") == "a ( is missing"
    assert fix("SyntaxError", "invalid syntax", 'p1 >> pluck("(", [0)') == "a ] is missing"
    assert fix(
        "SyntaxError", "unterminated string literal (detected at line 1)", "d1 >> play('x"
    ) == ("a ) is missing")
    assert fix("SyntaxError", "unterminated string literal", "x = 'abc") == "a quote is missing"
    assert fix("SyntaxError", "invalid syntax", "p1 >> >> pluck()") == ""
    message = "Player.__init__() got an unexpected keyword argument 'rom'"
    assert fix("TypeError", message, "") == "did you mean room?"
    assert (
        fix("AttributeError", "'Player' object has no attribute 'stopp'", "")
        == "did you mean stop?"
    )
    assert (
        fix("AttributeError", "type object 'Scale' has no attribute 'mino'")
        == "did you mean minor?"
    )
    assert "split into characters" in fix("KeyError", "'l'", "p1 >> var(['pluck', 'bass'], 4)")
    assert fix("KeyError", "'§'", 'd1 >> play("x§")') == "no sample for '§' (F2 lists them)"
    assert fix("KeyError", "'majr'", "") == "did you mean major?"
    assert fix("ZeroDivisionError", "division by zero", "").startswith("something is divided by 0")
    assert fix("ValueError", "whatever", "") == ""


def test_completion_after_a_closing_bracket_and_in_multi_line_calls():
    lang = RenardoLanguage()
    lang.set_synths([{"name": "pluck", "args": {"amp": 1}}, {"name": "bass", "args": {}}])
    lang.set_attributes(["amp", "dur", "oct", "sus"], {})

    def names(lines, line, col=None):
        col = len(lines[line - 1]) if col is None else col
        found = lang.complete(lines, line, col)
        return (found.auto, [item.insert for item in found.items]) if found else None

    auto, items = names(["p1 >> pluck([0, 2])."], 1)
    assert auto and items[:3] == ["stop(", "solo(", "only("]
    assert names(["p1 >> pluck([0, 2]).ev"], 1) == (True, ["every(", "reverse(", "never("])
    assert names(["p1 >> pluck([0, 2], dur=PDur(3, 8))."], 1)[1][0] == "stop("
    assert names(["x = (1 + 2)."], 1) is None  # not a player line
    auto, items = names(["p1.st"], 1)
    assert not auto and items[0] == "stop(" and "stutter(" in items
    assert "dur" in names(["p1."], 1)[1] and "stop(" in names(["p1."], 1)[1]

    call = ["p1 >> pluck(", "    [0, 2],", "    d", ")"]
    assert names(call, 3)[1][0] == "dur="
    two = ["b1 >> bass([0])", "p1 >> pluck([0, 2], dur=1,", "    a)"]
    auto, items = names(two, 3, 5)
    assert auto and items[0] == "amp=" and "dur=" not in items  # dur is used in the line above
    assert names(["p1 >> pluck([0, 2], a)"], 1, 21)[1][0] == "amp="  # in front of the bracket
    assert names(["", "    d"], 2) != names(call, 3)  # a blank line ends the call


def test_completion_for_the_midi_controller():
    language = RenardoLanguage()

    def labels(text):
        found = language.complete([text], 1, len(text))
        return [item.label for item in found.items] if found else []

    found = language.complete(["jcmidi.cc(21)."], 1, 14)
    assert found.auto and [i.label for i in found.items][:3] == ["f", "i", "hz"]
    assert found.items[0].insert == "f(" and "linear" in found.items[0].detail
    assert labels("p1 >> pluck([0], lpf=jckey.cc(74).")[:3] == ["f", "i", "hz"]
    assert labels("amp=jckey.volume.a")[0] == "amp"
    hz = language.complete(["l1.lpf = apf[2].h"], 1, 17).items[0]
    assert (hz.label, hz.insert) == ("hz", "hz(")
    assert "stop" in labels("p1.")  # a player still gets its own


def test_completion_for_buttons_and_pads():
    language = RenardoLanguage()

    def labels(text):
        found = language.complete([text], 1, len(text))
        return [item.label for item in found.items] if found else []

    assert labels("jcmidi.") == ["cc", "note", "learn"]
    assert labels("jcmidi.note(36).")[:3] == ["press", "release", "toggle"]
    assert {"mute", "solo", "start", "stop", "hz"} <= set(labels("jcmidi.cc(42)."))
    assert "Controller" not in labels("Contr")


def test_fix_suggestions_for_the_midi_controller():
    fix = RenardoLanguage().fix
    low = fix("IndexError", "jcmix[0] does not exist – valid: 1 to 64", "jcmix[0].bind(k1)")
    assert low == "strips and controls count from 1"
    typo = fix("AttributeError", "'Control' object has no attribute 'hzz'", "jcmidi.cc(21).hzz()")
    assert typo == "did you mean hz?"
    bare = fix("TypeError", "__str__ returned non-string (type bytes)", "k1 >> alva")
    assert bare == "a synth needs brackets: p1 >> pluck()"
    assert fix("TypeError", "unsupported operand", "k1 >> alva([0])") == ""


def test_chained_methods_do_not_hide_the_synth_call():
    language = RenardoLanguage()
    text = 'p1 >> pluck([0, 1, 2, 3], amp=0.5).every(4, "reverse", n=2)'
    (player,) = language.players(text)
    assert [text[a:b] for _line, a, b in player.sequences[0]] == ["0", "1", "2", "3"]
    assert len(player.sequences) == 1  # not the letters of "reverse"
    assert language.live_target(text, 1, text.index("0.5")) == ("p1", "amp")
    assert language.live_target(text, 1, text.index("n=2") + 2) is None
    language.set_synths([{"name": "pluck"}])
    assert language.lint(text) == []
    assert [p.message for p in language.lint("p1 >> plick([0]).every(4, 'reverse')")] == [
        "unknown synth plick"
    ]


def test_slider_ids_skip_calls_in_comments():
    language = RenardoLanguage()
    code = (
        "# d1 >> play('x', amp=slider(0.5, 0, 1))\n"
        "d2 >> play('#', amp=slider(0.7, 0, 1))  # slider(1, 0, 2)"
    )
    assert [len(language.sliders(line)) for line in code.split("\n")] == [0, 1]
    assert language.with_slider_ids(code, ["a", "b"]).split("\n") == [
        "# d1 >> play('x', amp=slider(0.5, 0, 1))",
        "d2 >> play('#', amp=slider(0.7, 0, 1, _id=\"a\"))  # slider(1, 0, 2)",
    ]


def test_analysis_moves_with_the_block_and_counts_characters():
    language = RenardoLanguage()
    block = "d1 >> play('x-o-', lpr=0)  # 🦊\nd1 >> play('é', att=1, hpr=0)"
    for above in (0, 3):
        text = "\n" * above + "x = '🦊'\n\n" + block
        first = above + 3
        problems = language.lint(text)
        assert [(p.line, p.message) for p in problems] == [
            (first, "lpr=0 breaks the filter; use 0.1–1"),
            (first + 1, f"d1 is already used in line {first}"),
            (first + 1, "att is not a keyword; the attack is atk"),
            (first + 1, "hpr=0 breaks the filter; use 0.1–1"),
        ]
        line = text.split("\n")[first]
        assert [line[p.start : p.end] for p in problems[1:]] == ["d1", "att=1", "hpr=0"]
        players = language.players(text)
        assert [(p.name, p.line) for p in players] == [("d1", first), ("d1", first + 1)]
        assert players[0].sequences[0][0] == (first, 12, 13)


def test_a_block_is_parsed_once(monkeypatch):
    from jamcoder.backends.renardo import language as module

    language = RenardoLanguage()
    text = "\n\n".join(f"d{i} >> play('x-o-', amp={i})" for i in range(1, 40))
    language.lint(text), language.players(text)
    parsed = []
    real = module.ast.parse
    monkeypatch.setattr(module.ast, "parse", lambda source: parsed.append(source) or real(source))
    edited = text.replace("amp=7", "amp=0.7")
    language.lint(edited), language.players(edited), language.live_target(edited, 13, 20)
    assert parsed == ["d7 >> play('x-o-', amp=0.7)"]


def test_value_range_comes_from_the_parameter_reference():
    language = RenardoLanguage()
    line = "p1 >> pluck([0], amp=0.5, oct=5, lpf=800, foo=3)"
    assert language.value_range(line, line.index("0.5")) == (0.0, 1.0, False)
    assert language.value_range(line, line.index("oct=") + 4) == (3.0, 7.0, True)
    assert language.value_range(line, line.index("800")) == (200.0, 8000.0, False)
    assert language.value_range(line, line.index("3)")) is None
    assert language.value_range(line, line.index("0]")) is None
    assert language.value_range("p1.pan = 0", 9) == (-1.0, 1.0, False)


def test_completion_opens_by_itself_after_letters_but_not_in_strings():
    from jamcoder.language import in_string, opens_by_itself

    assert in_string('d1 >> play("x-o') and in_string("d1 >> play('x")
    assert not in_string('d1 >> play("x-o-"), p1 >> plu')
    assert in_string('d1 >> play("a\\"b') and not in_string('x = 1  # "not a string')
    assert opens_by_itself("pl", False, 2) and not opens_by_itself("p", False, 2)
    assert opens_by_itself("p", False, 1) and not opens_by_itself("plu", False, 0)
    assert not opens_by_itself("12", False, 1)  # a number is no name
    assert opens_by_itself("l", True, 0)  # where the language wants it: at the first letter
    assert not opens_by_itself("", True, 2)  # but not before anything is typed


def test_notes_light_up_in_the_line_that_was_run():
    from types import SimpleNamespace as P

    from jamcoder.language import sounding_lines

    players = [P(name="p1", line=2), P(name="d1", line=3), P(name="p1", line=7)]
    assert sounding_lines(players, {})["p1"].line == 7  # nothing run: the last, as before
    assert sounding_lines(players, {"p1": 2})["p1"].line == 2  # the first was run
    assert sounding_lines(players, {"p1": 7})["p1"].line == 7
    assert sounding_lines(players, {"p1": 5})["p1"].line == 7  # that line is gone
    assert sounding_lines(players, {"p1": 2})["d1"].line == 3


def test_bounce_offers_the_players_then_its_keywords(lang):
    lines = ["p1 >> pluck([0])", "d1 >> play('x-o-')", "bounce("]
    done = lang.complete(lines, 3, 7)
    assert [i.label for i in done.items] == ["p1", "d1", "dur", "filename", "path"]
    lines[2] = "bounce(p1, "
    assert [i.label for i in lang.complete(lines, 3, 11).items] == ["d1", "dur", "filename", "path"]
    lines[2] = "bounce(p1, dur=4, p"
    done = lang.complete(lines, 3, 19)
    assert [(i.label, i.insert) for i in done.items] == [("path", "path=")]
    assert "play(" in done.items[0].detail
    assert "bounce" in lang.complete(["boun"], 1, 4).items[0].label


def test_after_offers_its_keywords_then_scenes_and_players(lang):
    lines = ["# [scene intro]", "d1 >> play('x-o-')", "", "# [scene verse]", "p1 >> pluck([0])",
             "after("]  # fmt: skip
    assert [i.label for i in lang.complete(lines, 6, 6).items] == [
        "bars", "times", "scene", "player"
    ]  # fmt: skip
    lines[5] = "after(bars=8, "
    assert [i.label for i in lang.complete(lines, 6, 14).items] == ["times", "scene", "player"]
    lines[5] = 'after(bars=8, scene="'
    done = lang.complete(lines, 6, len(lines[5]))
    assert [(i.label, i.insert) for i in done.items] == [("intro", '"intro"'), ("verse", '"verse"')]
    assert done.start == len(lines[5]) - 1  # the quote typed is replaced
    lines[5] = 'after(bars=8, scene="ve'
    assert [i.label for i in lang.complete(lines, 6, len(lines[5])).items] == ["verse"]
    lines[5] = "after(bars=8, player="
    assert [i.label for i in lang.complete(lines, 6, len(lines[5])).items] == ["d1", "p1"]


def test_inside_jamcoders_own_calls_the_status_line_names_their_keywords(lang):
    assert lang._signature("after(") == "after(bars, times, scene, player)"
    assert lang._signature("bounce(p1, ") == "bounce(players, dur, filename, path)"


def test_once_and_liveplay_offer_their_keywords(lang):
    lines = ["p1 >> pluck([0])", "once(p1, "]
    assert [i.label for i in lang.complete(lines, 2, 9).items] == ["now", "cut"]
    lines = ["LivePlay(syn"]
    assert [i.label for i in lang.complete(lines, 1, 12).items] == ["synth"]


def test_a_file_name_in_play_is_a_slip():
    """play("loop.wav") plays l, o, o, p, ... one sample each."""
    lang = RenardoLanguage()
    text = 'k1 >> play("liveset3loop.wav")\nk2 >> play("x-o-")\nk3 >> loop("liveset3loop")\n'
    found = [(p.line, p.start, p.message) for p in lang.lint(text)]
    assert found == [(1, 11, "play() plays one sample per character; a file: loop()")]


def test_a_name_that_hides_a_synth_is_flagged():
    from jamcoder.backends.renardo.language import RenardoLanguage

    language = RenardoLanguage()
    language.set_synths([{"name": "pads"}, {"name": "pluck"}])
    (problem,) = language.lint("pads = mc.pads(range(4))\nhits = mc.pads(range(4))\n")
    assert (problem.line, problem.message) == (1, "pads is a synth; this name hides it")


def test_a_controller_name_that_is_still_a_player(lang):
    code = "x9.volume"
    assert lang.fix("AttributeError", "Player Object has no attribute 'volume'", code) == (
        "x9 is one of Renardo's players: give it a value first (x9 = …)"
    )
    typo = lang.fix("AttributeError", "Player Object has no attribute 'lfp'", "d1.lfp")
    assert "players" not in typo  # a typo of a keyword is not about names


def test_a_synth_hidden_by_a_variable(lang):
    hint = lang.fix("TypeError", "'list' object is not callable", "p1 >> pads([0, 2])")
    assert hint == "pads is hidden: rename yours, then from renardo_lib.runtime import pads"


def test_a_melodic_synth_given_a_string_is_warned(lang):
    found = lang.lint('b1 >> pluck(".00", dur=1/4)\nd1 >> play("x.o")')
    assert [p.message for p in found] == [
        "pluck() plays degrees (numbers); characters: play(), a rest: rest(1)"
    ]
    assert found[0].line == 1


def test_clock_scale_and_root_complete_what_renardo_has(lang):
    lang.scales = {"major": [0, 2, 4, 5, 7, 9, 11], "minor": [0, 2, 3, 5, 7, 8, 10]}
    found = lang.complete(["Clock.b"], 1, 7)
    assert [(i.label, i.insert) for i in found.items] == [
        ("bpm", "bpm"), ("beat", "beat"), ("bar_length", "bar_length("), ("bars", "bars("),
        ("beat_dur", "beat_dur("),
    ]  # fmt: skip
    assert found.auto and found.start == 6
    assert [i.label for i in lang.complete(["Clock."], 1, 6).items][:2] == ["bpm", "meter"]
    assert [i.insert for i in lang.complete(["Scale.m"], 1, 7).items] == ["major", "minor"]
    assert [i.label for i in lang.complete(["Root."], 1, 5).items] == ["default"]


def test_the_views_complete_their_calls(lang):
    assert [i.insert for i in lang.complete(["jcpar."], 1, 6).items] == ["focus(", "page("]
    assert [i.label for i in lang.complete(["jcmix[3].b"], 1, 10).items] == ["bind"]
    assert "stop_all" in [i.label for i in lang.complete(["jclaunch.s"], 1, 10).items]
    assert "jcmix" in [i.label for i in lang.complete(["jcm"], 1, 3).items]


def test_a_synth_of_two_letters_is_written_with_synthdefs():
    language = RenardoLanguage()
    language.set_synths([{"name": "fm"}, {"name": "pluck"}])
    text = 'a4 >> SynthDefs["fm"]([0, 2], dur=1/4, lpf=800)'
    call = language.player_call(text, 1)
    assert call.synth == "fm" and "lpf" in call.values  # the player view knows it
    assert language.lint(text) == []
    assert [p.message for p in language.lint("a4 >> fm([0])")] == [
        'fm is a player\'s name: SynthDefs["fm"](…)'
    ]
    hint = language.fix("TypeError", "'EmptyPlayer' object is not callable", "a4 >> fm([0])")
    assert hint == 'fm: two letters are a player; write SynthDefs["fm"](…)'


def test_a_name_that_hides_one_of_renardos_is_flagged():
    from jamcoder.backends.renardo.language import RenardoLanguage

    language = RenardoLanguage()
    language.set_attributes([], {}, ["rest", "var", "linvar"])
    text = "rest = 2\nnk = 3\n_rest = 4\nfade = linvar([0, 1], 8)\n"
    found = [(p.line, p.message) for p in language.lint(text)]
    assert found == [(1, "rest is Renardo's; this name hides it")]


def test_midi_out_is_offered_with_its_channel_and_without_effects():
    lang = RenardoLanguage()
    lang.set_synths([{"name": "pluck", "args": {}}, {"name": "pads", "args": {}}])
    lang.set_attributes(["amp", "dur"], {"lpf": {"lpf": 0, "lpr": 1}})
    found = lang.complete(["m1 >> Mi"], 1, 8)
    assert [i.insert for i in found.items] == ["MidiOut("]
    params = [i.insert for i in lang.complete(["m1 >> MidiOut([0], "], 1, 18).items]
    assert params[0] == "channel=" and "dur=" in params and "lpf=" not in params
    assert "lpf=" in [i.insert for i in lang.complete(["p1 >> pluck([0], "], 1, 17).items]
    assert "MIDI" in lang.hint("m1 >> MidiOut(", 14)
    assert lang.hint("m1 >> midi([0], channel=9)", 18).startswith("channel: MIDI channel from 0")
    assert not lang.lint("m1 >> MidiOut([0, 2], channel=1)\n")


def test_a_parameter_twice_on_a_controls_page_is_flagged():
    from jamcoder.backends.renardo.language import RenardoLanguage

    text = 'jcctl.page(1, knobs=["b1.lpf", "p1.room"],\n           faders=["b1.amp", "b1.lpf"])\n'
    found = [(p.line, p.start, p.message) for p in RenardoLanguage().lint(text)]
    assert found == [(2, 29, "b1.lpf is on this page already")]  # the second one
    assert RenardoLanguage().lint('jcctl.page(2, knobs=["b1.lpf"], faders=["p1.lpf"])') == []


def test_a_preset_macro(lang):
    lang.presets = {"pads": {"wide": {"room": "0.9"}}}
    found = lang.expand("p1 >> pads:wide", 15)
    assert found.start == 10 and found.comment == "pads:wide"
    assert found.snippet == "(${1:[0, 2, 4]}, dur=${2:4}, room=${3:0.9})"
    assert lang.expand("p1 >> pads:nope", 15) is None
    assert [i.label for i in lang.complete(["p1 >> pads:w"], 1, 12).items] == ["♪ wide"]
    line = "p1 >> pads:wide([0, 2], amp=1)"
    found = lang.expand(line, 15)  # before a call: its sound only
    assert found.sound == {"room": "0.9"} and not found.snippet
    assert lang.expand("p1 >> pads:wide()", 15).after == 2  # the empty pair goes


def test_a_drum_pattern_is_a_preset_of_play(lang):
    lang.presets = sounds.load(None)
    found = lang.expand("d1 >> play:rock", 15)
    assert found.snippet.startswith('("<x   x   >') and found.comment == "play:rock"
    assert lang.expand('d1 >> play:rock("x-o-", amp=1)', 15).sound["_"].startswith('"<x')


def test_knob_chord_and_effects_macros(lang):
    lang.presets = sounds.load(None)
    found = lang.expand("p1 >> pluck([0], lpf=:knob", 26)
    assert found.learn and found.start == 21
    assert found.snippet == "jcmidi.cc(${1:21}).hz(200, 8000, default=8000)"
    assert lang.expand("knob = 1; lpf=knob", 18) is None  # no :: a variable
    major = lambda name: ([0, 2, 4, 5, 7, 9, 11], 0, 5)  # noqa: E731
    found = lang.expand("p1 >> pluck([0, :Am7", 20, major)
    assert found.start == 16 and found.snippet == "(5, 7, 9, 11)"
    found = lang.expand("p1 >> pluck([:D, 2], root=2", 15, major)  # the line's root: D is 0
    assert found.snippet == "(0, 2, 4)"
    assert lang.expand("p1 >> pluck(dur=1, x=:Am7", 25, major) is None  # no note list
    found = lang.expand("p1 >> pluck([0], :dub, dur=1)", 21)
    assert found.sound["echo"] == "0.5" and found.after == 2  # its comma goes
    assert lang.expand("x = :dub", 8) is None  # not in a player call
    labels = [i.label for i in lang.complete(["p1 >> pluck([0], :d"], 1, 19).items]
    assert labels == [":dub", ":dirt", ":dry"]
    assert [i.label for i in lang.complete(["p1 >> pluck([0], lpf=:"], 1, 22).items][0] == ":knob"


def test_copy_and_every_macros(lang):
    text = 'p1 >> pluck([0, 2], dur=1/2).every(4, "reverse")\np2 >> :p1'
    found = lang.expand("p2 >> :p1", 9, text=text, line=2)
    assert found.start == 6
    assert found.snippet == 'pluck([0, 2], dur=1/2).every(4, "reverse")$0'
    assert lang.expand("p2 >> :p9", 9, text=text, line=2) is None  # no such player
    labels = lang.complete(["p1 >> pluck([0])", "p2 >> :"], 2, 7).items
    assert [(i.label, i.detail) for i in labels] == [(":p1", "pluck([0])")]
    found = lang.expand("p1 >> pluck([0, 2]) :rev8", 25)
    assert found.start == 19 and found.snippet == '.every(8, "reverse")$0'
    assert lang.expand("p1 >> pluck([0]):stut", 21).snippet == '.every(${1:4}, "stutter", 4)$0'
    assert lang.expand("p1 >> pluck([0, :rev4", 21) is None  # inside the call
    assert lang.expand("if f():rev4", 11) is None  # no player
    labels = [i.label for i in lang.complete(["p1 >> pluck([0]):"], 1, 17).items]
    assert labels[:2] == [":rev4", ":shuf4"]


def test_macro_files_take_values_from_the_line_above(lang):
    lang.macros = macros.load([macros.BUILTIN_DIR])
    text = "p1 >> pluck([0, 2])\n:harm2"
    found = lang.expand(":harm2", 6, text=text, line=2)
    assert found.snippet == "p2 >> pluck(p1.pitch) + 2"
    assert ":harm{steps}" in [i.label for i in lang.complete(["p1 >> pluck()", ":h"], 2, 2).items]


def test_macro_files(lang, tmp_path):
    lang.macros = macros.load([macros.BUILTIN_DIR])
    assert lang.expand("p1 >> pluck([0], lpf=:lin200-4000/16", 36).snippet == (
        "linvar([200, 4000], 16)"
    )
    assert lang.expand("x = :e3/8", 9).snippet == "PDur(3, 8)"
    assert lang.expand("x = e3/8", 8) is None


def test_after_scale_dot_only_scales_never_other_words():
    lang = RenardoLanguage()
    lang.scales = {"major": [0, 2, 4, 5, 7, 9, 11], "minor": [0, 2, 3, 5, 7, 8, 10]}
    text = "p1 >> marimba([0, 2], scale=Scale.m"
    found = lang.complete([text], 1, len(text))
    assert [i.label for i in found.items] == ["major", "minor"]
    text = "p1 >> marimba([0, 2], scale=Scale.q"  # no scale: nothing, not the set's words
    assert lang.complete([text], 1, len(text)) is None


def test_parameters_neither_the_synth_nor_an_effect_knows():
    lang = RenardoLanguage()
    line = "k1 >> fmsyn([0], dur=4, fcut=2, dxv=0.7, room=0.5, atk=1, pitch=3)"
    synths = [{"name": "fmsyn", "args": {"amp": 1}, "params": [["amp", 1], ["dxv", 0]]}]
    lang.set_synths(synths)
    assert lang.lint(line) == []  # the effects are not known yet: nothing is said
    lang.set_attributes(["amp", "dur"], {"reverb": {"room": 0, "mix": 0.1}})
    (problem,) = lang.lint(line)
    assert problem.message == "fcut: not in fmsyn"
    assert line[problem.start : problem.end] == "fcut=2"
    assert lang.unheard(lang.player_call(line, 1)) == ["fcut"]
    assert lang.unheard_names("fmsyn", ["fcut", "dxv", "room", "osync"]) == ["fcut", "osync"]
    lang.set_synths([{**synths[0], "params": [["amp", 1], ["dxv", 0], ["fcut", 1]]}])
    assert lang.lint(line) == []  # the synth has it now
    lang.set_synths([{"name": "fmsyn", "args": {"amp": 1}}])  # no file: nothing is known
    assert lang.lint(line) == []


def test_a_comment_in_brackets_completes_the_visuals(lang):
    from jamcoder import launcher
    from jamcoder.backends.renardo import language

    assert tuple(language.VISUALS) == launcher.VISUALS
    text = 'd1 >> play("x")\n{}\nb1 >> bass()'

    def found(line):
        return labels(complete(lang, line, text.format(line)))

    assert found("# [") == ["punchcard", "spectrum", "level", "scope", "keyboard"]
    assert found("# [sp") == ["spectrum"] and found("p1 >> pluck()  # [p") == ["punchcard"]
    others = ["spectrum", "level", "scope", "keyboard", "names"]
    assert found("# [punchcard ") == ["d1", "b1", *others, "4", "8", "16", "32"]
    grouped = "drums = Group(d1, b1)\nd1 >> play()\n"
    assert labels(complete(lang, "# [level d", grouped + "# [level d")) == ["d1", "drums"]
    assert "names" not in found("# [level ") + found("# [punchcard names ")
    assert found("# [punchcard d1 b") == ["b1"]
    assert found("# [punchcard d1 1") == ["16"]
    assert found("# [punchcard d1 16 ") == ["b1", *others]
    for line in ("# [1 p", "# [scene s", "# p", "# [punchcard d1] s", "# d1 >> p"):
        assert complete(lang, line, text.format(line)) is None


def test_an_after_without_players_counts_only_as_a_scenes_own(lang):
    text = "Clock.bpm = 120\nafter(bars=4)\n\n# [scene a]\nd1 >> play('x')\n\nafter(bars=4)\n"
    found = [(p.line, p.message) for p in lang.lint(text) if p.message.startswith("after")]
    assert found == [(2, LONELY_AFTER)]


def test_an_after_with_a_player_is_no_slip(lang):
    text = "d1 >> play('x')\nafter(bars=4)\n"
    assert not [p for p in lang.lint(text) if p.message.startswith("after")]
