"""Device files: a controller described in one file, JSON or Python, to pass
on (docs/konzept-geraete.md). Stdlib only; runs in the Renardo process.

    {"device": "My Fader Box", "port": "FaderBox", "columns": 16,
     "controls": {"knob":  {"type": "knob",  "cc": [16, 17, …]},
                  "fader": {"type": "fader", "cc": {"first": 0, "count": 16}},
                  "s":     {"type": "button", "cc": {"first": 32, "count": 16}}},
     "mixer": {"fader": "fader", "pan": "knob", "start": "s"},
     "player": {"rows": ["knob", "fader"]},
     "nav": {"mode": {"cc": 46}, "track_prev": {"cc": 58}, …}}

A Python file makes a dict `DEVICE` of the same kind and may put functions
beside it (`light`, `start`, `pad`); `load` hands them on under
"functions". `columns` (8 if not given) is how many columns a page has in
the mixer, the player view and the launcher while this device drives them.

`mapping(spec)` turns a device into the mapping `mapped.MappedDevice`
reads (control changes by role), with its `columns`.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

COLUMNS = 8  # without a word in the file: as the devices JamCoder began with
KINDS = ("knob", "fader", "button")
MIXER = ("fader", "pan", "start", "start_at_bar", "mute", "solo")
NAV = ("mode", "track_prev", "track_next", "page_prev", "page_next", "record", "loop")
FOCUS = ("start", "mute", "start_at_bar")  # buttons of the player shown, in instrument mode
SUFFIXES = (".json", ".py")
FUNCTIONS = ("light", "start", "pad")
CC_ONLY = "mixer, instrument, nav and focus read CCs only for now (the launcher reads notes too)"


class DeviceFileError(ValueError):
    """What is wrong with a device file, said so that one can fix it."""


def messages(spec: Any, what: str) -> list[tuple[str, int, int]]:
    """[(kind "cc" or "note", number, channel 0-15)] of a row of controls:
    {"cc": [0, 1, …]}, {"cc": {"first": 0, "count": 8, "step": 1}}, the
    same with "note"; "channel" (1-16) for the row."""
    if not isinstance(spec, dict):
        raise DeviceFileError(f'{what}: give cc or note, e.g. {{"cc": [0, 1, 2]}}')
    kinds = [k for k in ("cc", "note") if k in spec]
    if len(kinds) != 1:
        raise DeviceFileError(f"{what}: give either cc or note")
    kind = kinds[0]
    channel = _number(spec.get("channel", 1), f"{what}: channel") - 1
    if not 0 <= channel <= 15:
        raise DeviceFileError(f"{what}: channel counts 1 to 16")
    numbers = spec[kind]
    if isinstance(numbers, dict):
        first = _number(numbers.get("first", 0), f"{what}: first")
        count = _number(numbers.get("count", 1), f"{what}: count")
        step = _number(numbers.get("step", 1), f"{what}: step")
        numbers = [first + i * step for i in range(count)]
    elif isinstance(numbers, int) and not isinstance(numbers, bool):
        numbers = [numbers]
    if not isinstance(numbers, list) or not numbers:
        raise DeviceFileError(f"{what}: {kind} is a number, a list or {{first, count}}")
    out = []
    for number in numbers:
        value = _number(number, f"{what}: {kind}")
        if not 0 <= value <= 127:
            raise DeviceFileError(f"{what}: {kind} {value} is not 0 to 127")
        out.append((kind, value, channel))
    return out


def _number(value: Any, what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise DeviceFileError(f"{what}: a whole number, not {value!r}")
    return value


def normalise(data: Any, source: str = "device") -> dict:
    """The device with its rows as messages, checked."""
    if not isinstance(data, dict):
        raise DeviceFileError(f"{source}: the file holds no device (a dict at the top)")
    if "controls" not in data and "launcher" not in data:
        raise DeviceFileError(f'{source}: say what it has: "controls", a "launcher" part, or both')
    name = str(data.get("device") or "").strip()
    if not name:
        raise DeviceFileError(f'{source}: give the device a name ("device")')
    columns = _number(data.get("columns", COLUMNS), f"{name}: columns")
    if not 1 <= columns <= 64:
        raise DeviceFileError(f"{name}: columns counts 1 to 64")
    controls = _controls(data.get("controls") or {}, name)
    out = {
        "device": name,
        "port": str(data.get("port") or name),
        "about": str(data.get("about") or ""),
        "columns": columns,
        "controls": controls,
    }
    out.update(_roles(data, controls, name, columns))
    if "launcher" in data:
        out["launcher"] = launcher(data["launcher"], name, columns)
    if "lights" in data:
        out["lights"] = data["lights"]
    return out


def _shifted(data: dict, key: str, meanings: tuple, what: str) -> dict[int, str]:
    """{stop button: meaning} of the stop buttons that mean something with shift."""
    out = {}
    for button, meaning in (data.get(key) or {}).items():
        if meaning not in meanings or not str(button).isdigit():
            raise DeviceFileError(f"{what}: {key}: stop number to {', '.join(meanings)}")
        out[int(button)] = meaning
    return out


DIRECTIONS = ("up", "down", "left", "right")
MODES = ("mixer", "player", "controls", "launcher")  # as mapped.MODES
FADER_MODES = (*MODES, "pan")  # mode_buttons: "pan" is the mixer, its faders on the pan
SOFT_KEYS = ("stop", "solo", "mute", "arm", "select")


def launcher(data: Any, name: str, columns: int) -> dict:
    """The pads, stop and scene buttons, shift, faders of a grid controller:

        {"rows": 8,
         "pads": {"note": {"first": 56, "column": 1, "row": -8}},  # row 1 at the top
         "stops": {"note": {"first": 100, "count": 8}}, "stops_at": "bottom",
         "scenes": {"note": {"first": 112, "count": 8}},
         "shift": {"note": 122},
         "faders": {"cc": {"first": 48, "count": 9}}, "master": true, "free_name": "apf",
         "pages": 4, "page_buttons": {"5": "up", "6": "down", "7": "left", "8": "right"},
         "mode_buttons": {"1": "mixer", "2": "player", "3": "controls", "4": "launcher"},
         "lights": {"playing": [21, 6], …}, "colours": {"red": 5, …},
         "channel": 1,
         "soft_keys": {"1": "stop", "2": "solo", "3": "mute", "4": "arm", "5": "select"},
         "stop_all": 8, "device_keys": [6, 7], "button_lights": true}

    `channel` (1-16): only what comes on it counts (the APC sends its own
    drum mode on 10); without it, every channel. `soft_keys`: scene buttons
    that, with shift, say what the stop buttons do; `stop_all` the scene
    button that, with shift, stops every column; `device_keys` scene buttons
    the device uses itself with shift; `button_lights`: the stop and scene
    buttons light up (note-on, velocity 0 off, 1 on).
    Pads may also be a list of rows, top first: {"note": [[56, 57, …], …]}."""
    what = f"{name}: launcher"
    if not isinstance(data, dict):
        raise DeviceFileError(f"{what}: a dict with rows and pads")
    rows = _number(data.get("rows", COLUMNS), f"{what}: rows")
    out: dict[str, Any] = {"rows": rows, "pads": _pads(data.get("pads"), what, columns, rows)}
    for key, most in (("stops", columns), ("scenes", rows)):
        if key in data:
            found = messages(data[key], f"{what}: {key}")
            if len(found) > most:
                raise DeviceFileError(f"{what}: {key}: {len(found)}, there are only {most}")
            out[key] = found
    out["stops_at"] = str(data.get("stops_at") or "bottom")
    if out["stops_at"] not in ("bottom", "top"):
        raise DeviceFileError(f"{what}: stops_at is bottom or top")
    if "shift" in data:
        out["shift"] = messages(data["shift"], f"{what}: shift")[0]
    if "faders" in data:
        out["faders"] = messages(data["faders"], f"{what}: faders")
    out["master"] = bool(data.get("master", False))
    out["free_name"] = str(data.get("free_name") or "fader")
    if not out["free_name"].isidentifier():
        raise DeviceFileError(f"{what}: free_name is a Python name, like apf")
    out["pages"] = _number(data.get("pages", 4), f"{what}: pages")
    if "channel" in data:
        channel = _number(data["channel"], f"{what}: channel")
        if not 1 <= channel <= 16:
            raise DeviceFileError(f"{what}: channel is 1 to 16")
        out["channel"] = channel - 1
    out.update(_with_shift(data, what))
    for key in ("lights", "colours"):
        if key in data:
            if not isinstance(data[key], dict):
                raise DeviceFileError(f"{what}: {key} is a dict")
            out[key] = data[key]
    return out


def _with_shift(data: dict, what: str) -> dict:
    """What the stop and scene buttons do with shift, and whether they light."""
    out: dict[str, Any] = {
        "page_buttons": _shifted(data, "page_buttons", DIRECTIONS, what),
        "mode_buttons": _shifted(data, "mode_buttons", FADER_MODES, what),
        "soft_keys": _shifted(data, "soft_keys", SOFT_KEYS, what),
        "stop_all": _number(data.get("stop_all", 0), f"{what}: stop_all"),
        "button_lights": bool(data.get("button_lights", False)),
        "mode_sysex": tuple(
            _number(b, f"{what}: mode_sysex") for b in data.get("mode_sysex") or ()
        ),
        "own_modes": {
            int(k): str(v) for k, v in (data.get("own_modes") or {}).items() if str(k).isdigit()
        },
        "leave_modes": tuple(
            _number(m, f"{what}: leave_modes") for m in data.get("leave_modes") or ()
        ),
    }
    keys = data.get("device_keys") or []
    if not isinstance(keys, list):
        raise DeviceFileError(f"{what}: device_keys is a list of scene buttons")
    out["device_keys"] = tuple(_number(k, f"{what}: device_keys") for k in keys)
    both = set(out["page_buttons"]) & set(out["mode_buttons"])
    if both:
        raise DeviceFileError(f"{what}: mode_buttons: stop {min(both)} turns the page already")
    return out


def _pads(spec: Any, what: str, columns: int, rows: int) -> list[list[tuple[str, int]]]:
    """[row][column] -> (kind, number), row 0 at the top."""
    if not isinstance(spec, dict) or len([k for k in ("cc", "note") if k in spec]) != 1:
        raise DeviceFileError(f"{what}: pads: note or cc, a formula or a list of rows")
    kind = "cc" if "cc" in spec else "note"
    numbers = spec[kind]
    if isinstance(numbers, dict):
        first = _number(numbers.get("first", 0), f"{what}: pads first")
        across = _number(numbers.get("column", 1), f"{what}: pads column")
        down = _number(numbers.get("row", -columns), f"{what}: pads row")
        grid = [[first + c * across + r * down for c in range(columns)] for r in range(rows)]
    elif isinstance(numbers, list) and all(isinstance(r, list) for r in numbers):
        grid = numbers
        if len(grid) != rows or any(len(r) != columns for r in grid):
            raise DeviceFileError(f"{what}: pads: {rows} rows of {columns}")
    else:
        raise DeviceFileError(f"{what}: pads: a formula {{first, column, row}} or a list of rows")
    out = []
    for row in grid:
        line = []
        for number in row:
            value = _number(number, f"{what}: pads")
            if not 0 <= value <= 127:
                raise DeviceFileError(f"{what}: pads: {value} is not 0 to 127")
            line.append((kind, value))
        out.append(line)
    return out


def _controls(rows: dict, name: str) -> dict:
    controls = {}
    for row, spec in rows.items():
        kind = str((spec or {}).get("type") or "")
        if kind not in KINDS:
            raise DeviceFileError(f"{name}: control {row}: type is one of {', '.join(KINDS)}")
        controls[str(row)] = {"type": kind, "messages": messages(spec, f"{name}: {row}")}
    return controls


def _roles(data: dict, controls: dict, name: str, columns: int) -> dict:
    """mixer, instrument, nav and focus, checked against the rows."""
    out: dict[str, Any] = {}
    mixer = {}
    for what, row in (data.get("mixer") or {}).items():
        if what not in MIXER:
            raise DeviceFileError(f"{name}: mixer: {what} is not one of {', '.join(MIXER)}")
        mixer[what] = _row(controls, row, f"{name}: mixer {what}", columns)
    if mixer:
        out["mixer"] = mixer
    instrument = data.get("player")
    if instrument:
        rows = instrument.get("rows") if isinstance(instrument, dict) else None
        if not isinstance(rows, list) or not rows:
            raise DeviceFileError(f'{name}: instrument: rows, e.g. ["knob", "fader"]')
        out["player"] = {"rows": [_row(controls, r, f"{name}: instrument", columns) for r in rows]}
    for section, allowed in (("nav", NAV), ("focus", FOCUS)):
        found = {}
        for what, spec in (data.get(section) or {}).items():
            if what not in allowed:
                raise DeviceFileError(
                    f"{name}: {section}: {what} is not one of {', '.join(allowed)}"
                )
            spec = spec if isinstance(spec, dict) else {"cc": spec}
            found[what] = messages(spec, f"{name}: {section} {what}")[0]
            if found[what][0] != "cc":
                raise DeviceFileError(f"{name}: {section} {what} sends a note; {CC_ONLY}")
        if found:
            out[section] = found
    return out


def _row(controls: dict, row: Any, what: str, columns: int) -> str:
    if row not in controls:
        known = ", ".join(controls) or "none yet"
        raise DeviceFileError(f"{what}: no control row {row!r} (rows: {known})")
    count = len(controls[row]["messages"])
    if count != columns:
        raise DeviceFileError(f"{what}: {row} has {count}, columns says {columns}")
    if any(kind != "cc" for kind, _n, _ch in controls[row]["messages"]):
        raise DeviceFileError(f"{what}: {row} sends notes; {CC_ONLY}")
    return str(row)


def load(path: Path) -> dict:
    """A device file, JSON or Python, checked; DeviceFileError if not right."""
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise DeviceFileError(f"{path.name}: {exc.strerror or exc}") from exc
    functions: dict[str, Callable] = {}
    if path.suffix == ".py":
        space: dict[str, Any] = {"__name__": f"jamcoder_device_{path.stem}"}
        try:
            exec(compile(text, str(path), "exec"), space)  # noqa: S102 - the user's own file
        except Exception as exc:
            raise DeviceFileError(f"{path.name}: {type(exc).__name__}: {exc}") from exc
        data = space.get("DEVICE")
        functions = {n: space[n] for n in FUNCTIONS if callable(space.get(n))}
    else:
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise DeviceFileError(f"{path.name}: not JSON ({exc})") from exc
    out = normalise(data, path.name)
    if functions:
        out["functions"] = functions
    out["file"] = str(path)
    return out


def files(folders: list[Path]) -> list[Path]:
    """The device files in these folders, the first folder's first."""
    found = []
    for folder in folders:
        try:
            found += sorted(p for p in folder.iterdir() if p.suffix in SUFFIXES)
        except OSError:
            continue
    return found


def find(
    port: str, folders: list[Path], report: Callable[[str], None] | None = None
) -> dict | None:
    """The device whose `port` is part of the port's name, or None; a
    broken file is reported and skipped."""
    from . import find_port

    for path in files(folders):
        try:
            spec = load(path)
        except DeviceFileError as exc:
            if report is not None:  # which file, also when the device's name leads
                text = str(exc)
                report(text if text.startswith(path.name) else f"{path.name}: {text}")
            continue
        if find_port([port], str(spec.get("port") or "")):
            return spec
    return None


def mapping(spec: dict) -> dict:
    """What MappedDevice reads: control changes by role, and `columns`."""
    controls = spec["controls"]

    def numbers(row: str) -> list[int]:
        return [n for kind, n, _ch in controls[row]["messages"] if kind == "cc"]

    out: dict[str, Any] = {
        "device": spec["device"],
        "port": spec["port"],
        "columns": spec["columns"],
        "file": spec.get("file", ""),
    }
    if "mixer" in spec:
        out["mixer"] = {what: numbers(row) for what, row in spec["mixer"].items()}
    if "player" in spec:
        rows = spec["player"]["rows"]
        named = {}
        for row in rows:  # the roles MappedDevice knows: knobs on top, faders below
            kind = controls[row]["type"]
            named.setdefault("fader" if kind == "fader" else "knob", numbers(row))
        out["player"] = named
        out["instrument_rows"] = [numbers(row) for row in rows]
    for section in ("nav", "focus"):
        if section in spec:
            out[section] = {w: n for w, (kind, n, _ch) in spec[section].items() if kind == "cc"}
    if "lights" in spec:
        out["lights"] = spec["lights"]
    return out
