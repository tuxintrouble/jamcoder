"""What the toolbar can show and how it is arranged (no Tk).

Every button runs a menu entry of the app (app_commands) and has an icon
(toolbar_icons). The buttons stand in groups of one's own: a name, a side
(left after the tab list, right before panic) and the buttons in their
order. Groups and buttons are moved by dragging or by the right-click menu;
the arrangement is in the settings as a list of groups."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

LEFT = "left"
RIGHT = "right"
SIDES = (LEFT, RIGHT)


@dataclass(frozen=True)
class Item:
    key: str  # in the settings
    label: str  # the menu entry it runs
    icon: str  # toolbar_icons.ICONS
    tip: str  # its name in the right-click menu


ITEMS = (
    Item("browser", "Browser", "browser", "browser"),
    Item("inspect", "Inspect pattern", "inspect", "inspect pattern"),
    Item("visuals", "Visuals on / off", "visuals", "visuals on / off"),
    Item("keyboard", "Keyboard", "keyboard", "keyboard"),
    Item("piano", "Piano roll", "piano", "piano roll"),
    Item("beat", "Beat editor", "beat", "beat editor"),
    Item("sample", "Sample editor", "sample", "sample editor"),
    Item("looper", "Looper", "looper", "looper"),
    Item("recording", "Recording", "recording", "recording"),
    Item("metronome", "Metronome on / off", "metronome", "metronome on / off"),
    Item("mixer", "Mixer", "mixer", "mixer"),
    Item("player", "Player", "player", "player view"),
    Item("controls", "Controls", "controls", "controls"),
    Item("launcher", "Launcher", "launcher", "launcher"),
    Item("sequence", "Sequence", "sequence", "sequence"),
    Item("sounds", "Try synths…", "sounds", "try synths on the line"),
    Item("fifths", "Circle of fifths", "fifths", "circle of fifths"),
    Item("console", "Console", "console", "console"),
    Item("projection", "Projection", "projection", "projection"),
    Item("commands", "Commands…", "commands", "commands"),
    Item("settings", "Settings…", "settings", "settings"),
    Item("run", "Run block", "run", "run block"),
    Item("bar", "Run block at next bar", "bar", "run block at next bar"),
    Item("cue", "Run block into cue", "cue", "pre-listen: run block into cue"),
    Item("stop_cue", "Stop cued players", "stop_cue", "stop cued players"),
    Item("start_stop", "Stop / start player", "start_stop", "stop / start player"),
    Item("mute", "Mute player", "mute", "mute player"),
    Item("solo", "Solo player", "solo", "solo player"),
    Item("stop", "Stop all", "stop", "stop all"),
    Item("replay", "Restart last players", "replay", "start again what played"),
)
BY_KEY = {item.key: item for item in ITEMS}


@dataclass
class Group:
    name: str
    side: str = LEFT
    items: list[str] = field(default_factory=list)

    def stored(self) -> dict:
        return {"name": self.name, "side": self.side, "items": list(self.items)}


DEFAULTS = (  # from finding a sound to stopping it, left to right
    Group("find", LEFT, ["browser", "sounds", "inspect", "visuals"]),
    Group("edit", LEFT, ["piano", "beat", "sample", "fifths"]),
    Group("play", LEFT, ["keyboard", "looper", "recording", "metronome"]),
    Group("views", LEFT, ["mixer", "player", "controls", "launcher", "sequence"]),
    Group("run", RIGHT, ["run", "bar", "cue"]),
    Group("player", RIGHT, ["mute", "solo"]),
    Group("stop", RIGHT, ["stop", "replay"]),
)


def defaults() -> list[Group]:
    return [Group(g.name, g.side, list(g.items)) for g in DEFAULTS]


def groups(stored) -> list[Group]:
    """The groups from the settings: unknown buttons and repeats left out,
    the defaults when nothing (or nothing readable) is stored."""
    if not isinstance(stored, list):
        return defaults()
    out, seen = [], set()
    for entry in stored:
        if not isinstance(entry, dict):
            continue
        side = entry.get("side") if entry.get("side") in SIDES else LEFT
        items = []
        for key in entry.get("items") or ():
            if isinstance(key, str) and key in BY_KEY and key not in seen:
                seen.add(key)
                items.append(key)
        out.append(Group(str(entry.get("name") or "group"), side, items))
    return out


def stored(found: list[Group]) -> list[dict]:
    return [g.stored() for g in found]


def where(found: list[Group], key: str) -> tuple[int, int] | None:
    """(group, place) of a button that shows, else None."""
    for g, group in enumerate(found):
        if key in group.items:
            return g, group.items.index(key)
    return None


def unused(found: list[Group]) -> list[str]:
    return [item.key for item in ITEMS if where(found, item.key) is None]


def put(found: list[Group], key: str, group: int, place: int | None = None) -> list[Group]:
    """`key` into group `group` at `place` (None: at its end), from where it was."""
    out = [Group(g.name, g.side, list(g.items)) for g in found]
    if not 0 <= group < len(out):
        return out
    was = where(out, key)
    if was is not None:
        g, i = was
        out[g].items.pop(i)
        if g == group and place is not None and i < place:
            place -= 1
    items = out[group].items
    items.insert(len(items) if place is None else max(0, min(place, len(items))), key)
    return out


def removed(found: list[Group], key: str) -> list[Group]:
    return [Group(g.name, g.side, [k for k in g.items if k != key]) for g in found]


def stepped(found: list[Group], key: str, step: int) -> list[Group]:
    """A button a place left (-1) or right (1); past the end of its group
    into the neighbour group on the same side."""
    was = where(found, key)
    if was is None:
        return found
    g, i = was
    if 0 <= i + step < len(found[g].items):
        return put(found, key, g, i + step + (1 if step > 0 else 0))
    side = found[g].side
    others = [n for n, group in enumerate(found) if group.side == side]
    at = others.index(g) + step
    if not 0 <= at < len(others):
        return found
    target = others[at]
    return put(found, key, target, None if step < 0 else 0)


def group_moved(found: list[Group], group: int, step: int) -> list[Group]:
    """A group a place left or right among those of its side; past the last
    on the left it goes to the right side, and back."""
    out = [Group(g.name, g.side, list(g.items)) for g in found]
    side = out[group].side
    same = [n for n, g in enumerate(out) if g.side == side]
    at = same.index(group) + step
    if 0 <= at < len(same):
        other = same[at]
        out[group], out[other] = out[other], out[group]
    elif side == LEFT and step > 0:  # the first group of the right side
        moved = out.pop(group)
        moved.side = RIGHT
        rights = [n for n, g in enumerate(out) if g.side == RIGHT]
        out.insert(rights[0] if rights else len(out), moved)
    elif side == RIGHT and step < 0:
        moved = out.pop(group)
        moved.side = LEFT
        lefts = [n for n, g in enumerate(out) if g.side == LEFT]
        out.insert(lefts[-1] + 1 if lefts else 0, moved)
    return out


def group_put(found: list[Group], group: int, before: int | None, side: str) -> list[Group]:
    """Group `group` before group `before` (None: last of `side`), on `side`."""
    out = [Group(g.name, g.side, list(g.items)) for g in found]
    moving = out[group]
    target = out[before] if before is not None and 0 <= before < len(out) else None
    if target is moving:
        return out
    out.remove(moving)
    moving.side = side
    if target is not None:
        out.insert(out.index(target), moving)
    else:
        out.append(moving)
    return out


def new_group(found: list[Group], after: int | None, side: str = LEFT) -> list[Group]:
    """An empty group with a free name, after group `after` (None: at the end)."""
    out = [Group(g.name, g.side, list(g.items)) for g in found]
    names = {g.name for g in out}
    n = 1
    while f"group {n}" in names:
        n += 1
    group = Group(f"group {n}", out[after].side if after is not None else side)
    out.insert(len(out) if after is None else after + 1, group)
    return out


def renamed(found: list[Group], group: int, name: str) -> list[Group]:
    out = [Group(g.name, g.side, list(g.items)) for g in found]
    name = re.sub(r"\s+", " ", name).strip()
    if name and 0 <= group < len(out):
        out[group].name = name
    return out


def group_removed(found: list[Group], group: int) -> list[Group]:
    """The group goes; its buttons go back to the list to add from."""
    return [Group(g.name, g.side, list(g.items)) for n, g in enumerate(found) if n != group]
