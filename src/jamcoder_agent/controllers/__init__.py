"""Controllers that live in the Renardo process (their values are TimeVars).

`nanokontrol2` and `live_play` are imported only when live code asks for them,
because they need `mido`. Sets keep their old line
`from nanokontrol2 import NanoKontrol2`: an import alias maps that name to the
module in this package; `from live_play import LivePlay` works the same way.
"""

from __future__ import annotations

import importlib
import importlib.abc
import importlib.util
import re
import sys
from typing import Any

ALIASES = {
    "nanokontrol2": __name__ + ".nanokontrol2",
    "live_play": __name__ + ".live_play",
    "midi_controller": __name__ + ".midi_controller",
    "apc_mini": __name__ + ".apc_mini",
    "launchpad_mini": __name__ + ".launchpad_mini",
    "launchpad": __name__ + ".launchpad",
    "launch_grid": __name__ + ".launch_grid",
}

_namer: Any = None


def set_namer(namer: Any) -> None:
    """The agent's way to find a name in the live code's namespace (for a
    Group, which does not know its own)."""
    global _namer
    _namer = namer


def name_of(thing: Any) -> str:
    """The name a player or group bound to a strip goes by in the code:
    `d1`, `drums`; "" for nothing. Never triggers Renardo's attribute magic."""
    if thing is None:
        return ""
    d = getattr(thing, "__dict__", {})
    if "players" not in d and (d.get("id") or d.get("name")):
        return str(d.get("id") or d.get("name"))
    try:
        return str(_namer(thing) or "") if _namer is not None else ""
    except Exception:
        return ""


def members(thing: Any) -> list:
    """A group's players; a player alone."""
    d = getattr(thing, "__dict__", {})
    return list(d["players"]) if isinstance(d.get("players"), list) else [thing]


hosted = False
"""True once the IDE agent runs: the IDE mirrors the controller in its own
panel, so the module's Tk window stays closed unless asked for."""


port = ""
"""Part of the name of the MIDI port the IDE's settings ask for; "" = the
controller's own default. A `port_name` given in live code is stronger."""


def set_port(name: str) -> None:
    """A controller that is running notices within two seconds and reconnects."""
    global port
    port = str(name or "").strip()


def preferred_port() -> str:
    return port


def port_key(name: str) -> str:
    """A port's name without what changes from one start to the next: ALSA
    ends it with its client and port numbers ("nanoKONTROL2 MIDI 1 28:0"),
    and those depend on the order the devices were plugged in."""
    return re.sub(r"\s+\d+:\d+$", "", str(name)).strip().lower()


def find_port(names: list[str], wanted: str) -> str | None:
    """The input `wanted` means: part of a name is enough. A name stored with
    its numbers still finds its device after they have changed."""
    low = str(wanted or "").strip().lower()
    if not low:
        return None
    for name in names:
        if low in name.lower():
            return name
    key = port_key(low)
    for name in names:
        if key and key in port_key(name):
            return name
    return None


keyboard_port = ""
"""The same for the keyboard that LivePlay listens to; "" = a Keystation, or
the first input that is no controller."""


def set_keyboard_port(name: str) -> None:
    """A LivePlay that is running connects to the new port at once."""
    global keyboard_port
    keyboard_port = str(name or "").strip()
    keyboard = active_keyboard()
    if keyboard is not None and keyboard.wanted_port is None:
        keyboard.connect()


midi_roles: dict[str, str] = {}
"""{port key: role} from the IDE's settings (roles.py): the devices JamCoder
starts by itself when they are plugged in."""


def set_roles(new: dict[str, str]) -> None:
    """The IDE's settings changed: devices whose role went close (if
    JamCoder started them), the keyboard follows its port."""
    global midi_roles
    from . import roles

    old, midi_roles = midi_roles, roles.clean(new)
    roles.apply(midi_roles, old)
    keys = [k for k, role in midi_roles.items() if role == roles.KEYBOARD]
    if keys and keys[0] != keyboard_port:
        set_keyboard_port(keys[0])
    elif not keys and any(role == roles.KEYBOARD for role in old.values()):
        set_keyboard_port("")


def mixes(role: str) -> bool:
    """A device of this kind mixes, unless the IDE's settings say "no mixer"."""
    from . import roles

    return roles.mixes(role, midi_roles)


def plug_tick(names: list[str] | None = None) -> None:
    """Hot-plug, called every few seconds by the agent. A LivePlay that runs
    follows its device out and in. Without one, a keyboard named in the IDE's
    settings gets its LivePlay (with `pluck`) the moment it is plugged in;
    the other devices with a role there are started once (roles.py)."""
    keyboard = active_keyboard()
    if keyboard is None and not keyboard_port and not midi_roles:
        return  # nothing to wait for: the ports are not even listed
    names = midi_ports() if names is None else names
    if midi_roles:
        from . import roles

        roles.start(midi_roles, names)
    if keyboard is not None:
        keyboard.replug(names)
    elif find_port(names, keyboard_port) is not None:
        importlib.import_module(ALIASES["live_play"]).LivePlay("pluck")


def midi_ports() -> list[str]:
    """Names of the MIDI inputs, or [] without mido. Opens nothing."""
    try:
        import mido

        return [str(name) for name in mido.get_input_names()]
    except ImportError:
        return []
    except Exception as exc:
        print(f"[ide-agent] MIDI ports not listed: {exc!r}", flush=True)
        return []


class _AliasFinder(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """Resolves an old top-level module name to the module in this package."""

    def find_spec(self, fullname, path=None, target=None):
        if fullname in ALIASES:
            return importlib.util.spec_from_loader(fullname, self)
        return None

    def create_module(self, spec):
        return importlib.import_module(ALIASES[spec.name])

    def exec_module(self, module):
        pass  # already executed under its real name


def install_aliases() -> None:
    """Make the aliases win over copies elsewhere on sys.path (idempotent)."""
    if not any(isinstance(finder, _AliasFinder) for finder in sys.meta_path):
        sys.meta_path.insert(0, _AliasFinder())


def active() -> Any:
    """The controller live code created last, or None. Never imports anything."""
    module = sys.modules.get(ALIASES["nanokontrol2"])
    return getattr(getattr(module, "NanoKontrol2", None), "_active", None)


_record_hook: Any = None


def set_record_hook(hook: Any) -> None:
    """The IDE agent's way to start or stop a keyboard recording (the take goes
    to the IDE, which pastes it as code)."""
    global _record_hook
    _record_hook = hook


def toggle_recording() -> bool:
    """For a controller's REC button; False without the IDE."""
    if _record_hook is None:
        return False
    _record_hook()
    return True


def recording() -> bool:
    """Is a keyboard recording armed or running (for a REC LED)?"""
    keyboard = active_keyboard()
    return keyboard is not None and getattr(keyboard, "_rec", None) is not None


def active_keyboard() -> Any:
    """The LivePlay live code created last, or None. Never imports anything."""
    module = sys.modules.get(ALIASES["live_play"])
    return getattr(getattr(module, "LivePlay", None), "_active", None)


_shown: Any = None
_devices: list = []  # the controllers live code made and did not close, oldest first


def show(controller: Any) -> None:
    """A controller live code made: one of the devices, and the one shown
    when a request names none. `show(None)` forgets them all (tests)."""
    global _shown
    if controller is None:
        _devices.clear()
        _shown = None
        return
    if not any(d is controller for d in _devices):
        _devices.append(controller)
    _shown = controller


def hide(controller: Any) -> None:
    """A controller closed (or replaced by running its line again)."""
    global _shown
    _devices[:] = [d for d in _devices if d is not controller]
    if _shown is controller:
        _shown = _devices[-1] if _devices else None


def shown() -> Any:
    """The controller created last (a nanoKONTROL2 or any other), or None."""
    if _shown is not None:
        return _shown
    return active()


def devices() -> dict[str, Any]:
    """{name: controller} of every controller there is, oldest first. The
    name is the device's ("APC mini mk2", "nanoKONTROL2"), with " 2" … for
    a second one of the same kind."""
    found = list(_devices)
    nano = active()
    if nano is not None and not any(d is nano for d in found):
        found.insert(0, nano)
    named: dict[str, Any] = {}
    for device in found:
        base = str(getattr(device, "device", "") or "nanoKONTROL2")
        name, n = base, 1
        while name in named:
            n += 1
            name = f"{base} {n}"
        named[name] = device
    return named


def named(name: str | None) -> Any:
    """The controller called `name`; without a name the one shown."""
    if not name:
        return shown()
    return devices().get(str(name))


def Controller(*args: Any, **kwargs: Any) -> Any:  # noqa: N802 - a class to live code
    """Any MIDI controller (see midi_controller.py). Loads mido only when used."""
    module = importlib.import_module(ALIASES["midi_controller"])
    return module.MidiController(*args, **kwargs)


def hosted_default() -> bool:
    return hosted
