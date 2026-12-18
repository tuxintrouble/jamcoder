from jamcoder import photo_colours as pc


def forest() -> list[tuple[int, int, int]]:
    """Dark greens with a few yellow and pink flowers."""
    pixels = [(35, 70, 42)] * 3000 + [(22, 46, 28)] * 2500 + [(100, 132, 96)] * 800
    return pixels + [(230, 190, 40)] * 70 + [(200, 60, 140)] * 60


def test_a_photo_falls_into_groups_largest_first():
    found = pc.groups(forest())
    assert found[0].colour == "#23462a" and abs(sum(g.share for g in found) - 1) < 1e-9
    assert any(g.colour == "#e6be28" for g in found)  # the flowers keep a group


def test_the_flowers_are_the_accents_the_greens_the_ground():
    found = pc.groups(forest())
    first = pc.suggestions(found)
    assert not pc.light(found)
    assert first[0].ground in ("#23462a", "#162e1c")
    accents = {s.accent for s in first}
    assert {"#e6be28", "#c83c8c"} & accents
    assert len(first) == len(set(first))  # none twice


def test_fog_has_a_ground_but_no_accent():
    fog = [(200 + i % 20, 203 + i % 20, 208 + i % 20) for i in range(2000)]
    found = pc.groups(fog)
    assert pc.light(found)
    assert all(s.accent is None and s.ground for s in pc.suggestions(found))


def test_nothing_in_nothing_out():
    assert pc.groups([]) == [] and pc.suggestions([]) == []
