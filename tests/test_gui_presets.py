"""Presets in the editor: a sound saved from a line, put into another."""

import json

import pytest
from gui_helpers import pump, selection, shot, type_text, until

from jamcoder import sounds

pytestmark = pytest.mark.gui

SOFT = "amp=0.8, sus=2, lpf=1500, room=0.4, mix=0.3"  # preset_files/pluck.json


def test_a_preset_put_in_again_keeps_the_colours(app):
    """The same text again: Tk took the line's tags, the highlighter colours it anew."""
    type_text(app, "p1 >> pluck([0, 2], dur=1, amp=0.5)")
    for _ in range(2):
        app.tab.text.mark_set("insert", "1.10")
        app.tab.put_sound(sounds.load(None)["pluck"]["soft"])
        pump(app, 0.4)
    assert "synth" in app.tab.text.tag_names("1.8") and "number" in app.tab.text.tag_names("1.13")


def test_a_preset_sets_its_values_the_rest_stays(app):
    type_text(app, "p1 >> pluck([0, 2], amp=0.5, dur=1/2, room=0.9, chop=0)")
    assert app.save_preset("airy")
    saved = json.loads((app.config_dir / "presets" / "pluck.json").read_text())
    assert saved == {"airy": {"amp": "0.5", "room": "0.9"}}  # no notes, no dur, no chop=0
    assert "airy" in app.backend.language.presets["pluck"]
    app.tab.put_sound(sounds.load(None)["pluck"]["soft"])
    pump(app)
    assert app.tab.get_text() == f"p1 >> pluck([0, 2], dur=1/2, chop=0, {SOFT})"
    assert selection(app.tab) == "0.8"  # Tab goes through the values
    app.tab.end_snippet()
    app.tab.put_sound({"echo": "0.5"})  # chop, lpf … not named: they stay
    pump(app)
    assert app.tab.get_text() == f"p1 >> pluck([0, 2], dur=1/2, chop=0, {SOFT}, echo=0.5)"


def test_the_completion_offers_the_synths_presets(app):
    type_text(app, "p1 >> pluck([0, 2], dur=1/2, room=0.9, shape=0.3, so)")
    app.tab.text.mark_set("insert", "1.end -1c")
    app.tab.complete()
    pump(app)
    assert app.tab.popup.selected.label == "♪ soft"
    app.tab.accept_completion()
    pump(app)
    assert app.tab.get_text() == f"p1 >> pluck([0, 2], dur=1/2, shape=0.3, {SOFT})"


def test_no_player_line_no_preset(app):
    type_text(app, "x = 1")
    assert not app.save_preset("x")
    app.choose_preset()
    assert app.palette is None or not getattr(app.palette, "open", True)


def test_the_keyboard_takes_a_preset_into_fx(app):
    window = app.show_keyboard()
    pump(app)
    window.synth.set("pluck")
    window.fx.set("chop=2, room=0.9")
    window._preset_names()
    assert "soft" in window.preset_box.cget("values")
    window.preset.set("soft")
    window._preset_chosen()
    assert window.fx.get() == "chop=2, amp=0.8, sus=2, lpf=1500, room=0.4, mix=0.3"
    assert app.backend.keyboard_effects == window.fx.get()  # heard at once
    window.synth.set("bass")
    window.preset.set("deep")
    window._preset_chosen()  # not its oct=4: the keys play where they are
    assert "oct" not in window.fx.get() and "lpf=600" in window.fx.get()
    shot(app, "keyboard_presets", window.window)


def test_another_synth_takes_out_of_fx_what_it_does_not_hear(app):
    """A preset of jc_amsyn, then bass: the amsyn's own arguments go, the
    effects stay, and the arpeggio's code gets only what bass hears."""
    window = app.show_keyboard()
    pump(app)
    language = app.backend.language
    assert language.unheard_names("bass", ["osync", "lpf", "rel"]) == ["osync"]
    window.fx.set("osync=1, omix=0.5, lpf=900, room=0.3")
    window.synth.set("bass")
    window._synth_chosen()
    assert window.fx.get() == "lpf=900, room=0.3"
    assert app.backend.keyboard_effects == "lpf=900, room=0.3"  # heard so at once
    window.fx.set("osync=1, lpf=900")  # typed by hand: the code gets only what it hears
    assert app.keyboard_effects("bass") == "lpf=900"
    assert app.keyboard_effects() == "osync=1, lpf=900"


def test_plus_minus_step_the_presets_and_synths_wherever_the_focus_is(app):
    window = app.show_keyboard()
    pump(app)
    box, canvas = window.synth_box, window.canvas
    names = list(box.cget("values"))
    presets = app.backend.language.presets
    window.synth.set("pluck")
    window.fx.set("chop=2")
    canvas.focus_force()
    canvas.event_generate("<KeyPress-plus>")  # on the keys: pluck's first preset
    pump(app)
    first, second = list(presets["pluck"])[:2]
    assert window.preset.get() == first and app.root.focus_get() is canvas
    window.preset_box.focus_force()
    window.preset_box.event_generate("<KeyPress-KP_Add>")  # in a box too
    assert window.preset.get() == second
    assert window.fx.get().startswith("chop=2, ") and "sus=2" not in window.fx.get()  # not soft's
    box.event_generate("<KeyPress-minus>")
    assert window.preset.get() == first and "sus=2" in window.fx.get()
    after = names[names.index("pluck") + 1]  # the next synth, with presets or not
    window.preset.set(list(presets["pluck"])[-1])
    canvas.event_generate("<KeyPress-plus>")  # past pluck's last: the next synth
    first = list(presets.get(after, {}))[:1]
    assert window.synth.get() == after and window.preset.get() == (first[0] if first else "")
    canvas.event_generate("<KeyPress-minus>")  # and back: pluck's last
    assert window.synth.get() == "pluck" and window.preset.get() == list(presets["pluck"])[-1]
    window.fx_entry.focus_force()
    pump(app)
    window.fx_entry.event_generate("<KeyPress-minus>")  # typing in fx: a minus
    assert window.synth.get() == "pluck"


def test_ctrl_a_and_ctrl_end_work_in_a_field(app):
    window = app.show_keyboard()
    pump(app)
    entry = window.fx_entry
    window.fx.set("lpf=800, room=0.4")
    entry.focus_force()
    pump(app)
    entry.icursor(3)
    entry.event_generate("<Control-a>")
    assert entry.selection_present() and entry.index("sel.first") == 0
    entry.event_generate("<Control-End>")
    assert not entry.selection_present() and entry.index("insert") == len(window.fx.get())
    entry.event_generate("<Control-Home>")
    assert entry.index("insert") == 0


def test_a_synth_colon_preset_becomes_the_call(app):
    tab = app.tab
    type_text(app, "p1 >> pluck:soft")
    tab.text.focus_force()
    tab.text.event_generate("<KeyPress-parenleft>", when="now")
    pump(app)
    assert tab.get_text() == f"# pluck:soft\np1 >> pluck([0, 2, 4, 7], dur=1/2, {SOFT})"
    assert selection(tab) == "[0, 2, 4, 7]"  # the notes first, then Tab through the rest
    tab.set_text("")
    type_text(app, "b1 >> bass:")
    tab.text.event_generate("<KeyRelease-colon>")  # the presets open by themselves
    pump(app)
    assert [i.label for i in tab.popup.items] == ["♪ deep", "♪ dirty"]
    tab.popup.move(1)
    tab.accept_completion()
    pump(app)
    assert tab.get_text().startswith(
        "# bass:dirty\nb1 >> bass([0, 0, 3, 4], dur=1/2, amp=0.2, oct=5, shape"
    )
    tab.set_text("")
    type_text(app, "p2 >> pluck:nonsense")
    tab.text.event_generate("<KeyPress-parenleft>", when="now")
    pump(app)
    assert tab.get_text().startswith("p2 >> pluck:nonsense(")  # no preset: as typed


def test_a_colon_before_a_call_puts_only_the_sound_in(app):
    tab = app.tab
    line = "p1 >> pluck([0, P[2, 4]], dur=[1, 1/2], amp=0.5, chop=2)"
    type_text(app, line)
    tab.text.mark_set("insert", "1.11")  # before the bracket
    tab.text.insert("insert", ":")
    tab.text.event_generate("<KeyRelease-colon>")
    pump(app)
    assert [i.label for i in tab.popup.items][:2] == ["♪ soft", "♪ bright"]
    tab.accept_completion()
    pump(app)
    expected = f"# pluck:soft\np1 >> pluck([0, P[2, 4]], dur=[1, 1/2], chop=2, {SOFT})"
    assert tab.get_text() == expected  # notes, rhythm and chop stay; amp is soft's
    assert selection(tab) == "0.8"
    tab.end_snippet()
    tab.text.edit_undo()
    pump(app)
    assert tab.get_text() == line.replace("(", ":soft(", 1)  # one step: back to as typed
    tab.set_text(line)
    tab.text.mark_set("insert", "1.11")
    tab.text.insert("insert", ":soft")
    tab._tab()  # Tab does it too
    pump(app)
    assert tab.get_text() == expected
    tab.end_snippet()
    tab.text.mark_set("insert", "2.11")
    tab.text.insert("insert", ":bright")
    tab._tab()  # another preset: its name in the comment, not a second one
    pump(app)
    assert tab.get_text().startswith("# pluck:bright\np1 >> pluck([0, P[2, 4]], dur=[1, 1/2]")


def test_dollar_macros_with_tab(app):
    tab = app.tab
    tab.set_text("p1 >> pluck([0, :Am7")
    tab.text.mark_set("insert", "1.end")
    tab._tab()
    pump(app)
    assert tab.get_text() == "p1 >> pluck([0, (5, 7, 9, 11)"
    tab.set_text("p1 >> pluck([0, 2], :dub, dur=1, room=0.1)")
    tab.text.mark_set("insert", "1.24")
    tab._tab()
    pump(app)
    text = tab.get_text()
    assert text.startswith("p1 >> pluck([0, 2], dur=1, echo=0.5,") and "room=0.6" in text
    assert "room=0.1" not in text
    tab.end_snippet()
    tab.set_text("p1 >> pluck([0], lpf=:knob)")
    tab.text.mark_set("insert", "1.26")
    learned = app.backend.capabilities.controller
    tab._tab()
    pump(app)
    if learned:  # MIDI learn behind the =: offline CC 1 "moves" at once
        assert tab.get_text() == "p1 >> pluck([0], lpf=jcmidi.cc(1).hz(200, 8000))"
    else:  # no controller: the knob as code, its number to fill in
        assert tab.get_text() == "p1 >> pluck([0], lpf=jcmidi.cc(21).hz(200, 8000, default=8000))"
        assert selection(tab) == "21"
    tab.end_snippet()
    tab.set_text("p1 >> pluck([0, 2], dur=1/2)\np2 >> :p1")
    tab.text.mark_set("insert", "2.end")
    tab._tab()
    pump(app)
    assert tab.get_text().endswith("p2 >> pluck([0, 2], dur=1/2)")
    tab.text.insert("insert", ":rev8")
    tab._tab()
    pump(app)
    assert tab.get_text().endswith('p2 >> pluck([0, 2], dur=1/2).every(8, "reverse")')


def test_a_drum_pattern_into_a_play_line(app):
    tab = app.tab
    tab.set_text('d1 >> play("x-o-", amp=0.8)')
    tab.text.mark_set("insert", "1.10")
    tab.text.insert("insert", ":rock")
    tab._tab()
    pump(app)
    assert tab.get_text() == '# play:rock\nd1 >> play("<x   x   ><  o   o ><-------->", amp=0.8)'


def test_macros_are_managed_as_files(app):
    path = app.new_macro("half")
    pump(app)
    assert path is not None and app.tab.document.path == app.macro_dir / "half.py"
    app.tab.set_text("# half: half of a value\n# trigger: half:{x}\n{x} / 2\n")
    app.save()
    pump(app)
    assert any(m.name == "half" for m in app.backend.language.macros)  # in use once saved
    app.new_file()
    app.tab.set_text("x = :half:3")
    app.tab.text.mark_set("insert", "1.end")
    app.tab._tab()
    assert app.tab.get_text() == "x = 3 / 2"
    app.tab.set_text("p1 >> pluck([0], amp=0.5, room=0.3, echo=0.2)")
    assert app.save_preset("wet", effects_only=True)
    assert app.backend.language.presets["effects"]["wet"] == {"room": "0.3", "echo": "0.2"}
    app.macro_palette()
    pump(app)
    assert any(":knob" in label for label, _ in app.palette.entries)
    shot(app, "macros_palette", app.palette.window)


def test_edit_presets_opens_the_synths_own_file(app):
    type_text(app, "p1 >> pluck([0, 2])")
    app.edit_presets()
    labels = [label for label, _ in app.palette.entries]
    app.palette.close()
    tab = app._edit_presets("pluck")
    path = app.config_dir / "presets" / "pluck.json"
    assert tab is not None and tab.document.path == path
    assert (
        json.loads(path.read_text()) == sounds.load(None)["pluck"]
    )  # the built-in ones, to change
    path.write_text('{"soft": null}')
    app._load_presets()
    assert "soft" not in app.backend.language.presets["pluck"]
    assert labels[0].startswith("pluck   soft")  # the line's synth first


def test_the_keyboards_presets_skip_drum_patterns_and_effects(app):
    from jamcoder.keyboard_window import KeyboardWindow

    synths = ["pads", "play", "acidbass", "pluck"]
    presets = app.backend.language.presets
    fx = []
    window = KeyboardWindow(
        app.root, app.theme, lambda *a: None, lambda s: None, synths, lambda: None,
        lambda: None, set_fx=fx.append, fx='room=0.3, _="x-o-"',
        presets=lambda s: presets.get(s, {}),
    )  # fmt: skip
    assert window.fx.get() == "room=0.3"  # a pattern that got in once goes
    window.synth.set("pads")
    window._step_preset(-1)  # pads' last, onto room=0.3
    window._step_preset(1)  # past pads: not play's patterns; acidbass has none: alone
    assert window.synth.get() == "acidbass" and window.preset.get() == ""
    assert window.fx.get() == "room=0.3"  # the fx from before the presets
    window._step_preset(1)  # pluck's first
    assert window.synth.get() == "pluck" and window.preset.get() == list(presets["pluck"])[0]
    first = presets["pluck"][list(presets["pluck"])[0]]
    assert window.fx.get() == sounds.merged("room=0.3", first, drop=("oct", "_"))  # not pads'
    window.close()


def test_the_keys_held_go_into_the_code_as_a_chord(app):
    app._keyboard_state = {"present": True, "pressed": [60, 64, 67], "synth": "pluck"}
    type_text(app, "p1 >> pluck([0, ")
    app.chord_to_code()
    assert app.tab.get_text() == "p1 >> pluck([0, (0, 2, 4)"
    type_text(app, "], oct=4)\n\n")
    app.tab.text.mark_set("insert", "1.13")  # [|0: the line's oct=4 is an octave lower
    app.chord_to_code()
    assert app.tab.get_text().startswith("p1 >> pluck([(7, 9, 11), 0")
    app.tab.text.delete("1.0", "end")
    app.chord_to_code()  # no note list here: a new player
    assert app.tab.get_text().strip().startswith("k1 >> pluck([(0, 2, 4)], dur=4")
    app._keyboard_state = {"present": True, "pressed": []}
    app.chord_to_code()
    assert "hold some keys" in app.status_msg.get()


def test_amsynths_banks_become_presets_of_jc_amsyn(app, tmp_path):
    banks = tmp_path / "banks"
    banks.mkdir()
    (banks / "a.bank").write_text(
        "amSynth\n<preset> <name> Soft Pad\n<parameter> amp_attack 0.9\n"
        "<preset> <name> New Preset\n<parameter> amp_attack 0\n",
        encoding="utf-8",
    )
    assert app.import_amsynth([banks]) == 1
    assert "soft_pad" in app.backend.language.presets["jc_amsyn"]
    assert "jc_amsyn: 1 presets from 1 banks" in app.status_msg.get()
    assert app.import_amsynth([tmp_path / "none"]) == 0
    assert "no banks" in app.status_msg.get()


def test_dx7_cartridges_become_voices_of_jc_fmsyn(app, tmp_path):
    from test_dx7 import cartridge, init_voice

    syx = tmp_path / "rom1a.syx"
    syx.write_bytes(cartridge([init_voice("BRASS   1", alg=17)]))
    loaded = []
    app.backend.load_table = lambda buf, values: loaded.append((buf, len(values)))
    assert app.import_dx7([syx]) == (2, 2)  # the brass and an INIT VOICE
    assert app.backend.language.presets["jc_fmsyn"]["brass_1"] == {"dxv": "0"}
    assert loaded == [(1023, 2 * 140)]
    assert "jc_fmsyn: 2 new voices, 2 in all" in app.status_msg.get()
    assert len(app._synth_tables()[1023]) == 2 * 140  # what the engine gets at each start
    assert app.import_dx7([]) == (0, 0) and "no cartridges" in app.status_msg.get()


def test_a_presets_menu_opens_its_presets_not_the_synths_file(app):
    app.show_browser("Synths")
    browser = app.browser
    until(app, lambda: browser.synths.exists("pads"))
    browser.synths.selection_set("pads")
    pump(app)
    browser.choose_preset("wide")
    browser.edit_presets()
    path = app.tab.document.path
    assert path.name == "pads.json" and path.parent.name == "presets"


def test_a_presets_row_is_heard_with_its_sound_and_goes_to_the_keyboard(app):
    app.show_browser("Synths")
    browser = app.browser
    until(app, lambda: browser.synths.exists("pads"))
    sound = app.backend.language.presets["pads"]["wide"]
    browser.synths.selection_set("pads")
    pump(app)
    browser.choose_preset("wide")
    browser.preview_synth()
    played = app.backend.previews[-1]
    assert played[:2] == ("synth", "pads") and played[2]  # not the bare synth
    assert all(played[2][k] == float(v) for k, v in sound.items() if k in played[2])
    pump(app, 0.5)
    shot(app, "browser-keyboard-button", browser.window)
    browser.synth_to_keyboard()
    window = app.keyboard_window
    assert window is not None and window.synth.get() == "pads"
    assert window.preset.get() == "wide"
    assert "keyboard: pads:wide" in app.status_msg.get()


def test_preset_numbers_keep_only_numbers():
    from jamcoder.browser import preset_numbers

    assert preset_numbers({"cut": "0.5", "dxv": "3", "dur": "[1, 2]", "x": "var([0,1])"}) == {
        "cut": 0.5, "dxv": 3.0,
    }  # fmt: skip


def test_a_synth_the_check_found_wrong_is_marked_and_said(app):
    from jamcoder.synth_check import Result

    app.synth_problems = {"pads": Result("pads", ["nan"], "C2, after 0.01 s")}
    app.show_browser("Synths")
    browser = app.browser
    until(app, lambda: browser.synths.exists("pads"))
    browser.show_synths()
    assert "problem" in browser.synths.item("pads", "tags")
    assert browser.synths.set("pads", "sound").startswith("⚠ NaN or Inf")
    assert "⚠ NaN or Inf: silences the output (C2" in browser._synth_tip("pads")
    app._keyboard_synth("pads")
    assert "pads: NaN or Inf" in app.status_msg.get()
    assert app.check_synths() is False  # offline: no .scd files to check


@pytest.mark.parametrize("comma", [",", ""])
def test_a_preset_typed_before_a_call_over_several_lines(app, comma):
    language = app.backend.language
    language.presets.setdefault("pluck", {})["two"] = {"amp": "4", "pan": "0"}
    text = f"k1 >> pluck:two(\n    [(-2, 0, 2)],\n    dur=4,\n    room=0.7,\n    amp=1{comma}\n)"
    type_text(app, text)
    app.tab.text.mark_set("insert", "1.15")  # before the bracket
    assert app.tab.expand_macro()
    pump(app)
    assert app.tab.get_text() == (
        "# pluck:two\nk1 >> pluck(\n    [(-2, 0, 2)],\n    dur=4,\n    room=0.7,\n"
        "    amp=4,\n    pan=0,\n)"
    )
    assert selection(app.tab) == "4"


def test_a_preset_before_a_call_that_does_not_parse_stays_out_of_it(app):
    app.backend.language.presets.setdefault("pluck", {})["two"] = {"amp": "4"}
    type_text(app, "k1 >> pluck:two([0, 2], dur=, room=1)")
    app.tab.text.mark_set("insert", "1.15")
    app.tab.expand_macro()
    assert "k1 >> pluck([0, 2], dur=, room=1)" in app.tab.get_text()


def test_the_arrows_go_from_a_synth_to_its_presets_and_back(app):
    app.show_browser("Synths")
    browser = app.browser
    until(app, lambda: browser.synths.exists("pads"))
    browser.synths.selection_set("pads")
    pump(app)
    browser.synths.focus_force()
    pump(app)
    browser.synths.event_generate("<Right>")
    pump(app)
    assert browser.window.focus_get() is browser.presets
    assert browser.selected_synth() == ("pads", "wide")
    browser.presets.event_generate("<Down>")
    pump(app)
    assert browser.selected_synth() == ("pads", "dark")
    shot(app, "browser_presets", browser.window)
    browser.show_synths()  # a list drawn anew: still chosen
    assert browser.selected_synth() == ("pads", "dark")
    browser.presets.event_generate("<Left>")
    pump(app)
    assert browser.window.focus_get() is browser.synths
    assert browser.selected_synth() == ("pads", None)  # the synth itself again
    browser.synths.event_generate("<Down>")
    pump(app)
    assert browser._presets_of == browser.selected_synth()[0] != "pads"
