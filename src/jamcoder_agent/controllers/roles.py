"""What each MIDI input is for, as the IDE's settings say (page *devices*).

Standard library only: the IDE uses `ROLES` and `suggest` for its settings
page, the agent `start` for the devices JamCoder starts itself. A port is
stored by `port_key` (its name without ALSA's changing numbers).
"""

from __future__ import annotations

import os
import threading
from typing import Any

from . import _devices, find_port, port_key

KEYBOARD = "keyboard"
MIDI = "midi"  # any device, its controls only in code: jcmidi.cc(n), jcmidi.note(n)
# what a device with a device file (device_files.py) is there for, any of
# them: its mode button goes round them in this order (mapped.py). A pad
# controller's pads launch always; its faders follow the mode (launch_grid.py).
MODES = ("Mixer", "Player", "Controls", "Launcher")
LAUNCHER = "Launcher"
DEVICE = "device"  # the settings' kind for a device file: modes to tick
KINDS = ("", KEYBOARD, DEVICE, MIDI)  # "" = not used


def modes(role: str) -> list[str]:
    """["Mixer", "Controls"] for "Mixer + Controls": the modes of a role, in MODES order."""
    parts = {part.strip().lower() for part in str(role or "").split("+")}
    return [mode for mode in MODES if mode.lower() in parts]


def join(chosen) -> str:
    """The role of these modes, as stored: "Mixer + Player"."""
    chosen = {str(mode).lower() for mode in chosen}
    return " + ".join(mode for mode in MODES if mode.lower() in chosen)


def kind(role: str) -> str:
    """keyboard, midi, device (modes) or "" (not used)."""
    if role in (KEYBOARD, MIDI):
        return role
    return DEVICE if modes(role) else ""


def normal(role: str) -> str:
    """A role as stored, or "" for none."""
    found = kind(role)
    return join(modes(role)) if found == DEVICE else found


NOT_USED = "not used"

# part of a port's name (lower case) -> the role it suggests; first match wins
HINTS = (
    ("through", ""),
    ("nanokontrol", "Mixer + Player + Controls"),
    ("mk2 notes", KEYBOARD),  # the APC mini's note mode: its pads as keys
    ("apc mini", "Mixer + Launcher"),
    ("lpx", LAUNCHER),
    ("launchpad", LAUNCHER),
    ("lpminimk3", LAUNCHER),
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


def label(kind: str) -> str:
    return "MIDI" if kind == MIDI else kind or NOT_USED


def from_label(text: str) -> str:
    text = str(text or "").strip()
    return "" if text == NOT_USED else MIDI if text == "MIDI" else text


def clean(roles: Any) -> dict[str, str]:
    """Stored roles as the agent needs them: {port_key: role}, no "not used"."""
    if not isinstance(roles, dict):
        return {}
    return {port_key(k): normal(v) for k, v in roles.items() if normal(v)}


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
# the settings (work thread) and the plug tick (controller thread) start and
# stop devices; one at a time, and the roles are read inside it
lock = threading.RLock()
_watched: dict[str, float] = {}  # port key -> its device files' last change, when started


def _files_changed() -> float:
    """The newest change among the device files (yours and ours), 0 if none."""
    try:
        from . import device_files, mapped

        found = device_files.files([mapped.user_devices(), mapped.DEVICES])
        return max((os.stat(p).st_mtime for p in found), default=0.0) + len(found)
    except Exception:
        return 0.0


def reload_changed() -> None:
    """A device file saved (or added): the devices started from files start
    anew (`start` does it on the same tick), so a file can be tried out while
    it is written."""
    if not _watched:
        return
    now = _files_changed()
    for key, when in list(_watched.items()):
        if now != when:
            _watched.pop(key, None)
            stop(key)
            _started.pop(key, None)
            print(f"[devices] a device file changed: {key} starts anew", flush=True)


def _read_by_code(port: str) -> bool:
    """A device the code made reads this port already (it keeps it)."""
    started = [d for d in _started.values() if d is not None]
    for device in list(_devices):
        if any(device is d for d in started):
            continue
        wanted = str(getattr(device, "wanted", "") or getattr(device, "port", "") or "")
        if wanted and find_port([port], wanted):
            return True
    return False


def _make(role: str, port: str) -> Any:
    """The device for a port: its device file says whether it has pads (a
    launcher part: a grid controller) or controls (a MappedDevice)."""
    if kind(role) == DEVICE:
        from . import device_files, jcmix, mapped

        spec = device_files.find(
            port,
            [mapped.user_devices(), mapped.DEVICES],
            lambda text: print(f"[devices] {text}", flush=True),
        )
        if spec is None:
            raise LookupError(f"no device file for {port} (JamCoder/devices)")
        chosen = [mode.lower() for mode in modes(role)]
        if "launcher" in spec:
            from . import file_grid

            return file_grid.grid_class(spec)(port_name=port, modes=chosen)
        found = mapped.mapping_for(port)
        if found is None:
            raise LookupError(f"{port}: its device file has no controls")
        return mapped.MappedDevice(port, found, role, mix=jcmix.shared())
    if role == MIDI:  # no file, no modes: what it sends goes to jcmidi
        from . import mapped

        return mapped.MappedDevice(port, {"device": port.split(":")[0].strip()}, "")
    raise LookupError(f"no role {role!r}")


def stop(key: str) -> None:
    """Close what JamCoder started for this port, unless code took it over."""
    _watched.pop(key, None)
    device = _started.pop(key, None)
    if device is None:
        return
    from . import mapped

    # a launcher or controller lists itself in _devices (and leaves when code
    # takes its place); a device with controls is in mapped.devices
    if any(d is device for d in _devices) or device in mapped.devices:
        try:
            device.close()
        except Exception as exc:
            print(f"[caw-agent] midi: closing {key}: {exc!r}", flush=True)


def apply(roles: dict[str, str], old: dict[str, str]) -> None:
    """Roles changed: what JamCoder started for a port that now has another
    role (or none) closes; `start` starts the new one."""
    for key in list(_started):
        if roles.get(key) != old.get(key):
            stop(key)


def start(roles: dict[str, str], names: list[str]) -> None:
    """Every few seconds: a device whose port has a role and is plugged in
    gets started, once, unless code reads its port already. Keyboards are
    `plug_tick`'s."""
    reload_changed()
    for key, role in roles.items():
        if role == KEYBOARD or key in _started:
            continue
        port = find_port(names, key)
        if port is None:
            continue
        if _read_by_code(port):
            continue
        try:
            _started[key] = _make(role, port)
            print(f"[caw-agent] midi: {port} as {role}", flush=True)
        except Exception as exc:  # a broken device must not stop the others
            _started[key] = None
            print(f"[caw-agent] midi: {port} as {role}: {exc!r}", flush=True)
        _watch(key, role)


def _watch(key: str, role: str) -> None:
    if kind(role) == DEVICE:  # roles that come from files
        _watched[key] = _files_changed()


def reset() -> None:
    """Tests: forget what was started."""
    _started.clear()
    _watched.clear()
