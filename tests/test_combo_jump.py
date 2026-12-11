from jamcoder import combo_jump
from jamcoder.combo_jump import match

SYNTHS = ["ambi", "bass", "keys", "pads", "piano", "pluck", "ppad", "saw"]


def test_a_letter_goes_to_the_next_entry_with_it_round_the_list():
    assert match(SYNTHS, -1, "p") == 3  # pads
    assert match(SYNTHS, 3, "pp") == 4  # piano
    assert match(SYNTHS, 6, "ppp") == 3  # after ppad: round to pads
    assert match(SYNTHS, 0, "K") == 2  # case does not matter


def test_letters_typed_quickly_are_a_word():
    assert match(SYNTHS, 3, "pl") == 5  # pluck
    assert match(SYNTHS, 5, "plu") == 5  # still fits: stays
    assert match(SYNTHS, -1, "pp") == 3  # the same letter twice: the next p, not "pp…"


def test_nothing_fits():
    assert match(SYNTHS, 2, "z") is None
    assert match(SYNTHS, 2, "pz") is None
    assert match([], -1, "a") is None
    assert match(SYNTHS, 2, "") is None


def test_step_goes_round_the_list():
    names = ["ambi", "keys", "pads"]
    assert combo_jump.step(names, "keys", 1) == "pads"
    assert combo_jump.step(names, "pads", 1) == "ambi"
    assert combo_jump.step(names, "ambi", -1) == "pads"
    assert combo_jump.step(names, "nosuch", 1) == "ambi"
    assert combo_jump.step(names, "nosuch", -1) == "pads"
    assert combo_jump.step([], "keys", 1) is None
