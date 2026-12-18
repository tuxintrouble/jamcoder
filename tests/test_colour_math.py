from jamcoder.colour_math import contrast, distance, from_oklch, hue_gap, oklch, readable


def test_oklch_goes_there_and_back():
    for colour in ("#f0a020", "#1e1f24", "#000000", "#ffffff", "#4cc3ff", "#ff0000"):
        assert from_oklch(*oklch(colour)) == colour


def test_a_colour_too_vivid_for_the_screen_keeps_lightness_and_hue():
    vivid = from_oklch(0.7, 0.4, 150)
    lightness, chroma, hue = oklch(vivid)
    assert abs(lightness - 0.7) < 0.01 and abs(hue - 150) < 2 and chroma < 0.4


def test_contrast_is_wcag():
    assert round(contrast("#000000", "#ffffff"), 1) == 21.0
    assert contrast("#777777", "#777777") == 1.0
    assert round(contrast("#e6e6e6", "#1e1f24"), 2) == 13.18


def test_distance_and_hue_gap():
    assert distance("#f0a020", "#f0a020") == 0
    assert distance("#000000", "#ffffff") > 0.9
    assert hue_gap(350, 10) == 20 and hue_gap(10, 190) == 180


def test_readable_moves_lightness_only_as_far_as_needed():
    assert readable("#e6e6e6", "#1e1f24", 7) == "#e6e6e6"
    darker = readable("#f0a020", "#fafafa", 3)  # orange on white: darker
    assert 3 <= contrast(darker, "#fafafa") < 3.1
    assert abs(oklch(darker)[2] - oklch("#f0a020")[2]) < 3
    # grey on grey cannot reach 21: the best end
    assert readable("#808080", "#000000", 30) == "#ffffff"
