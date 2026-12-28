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
    controller: bool = False  # devices' state mirrored (`controller` events)
    osc_stream: bool = False  # what goes to the sound server, as `osc` events
    keyboard: bool = False  # notes played at once (on-screen keyboard, MIDI keys)
    record: bool = False  # what is heard, written to a file by the sound server
    cue: bool = False  # players heard in the headphones first (cue output)
    own_synths: bool = False  # .scd SynthDefs loaded and played as the language's own
    extra: frozenset[str] = field(default_factory=frozenset)


@dataclass(frozen=True)
class Option:
    """One setting of a backend, shown in the settings window.

    kind: "path" (a program), "text", "pick" (text, or one of `choices`),
    "bool", "folders" (a list
    of paths), "code" (lines of the language, run when the runtime is
    ready), "roles" (what each MIDI input is for; choices: the ports) or
    "choice" (one of `choices`, the first being the default).
    page: where the settings window shows it ("engine", "advanced", "audio",
    "samples", "devices"); at_start: it applies when the runtime starts again.
    """

    key: str
    label: str
    kind: str = "text"
    default: Any = ""
    hint: str = ""
    choices: tuple[str, ...] = ()  # "roles": the MIDI ports; "choice": what to pick from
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
    pid: int | None = None  # of the runtime's process, if it has one

    def __init__(self, post: Post) -> None:
        self.post = post
        self.language = Language()  # completion, hints, templates, linter

    @property
    @abstractmethod
    def capabilities(self) -> Capabilities: ...

    def options(self) -> list[Option]:
        """Settings of this backend (program path, start options, …)."""
        return []

    def look_for_choices(self) -> None:  # noqa: B027 (optional)
        """Ask, in the background, for choices that take a while to find (the
        audio devices); a later `options()` has them."""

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
        at: float | None = None,
    ) -> int | None:
        """Run a code block asynchronously; on_done is called via post().
        Returns an id `cancel` takes while a "bar" block still waits. `at`
        (with "bar"): the beat to run at, an `after`'s end."""

    def cancel(self, run: int) -> None:
        """Do not run a block that waits for the bar (its on_done gets an
        ExecResult with error_type "Cancelled"); too late: nothing happens."""
        return

    @abstractmethod
    def stop_all(self) -> None: ...

    def panic(self) -> None:
        self.stop_all()

    def arrange(self, on: bool, skip: float = 0.0) -> None:
        """The arrangement plays (after() hands over) or not: by hand."""
        return  # an engine without after has nothing to switch

    def restart_players(self, on_done) -> None:
        """Start again the players that played before the last stop all or
        panic, as they were; `on_done(names)` on the GUI thread."""
        on_done([])

    # Optional queries – return empty data when unsupported.
    def synths(self) -> list[dict[str, Any]]:
        """Known synths: [{name, args}]. A backend that learns them later
        posts a `synths` event with the same list."""
        return []

    def live_synths(self) -> list[str]:
        """The synths that make sense on a keyboard: those with a pitch."""
        return [s["name"] for s in self.synths()]

    # Players (capabilities.players). Their state arrives as `players` events:
    # {players: [{name, synth, stopping, muted, solo}]}, running players only.
    def player_action(self, player: str, action: str) -> None:
        """ "stop", "stop_at_bar", "mute" (toggle) or "solo" (toggle)."""
        return

    def phase(self, player: str, origin: float, next_bar: bool = False,
              on_done: Callable[[float], None] | None = None,
              join: bool = False) -> None:  # fmt: skip
        """The player counts its pattern from beat `origin` (0: from 0, as
        usual): a take started right after it goes on seamlessly;
        `next_bar`: from the next bar, its pattern from the beginning;
        `join`: the next `>>` starts it at once, in step (a looped take).
        `on_done(origin)` in the GUI thread."""
        return

    def language_for(self, path) -> Language:
        """The language of a file: SuperCollider for .scd, else the backend's."""
        if path is not None and str(path).lower().endswith(".scd"):
            from .supercollider.language import SuperColliderLanguage

            if self._sc_language is None:
                self._sc_language = SuperColliderLanguage()
            return self._sc_language
        return self.language

    _sc_language: Language | None = None

    # Synths of one's own (capabilities.own_synths): .scd files of the synth folder.
    def synth_folders(self) -> list[tuple[str, str]]:
        """(what, folder) of synth code to read: the runtime's own, one's own."""
        return []

    # numbers for a synth to read, in a buffer of the server (the DX7 voices):
    # `tables()` gives them at each engine start, {buffer: values}
    tables: Callable[[], dict[int, list[float]]] | None = None

    def load_table(self, buf: int, values: list[float]) -> None:
        """Put `values` into buffer `buf`; a `table_loaded` event says how it went."""
        return

    def load_synth(self, name: str, code: str, on_done: Callable[[bool, str], None]) -> None:
        """Load the SynthDef `code` as the synth `name`; `on_done(ok, message)`
        in the GUI thread."""
        on_done(False, "no synths of one's own here")

    # Cueing (capabilities.cue): `players` events say `cued` per player and
    # `cued: [name]`, the keyboard ("@keyboard") and input ("@input") among them.
    def cue(self, players: list[str], on: bool | None = None) -> None:
        """Cue players (or "@keyboard", "@input") or take them back to the
        main output; None: each the other way. One that plays changes at the
        next bar."""
        return

    def cue_stop(self) -> None:
        """Stop every cued player."""
        return

    def set_attr(self, player: str, attr: str, value: float) -> None:
        """Change one attribute of a running player without running code."""
        return

    def player_values(self, player: str, attrs: list[str], on_done) -> None:
        """What `attrs` of a running player are now, {attr: number or None},
        to `on_done` in the GUI thread; {} when it cannot say."""
        on_done({})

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

    def play_file(self, path: str, pos: float = 0.0, sus: float = 8.0, tempo: float = 0.0,
                  stretch: bool = False, on_start=None, back: bool = False) -> None:  # fmt: skip
        """A sample file as `loop()` plays it: from beat `pos`, `sus` beats long;
        `tempo` the file's (0: the clock's); `stretch`: the whole file over
        `sus` beats, its pitch kept (Renardo's `stretch`); `back`: backwards
        (`rate=-1`), from `pos + sus` down to `pos`. `on_start(at)`:
        when it is heard (Unix time), once known."""
        return None  # noqa: RET501 - like play_sample: a backend may not have it

    def find_sample(self, name: str, on_done: Callable[[str], None]) -> None:
        """The file `loop(name)` plays, "" if none, through post()."""
        self.post("call", {"fn": on_done, "arg": ""})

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

    def mixer_columns(self, columns: list[str], members: dict | None = None) -> None:
        """The launcher's columns ("" for none), the strips of the mixer view;
        `members` as for `launcher`. The `mixer` event shows them."""
        return

    def mixer_levels(self, levels: dict[str, tuple[float, float]]) -> None:
        """The faders and pans of a set's mix: {player or group: (0 … 1, -1 … 1)}."""
        return

    def keyboard_fx(self, fx: str) -> None:
        """Live effects for the keyboard, as code ("lpf=800, room=0.4"; "": none)."""
        return

    def device_steps(self, launcher: str, mixer: str) -> None:
        """What the devices' arrows (launcher) and bank buttons (mixer) move:
        "page" or "column"."""
        return

    def instrument_page(self, player: str, values: dict, mode: str = "player",
                        page: int = 0) -> None:  # fmt: skip
        """What the devices' controls stand for now (soft takeover): {"fader":
        [8 units or None], "knob": [...]}, slot 1 first; `mode` "player"
        (the player view, slot 1 the strip) or "controls" (the fixed controls);
        `page` the page shown (another one: taken over afresh)."""
        return

    def master_source(self, code: str) -> None:
        """The control that moves the master, as live code names it ("" none)."""
        return

    def mixer_input(self, strip: int, kind: str, value: float | None = None) -> None:
        """Strip `strip` (1-based) of the mixer view: "vol" 0 … 1, "pan" -1 … 1,
        "S" stop / start now, "R" at the bar."""
        return

    def launcher(
        self,
        columns: list[str],
        lights: list[list],
        device: str | None = None,
        members: dict | None = None,
        buttons: dict | None = None,
        dim: str | None = None,
    ) -> None:
        """The launcher grid for a controller that shows it (an APC mini): the
        player of each column (its fader follows) and the pads' lights, each
        [column, row, state, colour]; `members` the players of group columns;
        `buttons` what its stop and scene buttons light ({"tracks", "scenes"});
        `dim` how bright a waiting clip is ("dark", "dim", "medium", "bright").
        Presses come back as `launch` events."""
        return

    # OSC stream (capabilities.osc_stream): `osc` events only while watched,
    # they are many.
    def watch_osc(self, on: bool) -> None:
        return

    def watch_levels(self, on: bool) -> None:
        """`levels` events ({player: [peak, rms]}, 0..1), while on: the meters."""
        return

    def watch_picture(self, kind: str, players: frozenset[str]) -> None:
        """Events of these players, of nobody else; none: no events. `kind`:
        "spectrum" ({player: [0..100 per band, the lowest first]}) or "scope"
        ({player: [-100..100, …]}, two periods of the sound now). "d1+d2" is
        the sum of these players; "level": the sums `levels` has too."""
        return

    # Keyboard (capabilities.keyboard): a key down / up, played at once, not
    # on the clock; its state comes back as `keyboard` events.
    def keyboard_note(self, note: int, velocity: int = 100, on: bool = True) -> None:
        return

    def keyboard_synth(self, synth: str) -> None:
        return

    def metronome(self, on: bool) -> None:
        """A click on every beat one hears, higher on the one, while on."""
        return

    def keyboard_hold(self, hold: bool) -> None:
        """True: a note lasts as long as its key; False: the synth's own length."""
        return

    def midi_monitor(self, on: bool) -> None:
        """While on, every MIDI input says what it sends: `midi_heard`
        events ({port, name, text}), for the settings page *devices*."""
        return

    def keyboard_arp(
        self,
        settings: dict[str, Any] | None = None,
        sources: dict[str, str] | None = None,
        handover: str = "",
        on_done: Callable[[dict], None] | None = None,
    ) -> None:
        """The keyboard's arpeggiator: `settings` (on, pattern, rate,
        octaves, gate, swing, velocity, latch), `sources` ("rate" / "gate" ->
        a control as code, "" lets go), `handover`: the player just started
        that plays the arpeggio from its first beat on. `on_done` gets the
        answer ({"beat"} for a handover; {} when it failed). Its state comes
        with the `keyboard` events, as `arp`."""
        if on_done is not None:
            on_done({})

    def record(self, path: str, on_done: Callable[[dict], None] | None = None) -> None:
        """Record what is heard into `path` (a WAV); "" stops. `on_done` gets
        {"ok", "time" (wall clock when it started or stopped), "error"} in the
        GUI thread."""
        if on_done is not None:
            on_done({"ok": False, "error": "no recording here"})

    def bounce(
        self, action: str, on_done: Callable[[dict], None] | None = None, **how: Any
    ) -> None:
        """The bounce window: "plan" (`players`, `dur`, `filename`, `path`;
        `on_done` gets which play, `fits`, `hint`, `target`, `exists`),
        "start" (the same; `on_done` gets `path` or `error`) or "cancel".
        `bounce` events tell how it goes: waiting, done, silent, failed,
        cancelled. `on_done` runs in the GUI thread."""
        if on_done is not None:
            self.post("call", {"fn": on_done, "arg": {"error": "no bounce here"}})

    def loop_record(self, action: str = "start", **how: Any) -> None:
        """A take of the audio input: "start" (`bars`, 0: until "stop";
        `channel`, `stereo`, `click`, `offset` in ms), "stop" (at the next
        bar) or "cancel". `loop_record` events tell how it goes: armed,
        recording, last_bar (time to run its code), done, failed, cancelled."""
        return

    def loop_input(self, on: bool, channel: int = 1, stereo: bool = False, gain: float = 1.0,
                   monitor: bool = False, fx: str = "") -> None:  # fmt: skip
        """The looper's input on (its level comes as "@input" with the levels;
        `monitor`: heard, through the effects `fx` ("lpf=800, room=0.4") if
        given) or off."""
        return

    def keyboard_record(
        self, action: str, on_done: Callable[[dict], None] | None = None,
        click: str = "count-in", bars: int = 0, loop: bool = False,
    ) -> None:  # fmt: skip
        """ "start" (from the next bar; `click` on each beat before it; with
        `bars` it stops by itself after them), "stop" or "cancel". After "stop",
        `on_done` gets {"notes": [{beat, note, velocity, length}], "bars",
        "beats_per_bar"} in the GUI thread; {} if nothing was recording."""
        return
