import pytest

from jamcoder import glow

pytest.importorskip("PIL")


def test_bar_has_a_soft_edge_and_the_wanted_opacity():
    sharp = glow.bar_image("#f0a020", 100, 10, 0, 100, vertical=False)
    soft = glow.bar_image("#f0a020", 100, 10, 60, 50, vertical=False)
    room = glow.margin(10, 60)
    assert sharp.size == (100 + 2, 10 + 2) and soft.size == (100 + 2 * room, 10 + 2 * room)
    middle = soft.getpixel((soft.width // 2, soft.height // 2))
    assert middle[:3] == (240, 160, 32) and 120 <= middle[3] <= 130  # half see-through
    edge = soft.getpixel((soft.width // 2, room - room // 2))  # above the bar: glow
    assert 0 < edge[3] < middle[3]
    assert sharp.getpixel((50, 0))[3] == 0  # no glow: nothing beside the bar
    upright = glow.bar_image("#f0a020", 100, 10, 0, 100, vertical=True)
    assert upright.size == (12, 102)


def test_images_are_kept_and_the_oldest_go():
    made = []
    images = glow.BarImages(lambda picture: made.append(picture) or len(made), size=2)
    first = images.get("#ffffff", 50, 8, 30, 80, False)
    assert images.get("#ffffff", 50, 8, 30, 80, False) == first and len(made) == 1
    images.get("#000000", 50, 8, 30, 80, False)
    images.get("#ff0000", 50, 8, 30, 80, False)  # the white one goes
    assert images.get("#ffffff", 50, 8, 30, 80, False) == 4
