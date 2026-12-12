"""Any MIDI controller: knobs, faders and buttons, described in live code or
in a profile, mapped like the nanoKONTROL2's controls.

    mc = Controller("MiniLab")                  # part of the port's name
    knobs = mc.knobs([74, 71, 76, 77])          # CC numbers, in the order of the device
    hits = mc.pads(range(36, 44))               # note numbers
    l1 >> saw([0, 2, 4], lpf=knobs[1].hz(200, 8000), room=knobs[2].f())
    hits[1].press(lambda: d1.stop())
    hits[2].mute(d2)

    mc.learn()                                  # the log names what you move
    mc.learn("knobs", 8)                        # move 8 knobs in order: defines them
    mc.save("my minilab")                       # a profile: Controller(profile="my minilab")
    Controller()                                # the first device that has a profile

Profiles are JSON files: those that come with JamCoder (the `profiles` folder
here) and your own in JamCoder/controllers in your music folder. Inside the
IDE the controller panel shows the controller created last; its controls work
there with the mouse, too.
"""

from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

import mido

from .. import userdirs
from . import find_port, hide, show
from .nanokontrol2 import Clock, Control, _Bank, _contains, _log, _player_name, _short

KINDS = ("knob", "fader", "button")
BUILT_IN = Path(__file__).resolve().parent / "profiles"
TEXT_INTERVAL = 0.4  # seconds between label refreshes (finding targets costs)
LEARN_SECONDS = 30


def user_profiles() -> Path:
    return userdirs.jamcoder_folder() / "controllers"


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_") or "controller"


def profile_files(folders: list[Path] | None = None) -> list[Path]:
    """Your own first, so one of the same name wins over ours."""
    folders = [user_profiles(), BUILT_IN] if folders is None else folders
    found = []
    for folder in folders:
        try:
            found += sorted(folder.glob("*.json"))
        except OSError:
            continue
    return found


def read_profile(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        _log(0, f"[controller] profile {path.name} not read: {exc}")
        return None
    return data if isinstance(data, dict) and isinstance(data.get("groups"), list) else None


def find_profile(name: str, folders: list[Path] | None = None) -> dict | None:
    """By file name or by the name inside, case and spaces ignored."""
    wanted = _slug(name)
    for path in profile_files(folders):
        if path.stem.lower() == wanted:
            return read_profile(path)
    for path in profile_files(folders):
        data = read_profile(path)
        if data and _slug(data.get("name", "")) == wanted:
            return data
    return None


def profile_for_ports(names: list[str], folders: list[Path] | None = None) -> dict | None:
    """The profile of the first connected device that has one."""
    for path in profile_files(folders):
        data = read_profile(path)
        if data and data.get("port") and find_port(names, data["port"]):
            return data
    return None


class Button(Control):
    """A button or pad. `raw` is 1 while held, 0 when let go; with
    `toggle` every press switches it. Mapped like a knob (`.on()`, `.f()`, …)
    or given something to do: `.press(func)`, `.release(func)`, `.mute(player)`."""

    def __init__(self, prefix: str, number: int, toggle: bool = False):
        super().__init__(prefix, number)
        self.toggle = toggle
        self.held = False
        self._on_press = None
        self._on_release = None
        self.help = ""

    @property
    def lit(self) -> bool:
        return bool(self.raw) if self.toggle else self.held

    def press(self, func, label: str | None = None):
        """`func()` on every press; None takes it away. Running the line
        again replaces it."""
        self._on_press = func
        self.help = label if label is not None else getattr(func, "__name__", "") or ""
        return self

    def release(self, func):
        """`func()` when the button is let go."""
        self._on_release = func
        return self

    def mute(self, player):
        """Mutes the player and lets it sound again, press by press."""
        state = {"before": None}

        def switch():
            attrs = player.__dict__.get("attr", {})
            if state["before"] is None:
                state["before"] = attrs.get("amplify", 1)
                player.amplify = 0
            else:
                player.amplify, state["before"] = state["before"], None

        return self.press(switch, f"mute {_player_name(player)}")

    def _push(self, pressed: bool) -> None:
        if pressed == self.held:
            return
        self.held = pressed
        if self.toggle:
            if pressed:
                self._set(0.0 if self.raw else 1.0)
        else:
            self._set(1.0 if pressed else 0.0)
        func = self._on_press if pressed else self._on_release
        if func is not None:
            try:
                func()
            except Exception as exc:
                _log(0, f"[controller] {self.prefix}[{self.number}]: {exc!r}")


class Group(_Bank):
    """Controls of one kind, 1-based: group[1] .. group[len(group)]."""

    def __init__(self, name, kind, source, numbers, channel, toggle=False):
        self.name, self.kind, self.source = name, kind, source
        self.numbers, self.channel, self.toggle = list(numbers), channel, toggle
        if kind == "button":
            items = [Button(name, i + 1, toggle) for i in range(len(self.numbers))]
        else:
            items = [Control(name, i + 1) for i in range(len(self.numbers))]
        super().__init__(items, name)

    def layout(self) -> tuple:
        return (self.kind, self.source, tuple(self.numbers), self.channel, self.toggle)

    def describe(self) -> dict:
        out = {"name": self.name, "type": self.kind, self.source: self.numbers}
        if self.channel is not None:
            out["channel"] = self.channel
        if self.toggle:
            out["toggle"] = True
        return out


class MidiController:
    _instances: dict[str, MidiController] = {}

    def __init__(self, port: str = "", profile=None, log=None, auto_start: bool = True, dock=None):
        """`port`: part of the MIDI input's name. `profile`: a profile's name
        (or a dict like one); without both, the first device with a profile.
        `dock`: the IDE shows it docked (True) or in a window (False); None
        leaves it to the IDE."""
        self.dock = dock
        if log is not None:
            from .nanokontrol2 import _level_value, _log_state

            _log_state["level"] = _level_value(log)
        self.groups: dict[str, Group] = {}
        self._index: dict[tuple, tuple[Group, int]] = {}
        self._lock = threading.RLock()
        self.connected = False
        self.port = ""
        self.device = ""
        self._wanted = str(port or "")
        data = profile if isinstance(profile, dict) else None
        if isinstance(profile, str):
            data = find_profile(profile)
            if data is None:
                _log(0, f"[controller] no profile {profile!r}: {', '.join(self.profiles())}")
        if data is None and not port and profile is None:
            data = profile_for_ports(_input_names())
            if data is None:
                _log(0, "[controller] no device with a profile: Controller('part of its name')")
        if data is not None:
            self.load(data)
        self.device = self.device or self._wanted or "MIDI controller"
        self._learning = None
        self._texts: dict = {}
        self._texts_at = 0.0
        self._stop = threading.Event()
        self._thread = None
        key = _slug(self._wanted or self.device)
        previous = MidiController._instances.get(key)
        if previous is not None and previous is not self:
            previous.close()  # the line ran again: one reader per device
        MidiController._instances[key] = self
        show(self)
        if auto_start:
            self.start()

    def __repr__(self):
        state = f"connected: {self.port}" if self.connected else "not connected"
        groups = ", ".join(f"{g.name} ({len(g)})" for g in self.groups.values())
        return f"<Controller {self.device}, {state}; {groups or 'nothing defined'}>"

    @staticmethod
    def profiles() -> list[str]:
        """The names of the profiles there are."""
        names = []
        for path in profile_files():
            data = read_profile(path)
            if data and data.get("name") not in names:
                names.append(str(data.get("name") or path.stem))
        return names

    # --- defining ---------------------------------------------------------------

    def knobs(self, cc=None, channel=None, name="knobs") -> Group:
        """Knobs by their CC numbers, in order; without numbers the knobs
        defined before (by a profile, say)."""
        return self._group(name, "knob", "cc", cc, channel)

    def faders(self, cc=None, channel=None, name="faders") -> Group:
        return self._group(name, "fader", "cc", cc, channel)

    def buttons(self, cc=None, channel=None, name="buttons", toggle=False) -> Group:
        """Buttons that send CC (127 pressed, 0 let go)."""
        return self._group(name, "button", "cc", cc, channel, toggle)

    def pads(self, note=None, channel=None, name="pads", toggle=False) -> Group:
        """Pads or keys that send notes."""
        return self._group(name, "button", "note", note, channel, toggle)

    def __getitem__(self, name: str) -> Group:
        try:
            return self.groups[name]
        except KeyError:
            known = ", ".join(self.groups) or "none yet"
            raise KeyError(f"no group {name!r} – there are: {known}") from None

    def _group(self, name, kind, source, numbers, channel, toggle=False) -> Group:
        if numbers is None:
            return self[name]
        numbers = [int(n) for n in numbers]
        channel = None if channel is None else int(channel)
        with self._lock:
            old = self.groups.get(name)
            if old is not None and old.layout() == (kind, source, tuple(numbers), channel, toggle):
                return old  # the line ran again: keep values and mappings
            group = Group(name, kind, source, numbers, channel, toggle)
            self.groups[name] = group
            self._reindex()
            return group

    def _reindex(self) -> None:
        self._index = {}
        for group in self.groups.values():
            for i, number in enumerate(group.numbers):
                self._index[(group.source, number, group.channel)] = (group, i)

    def load(self, data: dict) -> None:
        """The groups of a profile (see save())."""
        self.device = str(data.get("name") or self.device)
        if not self._wanted:
            self._wanted = str(data.get("port") or "")
        for item in data.get("groups") or []:
            try:
                kind = item.get("type", "knob")
                source = "note" if "note" in item else "cc"
                numbers = item[source]
                if kind not in KINDS:
                    raise ValueError(f"type {kind!r}")
                self._group(item["name"], kind, source, numbers, item.get("channel"),
                            bool(item.get("toggle")))  # fmt: skip
            except (KeyError, TypeError, ValueError) as exc:
                _log(0, f"[controller] profile {self.device}: group not read ({exc})")

    def profile(self) -> dict:
        return {
            "name": self.device,
            "port": self._wanted or self.port,
            "groups": [group.describe() for group in self.groups.values()],
        }

    def save(self, name: str | None = None) -> str:
        """Writes the groups as a profile among your own; returns its path."""
        name = name or self.device
        folder = user_profiles()
        folder.mkdir(parents=True, exist_ok=True)
        data = self.profile() | {"name": name}
        path = folder / f"{_slug(name)}.json"
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        _log(1, f"[controller] saved: {path} – Controller(profile={name!r})")
        return str(path)

    # --- learning ---------------------------------------------------------------

    def learn(self, name: str | None = None, count: int = 0, seconds: float = LEARN_SECONDS):
        """Without a name: for `seconds`, the log names each control you move
        (its CC or note and channel). With a name and a count: move that many
        controls in order; they become a group (knobs, or pads for notes),
        and the log shows the line that defines them."""
        with self._lock:
            self._learning = {
                "name": name,
                "count": int(count),
                "until": time.monotonic() + seconds,
                "seen": [],
            }
        what = f"move {count} controls for {name!r}" if name else "move what you want to know"
        _log(1, f"[controller] learning: {what} ({seconds:g} s)")

    def _learn(self, source: str, number: int, channel: int, value: int) -> bool:
        """True while learning swallows the message."""
        state = self._learning
        if state is None:
            return False
        if time.monotonic() > state["until"]:
            self._learning = None
            if state["name"]:
                _log(1, f"[controller] learning {state['name']!r}: time is up")
            return False
        key = (source, number)
        if key in [(s, n) for s, n, _ in state["seen"]]:
            return True
        state["seen"].append((source, number, channel))
        if not state["name"]:
            _log(1, f"[controller] {source} {number} (channel {channel})")
            return True
        if len(state["seen"]) < state["count"]:
            _log(1, f"[controller] {len(state['seen'])}: {source} {number}")
            return True
        self._learning = None
        self._learned(state["name"], state["seen"])
        return True

    def _learned(self, name: str, seen: list) -> None:
        sources = {s for s, _, _ in seen}
        channels = {c for _, _, c in seen}
        if len(sources) > 1:
            _log(0, f"[controller] {name!r}: mixed CCs and notes, nothing defined")
            return
        source = sources.pop()
        numbers = [n for _, n, _ in seen]
        channel = channels.pop() if len(channels) == 1 else None
        if source == "note":
            self.pads(numbers, None, name)
            line = f"{name} = mc.pads({numbers}, name={name!r})"
        else:
            self.knobs(numbers, None, name)
            line = f"{name} = mc.knobs({numbers}, name={name!r})"
        on = f" (all on channel {channel})" if channel is not None else ""
        _log(1, f"[controller] learnt{on}: {line}")

    # --- input --------------------------------------------------------------------

    def message(self, msg) -> None:
        """A mido message, from the device."""
        kind = getattr(msg, "type", "")
        if kind == "control_change":
            source, number, value = "cc", msg.control, msg.value
        elif kind in ("note_on", "note_off"):
            source, number = "note", msg.note
            value = msg.velocity if kind == "note_on" else 0
        else:
            return
        channel = int(getattr(msg, "channel", 0)) + 1
        with self._lock:
            if self._learn(source, number, channel, value):
                return
            found = self._index.get((source, number, channel)) or self._index.get(
                (source, number, None)
            )
            if found is None:
                return
            group, i = found
            control = group[i + 1]
            if group.kind == "button":
                control._push(value > 0)
            else:
                control._set(max(0.0, min(1.0, value / 127.0)))

    def set_control(self, kind: str, strip: int, norm: float) -> None:
        """From the panel: control `strip` (1-based) of group `kind`."""
        with self._lock:
            group = self[kind]
            control = group[int(strip)]
            if group.kind == "button":
                control._push(float(norm) > 0)
            else:
                control._set(max(0.0, min(1.0, float(norm))))

    def press(self, name: str, pressed: bool = True) -> None:
        """From the panel: "pads:3"."""
        group, _, number = str(name).rpartition(":")
        with self._lock:
            control = self[group][int(number)]
            if not isinstance(control, Button):
                raise KeyError(f"{name!r} is no button")
            control._push(bool(pressed))

    # --- the panel ------------------------------------------------------------------

    def _target_index(self) -> dict[int, list[str]]:
        index: dict[int, list[str]] = {}
        for player in list(getattr(Clock, "playing", [])):
            for attr, value in list((player.__dict__.get("attr") or {}).items()):
                for group in self.groups.values():
                    for control in group:
                        for mapping in control.live_mappings():
                            if _contains(value, mapping):
                                target = f"{_player_name(player)}.{attr}"
                                index.setdefault(id(mapping), []).append(target)
        return index

    def _text(self, control, index) -> tuple[str, bool]:
        if isinstance(control, Button) and control.help:
            return control.help, True
        for mapping in reversed(control.live_mappings()):
            targets = index.get(id(mapping), [])
            if targets or mapping._callbacks:
                where = (
                    _short(targets, 2)
                    if targets
                    else "→ "
                    + ", ".join(getattr(f, "__name__", "function") for f in mapping._callbacks)
                )
                return f"{where}\n= {mapping.value_text()}", True
        return f"{control.prefix}[{control.number}]", False

    def snapshot(self) -> dict:
        with self._lock:
            now = time.monotonic()
            if now - self._texts_at >= TEXT_INTERVAL:
                index = self._target_index()
                self._texts = {id(c): self._text(c, index) for g in self.groups.values() for c in g}
                self._texts_at = now
            groups = []
            for group in self.groups.values():
                controls = []
                for control in group:
                    text, linked = self._texts.get(id(control), ("", False))
                    value, untouched = control.raw, False
                    if value is None:
                        untouched = True
                        value = next(
                            (n for m in reversed(control.live_mappings())
                             if (n := m.default_norm()) is not None),
                            None,
                        )  # fmt: skip
                    controls.append(
                        {
                            "label": f"{group.name[:1].upper()}{control.number}",
                            "value": None if value is None else round(float(value), 3),
                            "untouched": untouched,
                            "text": text,
                            "linked": linked,
                            "lit": bool(getattr(control, "lit", False)),
                        }
                    )
                groups.append({"name": group.name, "type": group.kind, "controls": controls})
            return {
                "dock": self.dock,
                "device": self.device,
                "connected": bool(self.connected),
                "port": self.port,
                "mode": "custom",
                "page": 1,
                "bank": 1,
                "pages": 1,
                "strips": [],
                "buttons": {},
                "recording": False,
                "bindings": {},
                "groups": groups,
            }

    # --- the device -----------------------------------------------------------------

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop = stop = threading.Event()
        self._thread = threading.Thread(
            target=self._run, args=(stop,), daemon=True, name="midi-controller"
        )
        self._thread.start()

    def _run(self, stop: threading.Event) -> None:
        """Find the port, read it until it is gone, repeat. Never ends on an error."""
        reported = False
        while not stop.is_set():
            names = _input_names()
            port = find_port(names, self._wanted) if self._wanted else None
            if not port:
                if not reported:
                    ports = ", ".join(names) or "none"
                    _log(1, f"[controller] {self.device} not connected (MIDI inputs: {ports})")
                    reported = True
                stop.wait(2.0)
                continue
            reported = False
            try:
                with mido.open_input(port, callback=self._callback):
                    self.connected, self.port = True, port
                    _log(1, f"[controller] connected: {port}")
                    while not stop.wait(2.0):
                        if port not in _input_names():
                            _log(1, f"[controller] {self.device} disconnected")
                            break
            except Exception as exc:
                _log(0, f"[controller] MIDI port error: {exc}")
                stop.wait(2.0)
            finally:
                self.connected, self.port = False, ""

    def _callback(self, msg) -> None:
        try:  # an error in one message must not end the input
            self.message(msg)
        except Exception as exc:
            _log(0, f"[controller] {msg}: {exc!r}")

    def close(self) -> None:
        hide(self)
        for key, device in list(MidiController._instances.items()):
            if device is self:
                del MidiController._instances[key]
        self._stop.set()

    stop = close


def _input_names() -> list[str]:
    try:
        return [str(name) for name in mido.get_input_names()]
    except Exception as exc:
        _log(2, f"[controller] MIDI ports not listed: {exc!r}")
        return []
