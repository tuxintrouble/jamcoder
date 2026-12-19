from jamcoder import toolbar_icons
from jamcoder import toolbar_items as tb
from jamcoder.toolbar_items import LEFT, RIGHT, Group


def names(found):
    return [(g.name, g.side, g.items) for g in found]


def test_every_item_has_an_icon_and_the_defaults_are_items():
    assert all(item.icon in toolbar_icons.ICONS for item in tb.ITEMS)
    assert all(k in tb.BY_KEY for g in tb.DEFAULTS for k in g.items)


def test_groups_from_the_settings():
    assert names(tb.groups(None)) == names(tb.defaults())
    stored = [{"name": "a", "side": "up", "items": ["run", "nope", "run", 3]}, "x",
              {"items": ["run", "stop"]}]  # fmt: skip
    assert names(tb.groups(stored)) == [("a", LEFT, ["run"]), ("group", LEFT, ["stop"])]
    assert tb.groups([]) == []  # all taken out stays so
    assert tb.groups(tb.stored(tb.defaults())) == tb.defaults()


def test_buttons_move_in_and_between_groups():
    found = [Group("a", LEFT, ["browser", "inspect"]), Group("b", LEFT, ["piano"]),
             Group("c", RIGHT, ["run"])]  # fmt: skip
    assert names(tb.put(found, "piano", 0, 1))[0][2] == ["browser", "piano", "inspect"]
    assert names(tb.put(found, "browser", 0, 2))[0][2] == ["inspect", "browser"]
    assert names(tb.put(found, "mixer", 2))[2][2] == ["run", "mixer"]  # added
    assert names(tb.stepped(found, "inspect", -1))[0][2] == ["inspect", "browser"]
    moved = names(tb.stepped(found, "inspect", 1))  # past its group: the next one
    assert moved[0][2] == ["browser"] and moved[1][2] == ["inspect", "piano"]
    assert tb.stepped(found, "run", 1) == found  # the last one on its side stays
    assert names(tb.removed(found, "piano"))[1][2] == []
    assert tb.unused(found)[:2] == ["visuals", "keyboard"]


def test_groups_move_rename_and_go():
    found = [Group("a", LEFT, ["browser"]), Group("b", LEFT, ["piano"]), Group("c", RIGHT, ["run"])]
    assert [g.name for g in tb.group_moved(found, 1, -1)] == ["b", "a", "c"]
    over = tb.group_moved(found, 1, 1)  # past the last on the left: the right side, first
    assert [(g.name, g.side) for g in over] == [("a", LEFT), ("b", RIGHT), ("c", RIGHT)]
    back = tb.group_moved(found, 2, -1)
    assert [(g.name, g.side) for g in back] == [("a", LEFT), ("b", LEFT), ("c", LEFT)]
    put = tb.group_put(found, 2, 0, LEFT)
    assert [(g.name, g.side) for g in put] == [("c", LEFT), ("a", LEFT), ("b", LEFT)]
    added = tb.new_group(found, 0)
    assert [(g.name, g.side) for g in added][1] == ("group 1", LEFT)
    assert tb.renamed(found, 0, "  look  at ")[0].name == "look at"
    assert tb.renamed(found, 0, " ")[0].name == "a"
    assert [g.name for g in tb.group_removed(found, 1)] == ["a", "c"]
