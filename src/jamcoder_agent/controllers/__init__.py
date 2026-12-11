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
}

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


def plug_tick(names: list[str] | None = None) -> None:
    """Hot-plug for the keyboard, called every few seconds by the agent. A
    LivePlay that runs follows its device out and in. Without one, a keyboard
    named in the IDE's settings gets its LivePlay (with `pluck`) the moment it
    is plugged in. The controller looks for its port by itself."""
    keyboard = active_keyboard()
    if keyboard is None and not keyboard_port:
        return  # nothing to wait for: the ports are not even listed
    names = midi_ports() if names is None else names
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


def show(controller: Any) -> None:
    """The controller the IDE's panel shows: the one created last."""
    global _shown
    _shown = controller


def shown() -> Any:
    """The controller created last (a nanoKONTROL2 or any other), or None."""
    if _shown is not None:
        return _shown
    return active()


def Controller(*args: Any, **kwargs: Any) -> Any:  # noqa: N802 - a class to live code
    """Any MIDI controller (see midi_controller.py). Loads mido only when used."""
    module = importlib.import_module(ALIASES["midi_controller"])
    return module.MidiController(*args, **kwargs)


def hosted_default() -> bool:
    return hosted
