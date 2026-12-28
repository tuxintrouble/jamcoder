"""JSON Lines protocol shared by the IDE and the in-process Renardo agent.

Standard library only: this module is imported inside Renardo's own Python
(pipx venv, Python 3.14) as well as in the IDE's venv. See docs/agent-protocol.md.
"""

from __future__ import annotations

import json
from typing import Any

PROTOCOL_VERSION = 1
# Players whose name starts with "_" are the IDE's own: not in the players
# list, no notes events. The preview players of the beat editor and the
# piano roll send notes all the same: they show what plays.
NOTED_HIDDEN = frozenset({"_jcbeat", "_jcroll"})
MAX_LINE_BYTES = 4 * 1024 * 1024  # guard against runaway messages


def own_midi_port(name: str) -> bool:
    """A MIDI port of JamCoder's own making, not a device: the ports
    python-rtmidi opens for each reader ("RtMidiIn Client:RtMidi input 140:0")
    and the ones sclang's MIDIClient makes ("SuperCollider:in0 139:0").
    A virtual port another program opens with rtmidi keeps its own name
    ("RtMidiOut Client:JC Test Keys 128:0"): a device like any other."""
    name = str(name or "")
    return name.startswith(
        ("RtMidiIn Client:RtMidi input", "RtMidiOut Client:RtMidi output", "SuperCollider:")
    )


# Around each question to the server whether it has a SynthDef: scsynth says
# "Command not found" for both, so the "SynthDef … not found" of the
# question stands between them in sclang's log, and the IDE leaves it out.
PROBE_QUIET = "/jamcoder_quiet"
PROBE_LOUD = "/jamcoder_loud"

# What is said, and with which fields: the one list. The handlers of the
# server, the requests of the IDE, the events of the fake backend and the
# tables in docs/agent-protocol.md are all checked against it (test_protocol).
REQUESTS: dict[str, tuple[str, ...]] = {
    "hello": ("token", "protocol_version", "client"),
    "exec": ("code", "quantize", "at"),
    "list_synths": (),
    "list_attributes": (),
    "list_samples": (),
    "list_scales": (),
    "inspect": ("code", "count"),
    "play_sample": ("char", "index", "pack"),
    "play_file": ("path", "pos", "sus", "tempo", "stretch", "back"),
    "find_sample": ("name",),
    "play_synth": ("synth", "args"),
    "stop_preview": (),
    "players": (),
    "set_value": ("target", "value"),
    "set_attr": ("player", "attr", "value"),
    "player_values": ("player", "attrs"),
    "player_action": ("player", "action"),
    "phase": ("player", "origin", "next_bar", "join"),
    "stop_all": (),
    "restart_players": (),
    "cue": ("players", "on"),
    "cue_stop": (),
    "cue_config": ("out", "volume"),
    "load_synth": ("name", "code"),
    "load_synths": ("folder",),
    "load_table": ("buf", "values", "offset", "total"),
    "cancel_exec": ("exec",),
    "panic": (),
    "arrange": ("on", "skip"),
    "shutdown": (),
    "subscribe": ("events", "spectrum", "scope", "level"),
    "midi_ports": (),
    "controller_control": ("kind", "strip", "value", "device"),
    "controller_button": ("button", "pressed", "device"),
    "controller_learn": ("cancel", "device"),
    "keyboard_port": ("name",),
    "midi_roles": ("roles",),
    "keyboard_note": ("note", "velocity", "on"),
    "keyboard_synth": ("synth",),
    "keyboard_fx": ("fx",),
    "midi_out": (),
    "keyboard_hold": ("hold",),
    "keyboard_arp": ("settings", "sources", "handover"),
    "midi_monitor": ("on",),
    "record": ("path",),
    "keyboard_record": ("action", "click", "bars", "loop"),
    "metronome": ("on",),
    "bounce": ("action", "players", "dur", "filename", "path", "code", "copy"),
    "loop_record": ("action", "bars", "channel", "stereo", "click", "offset"),
    "loop_input": ("on", "channel", "stereo", "gain", "monitor", "fx"),
    "launcher": ("columns", "lights", "device", "members", "buttons", "dim"),
    "mixer_columns": ("columns", "members"),
    "mixer_levels": ("levels",),
    "device_steps": ("launcher", "mixer"),
    "mixer_input": ("strip", "kind", "value"),
    "instrument_page": ("player", "values", "mode", "page"),
    "master_source": ("code",),
}
EVENTS: dict[str, tuple[str, ...]] = {
    "notes": ("items", "latency"),
    "osc": ("items", "dropped"),
    "clock": ("bpm", "beat", "bar", "beats_per_bar", "latency", "scale", "scale_steps", "root"),
    "players": ("players", "muted", "cued"),
    "server": ("avg_cpu", "peak_cpu", "synths", "ugens"),
    "levels": ("levels",),
    "spectrum": ("spectra",),
    "scope": ("waves",),
    "log": ("level", "text"),
    "controller": (
        "present",
        "name",
        "dock",
        "device",
        "connected",
        "port",
        "offset",
        "kind",
        "faders",
        "shift",
        "columns",
        "layout",
        "bound",
        "mixer",
        "mode",
    ),
    "keyboard": (
        "present",
        "dock",
        "port",
        "connected",
        "synth",
        "hold",
        "transpose",
        "pressed",
        "recent",
        "played",
        "recording",
        "recorded",
        "arp",
        "fx",
    ),
    "recorded": ("notes", "bars", "beats_per_bar", "arp", "start", "fixed"),
    "midi_heard": ("port", "name", "text"),
    "synth_loaded": ("name", "ok", "message"),
    "table_loaded": ("buf", "ok", "message"),
    "bounce": ("state", "start", "beats", "bpm", "names", "path", "seconds", "reason"),
    "loop_record": ("state", "sample", "path", "beats", "start", "end", "bar", "late", "message"),
    "after": ("id", "state", "players", "times", "run", "start", "end", "scene", "player", "beat"),
    "launch": ("pad", "track", "scene", "stop_all", "other", "device", "action"),
    "mixer": ("columns", "bound", "master"),
    "instrument": ("mode", "control", "slot", "value", "device"),
    "nav": ("action", "mode", "column", "device", "width"),
    "pickup": ("mode", "control", "slot", "device"),
}
# The fields of what the events carry in lists.
ITEMS: dict[str, tuple[str, ...]] = {
    "notes": ("player", "synth", "n", "sec", "pitch", "beat", "parts", "file"),
    "osc": ("t", "ahead", "lines"),
    "players": ("name", "synth", "stopping", "muted", "solo", "cued"),
    "groups": ("name", "type", "controls"),
    "widget": ("label", "value", "untouched", "text", "linked", "lit"),
    "columns": (
        "strip",
        "name",
        "players",
        "vol",
        "pan",
        "playing",
        "stopping",
        "pending",
        "device",
    ),  # fmt: skip
}
REQUEST_TYPES = frozenset(REQUESTS)
EVENT_NAMES = frozenset(EVENTS)
# sent only when subscribed
ON_REQUEST_EVENTS = frozenset({"notes", "osc", "levels", "spectrum", "scope"})
DEFAULT_EVENTS = EVENT_NAMES - ON_REQUEST_EVENTS


class ProtocolError(ValueError):
    """Raised for malformed protocol messages."""


def encode(message: dict[str, Any]) -> bytes:
    """Serialise one message as a single UTF-8 JSON line terminated by a newline."""
    if not isinstance(message, dict) or "type" not in message:
        raise ProtocolError("message must be a dict with a 'type' field")
    line = json.dumps(message, ensure_ascii=False, separators=(",", ":"), default=str)
    return line.encode("utf-8") + b"\n"


def decode(line: bytes | str) -> dict[str, Any]:
    """Parse one JSON line into a message dict."""
    if isinstance(line, bytes):
        if len(line) > MAX_LINE_BYTES:
            raise ProtocolError("message too large")
        line = line.decode("utf-8")
    line = line.strip()
    if not line:
        raise ProtocolError("empty line")
    try:
        message = json.loads(line)
    except json.JSONDecodeError as exc:
        raise ProtocolError(f"invalid JSON: {exc}") from exc
    if not isinstance(message, dict) or not isinstance(message.get("type"), str):
        raise ProtocolError("message must be an object with a string 'type'")
    return message


class LineBuffer:
    """Collects bytes from a socket and yields complete messages."""

    def __init__(self) -> None:
        self._buffer = b""

    def feed(self, data: bytes, on_error=None) -> list[dict[str, Any]]:
        """Complete messages in `data` and what was left over before. A bad
        line raises, unless `on_error(exc)` takes it: then the good lines
        around it still count."""
        self._buffer += data
        if len(self._buffer) > MAX_LINE_BYTES and b"\n" not in self._buffer:
            self._buffer = b""
            raise ProtocolError("message too large")
        *lines, self._buffer = self._buffer.split(b"\n")
        messages = []
        for line in lines:
            if not line.strip():
                continue
            try:
                messages.append(decode(line))
            except ProtocolError as exc:
                if on_error is None:
                    raise
                on_error(exc)
        return messages


# --- constructors -----------------------------------------------------------


def request(msg_id: int, type_: str, **fields: Any) -> dict[str, Any]:
    if type_ not in REQUEST_TYPES:
        raise ProtocolError(f"unknown request type: {type_}")
    return {"id": msg_id, "type": type_, **fields}


def result_ok(msg_id: int, **fields: Any) -> dict[str, Any]:
    return {"id": msg_id, "type": "result", "ok": True, **fields}


def result_error(
    msg_id: int,
    error_type: str,
    message: str,
    line: int | None = None,
    traceback: str | None = None,
) -> dict[str, Any]:
    return {
        "id": msg_id,
        "type": "result",
        "ok": False,
        "error": {"type": error_type, "message": message, "line": line, "traceback": traceback},
    }


def event(name: str, /, **fields: Any) -> dict[str, Any]:
    if name not in EVENT_NAMES:
        raise ProtocolError(f"unknown event: {name}")
    return {"type": "event", "event": name, **fields}


# --- a mixer strip's fader: its place (0 … 1) and the volume it gives ------------

FADER_UNITY = 0.8  # the place of 0 dB: the player as written; above it louder
FADER_TOP_DB = 6.0  # dB at the top
FADER_KNEE = 0.25  # below this place the volume fades straight down to silence


def _fader_db(unit: float) -> float:
    return (unit - FADER_UNITY) / (1 - FADER_UNITY) * FADER_TOP_DB


def fader_gain(unit: float) -> float:
    """The volume (amplify) of a strip's fader at `unit`: 0 dB at FADER_UNITY,
    +6 dB at the top, even steps in dB down to the knee, then straight to 0,
    as a mixing desk's fader."""
    unit = max(0.0, min(1.0, float(unit)))
    if unit >= FADER_KNEE:
        return 10 ** (_fader_db(unit) / 20)
    return unit / FADER_KNEE * 10 ** (_fader_db(FADER_KNEE) / 20)


def fader_unit(gain: float) -> float:
    """The place of the fader for a volume, fader_gain backwards."""
    import math

    knee = fader_gain(FADER_KNEE)
    gain = max(0.0, float(gain))
    if gain <= knee:
        return gain / knee * FADER_KNEE
    unit = FADER_UNITY + 20 * math.log10(gain) / FADER_TOP_DB * (1 - FADER_UNITY)
    return max(0.0, min(1.0, unit))
