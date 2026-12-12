"""Language backend interface.

The editor, panels and projection window talk only to a Backend, never to a
specific language runtime. Renardo is the first backend; FoxDot, TidalCycles
or Sonic Pi may follow later (no priority).

Threading contract: backends may use worker threads, but every callback into
the GUI goes through `post`, which the app wires to a queue drained with
Tk's `after()`. Backends never touch Tk objects.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ..language import Language

Post = Callable[[str, dict[str, Any]], None]
"""post(event_name, payload) – thread-safe hand-off to the GUI thread."""


@dataclass(frozen=True)
class Capabilities:
    execute: bool = True
    quantized_execute: bool = False  # run at next bar
    completion: bool = False  # synths/params from the runtime
    note_events: bool = False  # enables live highlighting
    clock_events: bool = False
    players: bool = False  # player gutter, S/M/R
    sample_browser: bool = False
    synth_browser: bool = False
    controller: bool = False  # nanoKONTROL2 state mirroring
    osc_stream: bool = False  # what goes to the sound server, as `osc` events
    keyboard: bool = False  # notes played at once (on-screen keyboard, MIDI keys)
    record: bool = False  # what is heard, written to a file by the sound server
    extra: frozenset[str] = field(default_factory=frozenset)


@dataclass(frozen=True)
class Option:
    """One setting of a backend, shown in the settings window.

    kind: "path" (a program), "text", "choice", "bool", "folders" (a list
    of paths), "code" (lines of the language, run when the runtime is
    ready) or "roles" (what each MIDI input is for; choices: the ports).
    page: where the settings window shows it ("engine", "advanced",
    "samples", "devices"); at_start: it applies when the runtime starts again.
    """

    key: str
    label: str
    kind: str = "text"
    default: Any = ""
    hint: str = ""
    choices: tuple[str, ...] = ()  # for "choice": what to pick from (typing works, too)
    page: str = "engine"
    at_start: bool = False


def option_values(options: list[Option], stored: Any) -> dict[str, Any]:
    """Stored settings as the options mean them; anything odd is the default."""
    stored = stored if isinstance(stored, dict) else {}
    out: dict[str, Any] = {}
    for option in options:
        value = stored.get(option.key, option.default)
        if option.kind == "bool":
            value = bool(value)
        elif option.kind == "folders":
            value = [value] if isinstance(value, str) else value
            value = value if isinstance(value, (list, tuple)) else []
            value = [str(item).strip() for item in value if str(item).strip()]
        elif option.kind == "code":
            value = code_text(value)
        elif option.kind == "roles":  # {port key: role} of the MIDI inputs
            from jamcoder_agent.controllers.roles import clean

            value = clean(value)
        else:
            value = str(value if value is not None else "").strip()
        out[option.key] = value
    return out


def code_text(value: Any) -> str:
    """Code as typed: blank lines around it go, the indentation stays."""
    lines = str(value if value is not None else "").replace("\r\n", "\n").split("\n")
    while lines and not lines[0].strip():
        lines.pop(0)
    return "\n".join(line.rstrip() for line in lines).rstrip()


@dataclass
class ExecResult:
    ok: bool
    error_type: str | None = None
    message: str | None = None
    line: int | None = None  # 1-based line within the executed block
    traceback: str | None = None


class Backend(ABC):
    """A live coding language runtime the IDE can drive."""

    name: str = "base"
    file_extensions: tuple[str, ...] = (".py",)

    def __init__(self, post: Post) -> None:
        self.post = post
        self.language = Language()  # completion, hints, templates, linter

    @property
    @abstractmethod
    def capabilities(self) -> Capabilities: ...

    def options(self) -> list[Option]:
        """Settings of this backend (program path, start options, …)."""
        return []

    def sample_pack(self) -> str:
        """Where the runtime keeps samples it makes (bounce); "" for none."""
        return ""

    def configure(self, values: dict[str, Any]) -> None:  # noqa: B027 (optional)
        """Take the settings (see `options`). Called before `start` and again
        whenever they change; what needs a restart applies at the next start."""

    @abstractmethod
    def start(self) -> None:
        """Start or connect to the runtime. Must not block the GUI thread."""

    def restart(self) -> bool:
        """Start the runtime again if it is not running. True if it was started."""
        return False

    @abstractmethod
    def stop(self, keep_runtime: bool = False) -> None:
        """Disconnect; terminate the runtime unless keep_runtime is True."""

    @abstractmethod
    def execute(
        self,
        code: str,
        first_line: int = 1,
        quantize: str = "now",
        on_done: Callable[[ExecResult], None] | None = None,
    ) -> None:
        """Run a code block asynchronously; on_done is called via post()."""

    @abstractmethod
    def stop_all(self) -> None: ...

    def panic(self) -> None:
        self.stop_all()

    # Optional queries – return empty data when unsupported.
    def synths(self) -> list[dict[str, Any]]:
        """Known synths: [{name, args}]. A backend that learns them later
        posts a `synths` event with the same list."""
        return []

    def live_synths(self) -> list[str]:
        """The synths that make sense on a keyboard: those with a pitch."""
        return [s["name"] for s in self.synths()]

    def attributes(self) -> dict[str, Any]:
        return {}

    # Players (capabilities.players). Their state arrives as `players` events:
    # {players: [{name, synth, stopping, muted, solo}]}, running players only.
    def player_action(self, player: str, action: str) -> None:
        """ "stop", "stop_at_bar", "mute" (toggle) or "solo" (toggle)."""
        return

    def set_attr(self, player: str, attr: str, value: float) -> None:
        """Change one attribute of a running player without running code."""
        return

    def set_value(self, target: str, value: float) -> None:
        """Move an inline slider (`slider(...)`) by its id."""
        return

    def controller_learn(
        self, on_done: Callable[[dict | None], None] | None = None, device: str | None = None
    ) -> None:
        """Wait for a controller knob or fader to move, then call
        `on_done({"kind": "knob" | "fader", "number": n})` via post(), or
        `on_done(None)` on timeout. Without `on_done`: cancel."""
        return

    # Library (capabilities.sample_browser / synth_browser).
    def fetch(self, kind: str, on_done: Callable[[dict], None]) -> None:
        """Ask for "samples" ({char: {description, files: [{index, name, path}]}})
        or "scales" ({name: [semitones]}); the answer comes through post()."""
        self.post("call", {"fn": on_done, "arg": {}})

    def inspect(self, code: str, on_done: Callable[[dict], None]) -> None:
        """First values of a pattern expression, through post():
        {"kind", "values", "length"} or {"error": text}."""
        self.post("call", {"fn": on_done, "arg": {"error": "not available"}})

    def play_sample(self, char: str, index: int, pack: int = 0) -> None:
        """A sample of a play-string character; `pack` is its `spack`."""
        return

    def play_file(self, path: str) -> None:
        """A sample of a loop folder (list "samples": entries with "folder")."""
        return None  # noqa: RET501 - like play_sample: a backend may not have it

    def play_synth(self, synth: str, args: dict | None = None) -> None:
        return None

    def stop_preview(self) -> None:
        """End what a preview plays now."""
        return

    # Controller (capabilities.controller). The runtime owns the controller;
    # its state arrives as `controller` events, input goes back through these.
    def controller_control(
        self, kind: str, strip: int, value: float, device: str | None = None
    ) -> None:
        """Move the "knob" or "fader" of strip 1-8 to `value` (0..1). `device`:
        the controller's `name` (its `controller` event); None: the one made last."""
        return

    def controller_button(
        self, button: str, pressed: bool = True, device: str | None = None
    ) -> None:
        """Press or release a button: s1-s8, m1-m8, r1-r8, cycle, track_prev,
        track_next, play, stop, rew, ff, rec, marker_set, marker_prev, marker_next."""
        return

    def launcher(
        self,
        columns: list[str],
        lights: list[list],
        device: str | None = None,
        members: dict | None = None,
    ) -> None:
        """The launcher grid for a controller that shows it (an APC mini): the
        player of each column (its fader follows) and the pads' lights, each
        [column, row, state, colour]; `members` the players of group columns.
        Presses come back as `launch` events."""
        return

    # OSC stream (capabilities.osc_stream): `osc` events only while watched,
    # they are many.
    def watch_osc(self, on: bool) -> None:
        return

    # Keyboard (capabilities.keyboard): a key down / up, played at once, not
    # on the clock; its state comes back as `keyboard` events.
    def keyboard_note(self, note: int, velocity: int = 100, on: bool = True) -> None:
        return

    def keyboard_synth(self, synth: str) -> None:
        return

    def keyboard_hold(self, hold: bool) -> None:
        """True: a note lasts as long as its key; False: the synth's own length."""
        return

    def record(self, path: str, on_done: Callable[[dict], None] | None = None) -> None:
        """Record what is heard into `path` (a WAV); "" stops. `on_done` gets
        {"ok", "time" (wall clock when it started or stopped), "error"} in the
        GUI thread."""
        if on_done is not None:
            on_done({"ok": False, "error": "no recording here"})

    def keyboard_record(
        self, action: str, on_done: Callable[[dict], None] | None = None, click: bool = True
    ) -> None:
        """ "start" (from the next bar; `click` on each beat before it), "stop"
        or "cancel". After "stop",
        `on_done` gets {"notes": [{beat, note, velocity, length}], "bars",
        "beats_per_bar"} in the GUI thread; {} if nothing was recording."""
        return
