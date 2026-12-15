from jamcoder import device_colours as dc
from jamcoder.track_colours import PALETTE


def test_devices_get_named_colours_or_the_next_free_one():
    rules = dc.parse("sky = nano, nothing = apc, pink=")
    assert rules == [("sky", "nano")]
    order = ["APC mini mk2", "nanoKONTROL2", "Launchpad"]
    assert dc.colour_of("nanoKONTROL2", order, rules) == PALETTE["sky"]
    assert dc.colour_of("APC mini mk2", order, rules) == PALETTE["orange"]
    assert dc.colour_of("Launchpad", order, rules) == PALETTE["magenta"]  # sky is named
    assert dc.colour_of("Launchpad", order, []) == PALETTE["magenta"]
    assert dc.colour_of("new", order, []) == PALETTE["lime"]  # not come yet: the next
