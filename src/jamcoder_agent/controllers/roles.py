"""What each MIDI input is for, as the IDE's settings say (page *devices*).

Standard library only: the IDE uses `ROLES` and `suggest` for its settings
page, the agent `start` for the devices JamCoder starts itself. A port is
stored by `port_key` (its name without ALSA's changing numbers).
"""

from __future__ import annotations

import importlib
from typing import Any

from . import ALIASES, _devices, find_port, port_key

KEYBOARD = "keyboard"
CONTROLLER = "controller"  # any device with a profile (midi_controller.py)
NO_MIXER = " (no mixer)"  # after a role: its faders mix nothing, they are free

# role -> (module alias, class, how it is made): the devices JamCoder can
# start by itself; they map the players of the text by themselves (auto)
DEVICES = {
    "nanoKONTROL2": ("nanokontrol2", "NanoKontrol2", {"auto": True}),
    "APC mini": ("apc_mini", "ApcMini", {"auto": True}),
    "Launchpad X": ("launchpad", "LaunchpadX", {"auto": True}),
    "Launchpad Mini": ("launchpad", "LaunchpadMini", {"auto": True}),
}

ROLES = ("", KEYBOARD, *DEVICES, CONTROLLER)  # "" = not used
MIXERS = ("nanoKONTROL2", "APC mini")  # roles whose faders can mix (or not)


def split(role: str) -> tuple[str, bool]:
    """("APC mini", False) for "APC mini (no mixer)": the role and its mixer."""
    role = str(role or "")
    if role.endswith(NO_MIXER) and role[: -len(NO_MIXER)] in MIXERS:
        return role[: -len(NO_MIXER)], False
    return role, True


def join(role: str, mixer: bool = True) -> str:
    return role + NO_MIXER if role in MIXERS and not mixer else role


# the settings' choices: each mixing device also without its mixer
CHOICES = tuple(
    c for role in ROLES for c in ((role, join(role, False)) if role in MIXERS else (role,))
)


def mixes(role: str, roles: dict[str, str]) -> bool:
    """A device of this kind mixes, unless the settings give it no mixer."""
    return join(role, False) not in roles.values()


NOT_USED = "not used"

# part of a port's name (lower case) -> the role it suggests; first match wins
HINTS = (
    ("through", ""),
    ("nanokontrol", "nanoKONTROL2"),
    ("apc mini", "APC mini"),
    ("lpx", "Launchpad X"),
    ("launchpad x", "Launchpad X"),
    ("lpminimk3", "Launchpad Mini"),
    ("launchpad mini", "Launchpad Mini"),
    ("keystation", KEYBOARD),
    ("keyboard", KEYBOARD),
    ("keys", KEYBOARD),
    ("piano", KEYBOARD),
    ("oxygen", KEYBOARD),
    ("mpk", KEYBOARD),
    ("launchkey", KEYBOARD),
    ("minilab", KEYBOARD),
)


def suggest(port: str) -> str:
    """The role a port's name suggests; "" if it says nothing."""
    low = str(port).lower()
    for part, role in HINTS:
        if part in low:
            return role
    return ""


def label(role: str) -> str:
    return role or NOT_USED


def from_label(text: str) -> str:
    text = str(text or "").strip()
    return "" if text == NOT_USED else text


def clean(roles: Any) -> dict[str, str]:
    """Stored roles as the agent needs them: {port_key: role}, no "not used"."""
    if not isinstance(roles, dict):
        return {}
    return {port_key(k): str(v) for k, v in roles.items() if v and split(v)[0] in ROLES}


def rows(stored: Any, ports: list[str]) -> list[tuple[str, str, str, bool, str]]:
    """The settings page's list: (key, name, role, connected, suggested) for
    every input plugged in, then those with a role that are not."""
    chosen = clean(stored)
    out, seen = [], set()
    for port in ports:
        key = port_key(port)
        if key in seen:
            continue
        seen.add(key)
        name = port[: len(key)] if port.lower().startswith(key) else port
        out.append((key, name, chosen.get(key, ""), True, suggest(port)))
    for key, role in chosen.items():
        if key not in seen:
            out.append((key, key, role, False, suggest(key)))
    # ALSA says the device twice ("APC mini mk2:APC mini mk2 Control"): its
    # first half is enough, unless two inputs of one device have it
    short = [name.split(":")[0] for _, name, *_ in out]
    return [
        (key, short[i] if short.count(short[i]) == 1 else name, *rest)
        for i, (key, name, *rest) in enumerate(out)
    ]


# --- in the agent ---------------------------------------------------------------------

_started: dict[str, Any] = {}  # port key -> the device JamCoder started for it


def _running(role: str) -> Any:
    """The device of this kind that runs now (from code or started here), or
    None. Never imports a module that is not loaded yet."""
    import sys

    alias, cls_name, _how = DEVICES[split(role)[0]]
    module = sys.modules.get(ALIASES[alias])
    cls = getattr(module, cls_name, None)
    return None if cls is None else cls.__dict__.get("_active")


def _make(role: str, port: str) -> Any:
    if role == CONTROLLER:
        module = importlib.import_module(ALIASES["midi_controller"])
        data = module.profile_for_ports([port])
        return module.MidiController(port, profile=data)
    role, mixer = split(role)
    alias, cls_name, how = DEVICES[role]
    cls = getattr(importlib.import_module(ALIASES[alias]), cls_name)
    return cls(port_name=port, **how, **({} if mixer else {"mixer": False}))


def stop(key: str) -> None:
    """Close what JamCoder started for this port, unless code took it over."""
    device = _started.pop(key, None)
    if device is not None and any(d is device for d in _devices):
        try:
            device.close()
        except Exception as exc:
            print(f"[ide-agent] midi: closing {key}: {exc!r}", flush=True)


def apply(roles: dict[str, str], old: dict[str, str]) -> None:
    """Roles changed: what JamCoder started for a port that now has another
    role (or none) closes; `start` starts the new one."""
    for key in list(_started):
        if roles.get(key) != old.get(key):
            stop(key)


def start(roles: dict[str, str], names: list[str]) -> None:
    """Every few seconds: a device whose port has a role and is plugged in
    gets started, once, unless one of its kind runs already (a set that makes
    its own `NanoKontrol2()` keeps it). Keyboards are `plug_tick`'s."""
    for key, role in roles.items():
        if role == KEYBOARD or key in _started:
            continue
        port = find_port(names, key)
        if port is None:
            continue
        if role in DEVICES and _running(role) is not None:
            continue
        if role == CONTROLLER and any(getattr(d, "port", None) == port for d in _devices):
            continue  # code reads it already
        try:
            _started[key] = _make(role, port)
            print(f"[ide-agent] midi: {port} as {role}", flush=True)
        except Exception as exc:  # a broken device must not stop the others
            _started[key] = None
            print(f"[ide-agent] midi: {port} as {role}: {exc!r}", flush=True)


def reset() -> None:
    """Tests: forget what was started."""
    _started.clear()
