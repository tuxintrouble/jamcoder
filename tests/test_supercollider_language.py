"""The .scd language: colours, completion, hints, brackets, sclang's errors."""

from jamcoder.backends.supercollider import language as sc
from jamcoder.highlight import Highlighter

LANG = sc.SuperColliderLanguage()


def tags(line, state=sc.START):
    tokens, end = sc.tokenize_line(line, state)
    return [(line[t.start : t.end], t.tag) for t in tokens], end


def test_colours_of_a_synth_line():
    found, _ = tags('var osc = SinOsc.ar(freq: 440, mul: 0.2) * ~amp; // \\x "y"')
    assert ("var", "keyword") in found and ("SinOsc", "builtin") in found
    assert ("freq", "param") in found and ("440", "number") in found
    assert ("~amp", "player") in found and found[-1] == ('// \\x "y"', "comment")
    found, _ = tags("SynthDef.new(\\fluffy, { |amp=1| Out.ar(0, amp) }).add;")
    assert ("\\fluffy", "synth") in found and ("SynthDef", "builtin") in found


def test_comments_and_strings_run_over_lines_and_nest():
    found, state = tags("x = 1; /* a /* b */")
    assert found[-1] == ("/* a /* b */", "comment") and state.quote == "/*"
    found, state = tags("still */ y = 2;", state)
    assert found[0] == ("still */", "comment") and ("2", "number") in found
    assert state == sc.START
    _found, state = tags('"open')
    assert state.quote == '"'
    found, state = tags('closed" + 1', state)
    assert found[0] == ('closed"', "string") and state == sc.START


def test_the_editor_colours_with_the_tabs_tokenizer():
    lines = Highlighter(tokenize=LANG.tokenizer()).update(["SinOsc.ar(440)"])
    assert [t.tag for t in lines[0][1]] == ["builtin", "number"]


def test_completion_of_ugens_rates_and_arguments():
    found = LANG.complete(["osc = SinO"], 1, 10)
    assert found.items[0].label == "SinOsc" and found.auto
    found = LANG.complete(["osc = SinOsc."], 1, 13)
    assert [i.label for i in found.items] == ["ar", "kr"]
    assert found.items[0].detail == "SinOsc.ar(freq: 440.0, phase: 0.0, mul: 1.0, add: 0.0)"
    found = LANG.complete(["osc = SinOsc.ar(440, "], 1, 21)
    assert [i.insert for i in found.items][:2] == ["freq: ", "phase: "]
    found = LANG.complete(["Env."], 1, 4)
    assert "perc" in [i.label for i in found.items]
    found = LANG.complete(["|amp=1, cutoff=800|", "x = cut"], 2, 7)
    assert found.items[0].label == "cutoff"


def test_hint_and_help_show_the_arguments():
    assert LANG.hint("RLPF.ar(osc, ", 13).startswith("RLPF.ar(in: 0.0, freq: 440.0")
    assert LANG.hint("osc = Pan2", 10).startswith("Pan2.ar(")
    assert "SinOsc.kr(" in LANG.help("SinOsc")


def test_brackets_that_do_not_close():
    problems = LANG.lint('Out.ar(0, [a, a)\n"(" // )\n(')
    assert [(p.line, p.message) for p in problems] == [
        (1, "'[' is never closed"),
        (3, "'(' is never closed"),
    ]
    assert [(p.line, p.message) for p in LANG.lint("a)\n(")] == [
        (1, "')' closes nothing"),
        (2, "'(' is never closed"),
    ]
    template = sc.TEMPLATE.format(name="fluffy")
    assert LANG.lint(template) == []
    # a ")" missing in the middle shows there, not at the "})" at the end
    lines = template.split("\n")
    middle = next(i for i, line in enumerate(lines) if "SinOsc.ar(" in line)
    lines[middle] = lines[middle].replace("0.5);", "0.5;")
    problems = LANG.lint("\n".join(lines))
    assert [(p.line, p.message) for p in problems] == [(middle + 1, "'(' is never closed")]


def test_sclangs_error_and_its_line():
    log = ["Loading SynthDef from x", "ERROR: syntax error, unexpected ';'",
           "  in interpreted text", "  line 3 char 24:", ""]  # fmt: skip
    assert sc.sclang_error(log) == ("syntax error, unexpected ';'", 3, 24)
    assert sc.sclang_error(["ERROR: Message 'ar' not understood."]) == (
        "Message 'ar' not understood.", 0, 0)  # fmt: skip
    assert sc.sclang_error(["all fine"]) is None


def test_the_template_names_its_synth():
    assert sc.synth_name(sc.TEMPLATE.format(name="fluffy")) == "fluffy"
