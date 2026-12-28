"""Bouncing players into samples (stdlib only).

`bounce(p1, dur=4, filename="beat.wav", path="x")` records what p1 plays for
`dur` beats, from the bar after next, into a WAV file of exactly that length.
The audience hears everything as before: every note of a bounced player gets
one more synth in its group, after Renardo's `makeSound`, that copies the
note's private bus onto a bus of our own (the top pair of Renardo's range,
taken away from it). A recording synth at the tail of the root group writes
that bus into a buffer of exactly the right number of frames (`RecordBuf`,
no loop) and frees itself; then the server writes the buffer to the file.

Where the file goes (`path`) is relative to the JamCoder sample pack, the
folder `samples` next to the recordings (JamCoder/samples in the music folder):

- a single character of a play string ("x", "X", "-"): the folder Renardo
  would use for it, below the pack (x/lower, x/upper, _/hyphen).
  `play("x", spack=1)` then finds it: the pack is sample pack 1.

Sample packs (`spack`): Renardo passes a player's `spack` down to
`getBufferFromSymbol` but does not use it (0.9.13, and 1.0.0a22 on GitHub,
2026-12). Its layout is there: packs are folders `<n>_<name>` in its samples
folder, `n` the number (`0_foxdot_default`). We finish it: `spack=0` is
Renardo's own way, untouched; another number plays from that pack, the
JamCoder pack being 1 (or the next number Renardo's folder leaves free). A
character a pack has no files for falls back to Renardo's, as Renardo's
newer code looks through its packs.
- anything else: a folder below the pack ("loops" -> pack/loops), which
  `loop("loops/name")` finds; an absolute path stays as it is.
"""

from __future__ import annotations

import math
import os
import re
import socket
import struct
import threading
import time
from collections.abc import Callable, Iterable
from fractions import Fraction
from pathlib import Path
from typing import Any

from . import userdirs
from .oscmsg import message, parse

TAP = "jamcoder_tap"
RECORD = "jamcoder_recorder"  # records only with run 1: a probe of it writes nothing
RECORD_NODE = 1_999_997  # next to synthcheck.PROBE_NODE
NTP_OFFSET = 2_208_988_800  # seconds from 1900 (OSC time) to 1970 (Unix time)
EXTENSIONS = ("wav", "wave", "aif", "aiff", "flac")  # Renardo's BufferManager._ext
OWN_PACK = 1  # the JamCoder pack's spack, unless Renardo has a pack 1
PACKS_FRESH = 2.0  # seconds the list of packs is kept before it is read again

SCD = f"""(
SynthDef(\\{TAP}, {{ |bus = 0, out = 0|
    Out.ar(out, In.ar(bus, 2));
}}).add;
SynthDef(\\{RECORD}, {{ |in = 0, buf = 0, run = 0|
    RecordBuf.ar(In.ar(in, 2), buf, run: run, loop: 0, doneAction: 2);
}}).add;
)
"""


# --- where samples go -------------------------------------------------------------


def pack_root(environ: dict[str, str] | None = None, home: Path | None = None) -> Path:
    """JAMCODER_SAMPLES, else `samples` in the recordings folder."""
    environ = os.environ if environ is None else environ
    if environ.get("JAMCODER_SAMPLES"):
        return Path(environ["JAMCODER_SAMPLES"]).expanduser()
    return userdirs.jamcoder_folder(environ, home) / "samples"


def pack_folders(renardo: Path | None, own: Path) -> tuple[dict[int, Path], int]:
    """{spack: pack folder} of the packs besides Renardo's pack 0, and the
    JamCoder pack's number: Renardo's folders `<n>_<name>` (as its
    SamplePackLibrary reads them), the JamCoder pack as OWN_PACK or, if that
    number is taken, the next free one."""
    import re

    packs: dict[int, Path] = {}
    try:
        for folder in sorted(renardo.iterdir()) if renardo is not None else []:
            found = re.match(r"(\d+)_", folder.name)
            if found and folder.is_dir():
                packs.setdefault(int(found.group(1)), folder)
    except OSError:
        pass
    packs.pop(0, None)  # Renardo's own: its own way
    number = OWN_PACK
    while number in packs:
        number += 1
    packs[number] = own
    return packs, number


def renardo_samples() -> Path | None:
    """Renardo's samples folder, the one its packs `<n>_<name>` lie in."""
    try:
        from renardo_gatherer.config_dir import SAMPLES_DIR_PATH

        return Path(SAMPLES_DIR_PATH)
    except Exception:
        return None


def symbol_folder(char: str, root: Path, nonalpha: dict[str, str]) -> Path | None:
    """The folder of a play-string character below `root`, as Renardo lays
    out its own pack (renardo_gatherer.collections.sample_path_from_symbol)."""
    if len(char) != 1:
        return None
    if char.isalpha():
        return root / char.lower() / ("upper" if char.isupper() else "lower")
    if char in nonalpha:
        return root / "_" / nonalpha[char]
    return None


def folder_for(path: str | None, root: Path, nonalpha: dict[str, str]) -> Path:
    """Where a bounce with `path` goes (see the module's text)."""
    if not path:
        return root
    folder = symbol_folder(path, root, nonalpha)
    if folder is not None:
        return folder
    given = Path(path).expanduser()
    return given if given.is_absolute() else root / given


def file_name(filename: str | None, names: Iterable[str], now: float | None = None) -> str:
    """The name given (".wav" added if it has none), else the players and the time."""
    if filename:
        name = os.path.basename(str(filename))
        return name if os.path.splitext(name)[1] else name + ".wav"
    stamp = time.strftime("%H%M%S", time.localtime(now))
    return "-".join([*names, stamp]) + ".wav"


def sound_files(folder: Path | None) -> list[str]:
    """The samples of a folder in Renardo's order (`_getFileInDir`)."""
    if folder is None:
        return []
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return []
    return [
        os.path.join(str(folder), name)
        for name in names
        if os.path.splitext(name)[1].lower()[1:] in EXTENSIONS
        and "Placeholder" not in os.path.splitext(name)[0]
    ]


# --- timing -------------------------------------------------------------------------


def frames_for(beats: float, bpm: float, rate: float) -> int:
    """Frames of `beats` at `bpm`: the sample's exact length."""
    return max(1, round(float(beats) * 60.0 / float(bpm) * float(rate)))


def bundle(at: float, *messages: bytes) -> bytes:
    """An OSC bundle to run at Unix time `at` (seconds)."""
    seconds = at + NTP_OFFSET
    whole = int(seconds)
    fraction = int((seconds - whole) * (1 << 32)) & 0xFFFFFFFF
    out = b"#bundle\0" + struct.pack(">II", whole, fraction)
    for part in messages:
        out += struct.pack(">i", len(part)) + part
    return out


EXIT = "jamcoder_makesound_live"  # audio_in.py's makeSound for `audioin`
CUE_EXIT = "jamcoder_makesound_cue"  # cue.py's: a cued player, or a hidden copy nobody hears
EXITS = ("makeSound", EXIT, CUE_EXIT)  # a note's last synth, whose `bus` the tap reads


def tap_args(values: list[list[Any]], out: int) -> list[Any] | None:
    """For the messages of a note's bundle (each a list: address, then its
    arguments): the `/s_new` of the tap, at the tail of the note's group."""
    if not values or values[0][:1] != ["/g_new"] or len(values[0]) < 2:
        return None
    group = values[0][1]
    for parts in reversed(values):
        if parts[:1] == ["/s_new"] and len(parts) > 1 and parts[1] in EXITS and "bus" in parts:
            bus = parts[parts.index("bus") + 1]
            return [TAP, -1, 1, group, "bus", bus, "out", out]
    return None


# --- the server ----------------------------------------------------------------------


class Server:
    """What a bounce asks scsynth: its own socket, so answers come back to it."""

    def __init__(self, host: str, port: int) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.connect((host, int(port)))

    def send(self, data: bytes) -> None:
        self.sock.send(data)

    def ask(self, data: bytes, wanted: Callable[[str, list[Any]], bool], wait: float) -> list:
        """Send, then the first answer `wanted` takes, or [] after `wait` seconds."""
        self.send(data)
        deadline = time.monotonic() + wait
        while (left := deadline - time.monotonic()) > 0:
            self.sock.settimeout(left)
            try:
                data = self.sock.recv(65536)
            except OSError:
                return []
            parsed = parse(data) or (_status(data), [])
            if parsed[0] and wanted(*parsed):
                return [parsed[0], *parsed[1]]
        return []

    def sample_rate(self) -> float | None:
        answer = self.ask(message("/status"), lambda a, _: a.startswith("/status.reply"), 1.0)
        return float(answer[0].split(" ", 1)[1]) if answer else None

    def synced(self, wait: float = 2.0) -> bool:
        return bool(self.ask(message("/sync", 7041), lambda a, args: a == "/synced", wait))

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


def _about(command: str) -> Callable[[str, list[Any]], bool]:
    """The server's answer to `command`: its /done or /fail, not another's."""
    return lambda address, args: address in ("/done", "/fail") and args[:1] == [command]


def _status(data: bytes) -> str:
    """A `/status.reply` as "/status.reply <nominal sample rate>", else ""."""
    if not data.startswith(b"/status.reply\0"):
        return ""
    tags = ",iiiiiffdd"
    pos = 16 + (len(tags) + 4 - len(tags) % 4)
    try:
        if data[16 : 16 + len(tags)] != tags.encode():
            return ""
        rate = struct.unpack_from(">d", data, pos + 28)[0]
    except struct.error:
        return ""
    return f"/status.reply {rate}"


# --- does the pattern fit into dur? --------------------------------------------------

MAX_EVENTS = 4096  # longer cycles are not worth a hint


def _fraction(value: Any) -> Fraction | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, Fraction)):
        return None
    return Fraction(value).limit_denominator(960)


def lcm_beats(*values: Fraction) -> Fraction:
    """The least common multiple of lengths in beats (fractions)."""
    out = values[0]
    for value in values[1:]:
        out = Fraction(
            math.lcm(out.numerator * value.denominator, value.numerator * out.denominator),
            out.denominator * value.denominator,
        )
    return out


def _is_var(value: Any) -> bool:
    return hasattr(value, "values") and hasattr(value, "dur") and not hasattr(value, "data")


def _is_random(value: Any) -> bool:
    return hasattr(value, "func") and hasattr(value, "cache")  # a GeneratorPattern


def _cycle_of_var(var: Any) -> Fraction | None:
    """How long a var() takes to come round, in beats."""
    try:
        steps = math.lcm(len(var.values), len(var.dur))
    except TypeError:
        return None
    if steps > MAX_EVENTS:
        return None
    total = Fraction(0)
    for i in range(steps):
        beat = _fraction(var.dur[i])
        if beat is None:
            return None
        total += beat
    return total or None


def _scan(value: Any, vars_: list, depth: int = 0) -> bool:
    """Collect the var()s in a value; False if it is random (no cycle)."""
    if depth > 6:
        return True
    if _is_random(value):
        return False
    if _is_var(value):
        vars_.append(value)
        inner = getattr(value.values, "data", value.values)  # never iterate a pattern:
        inner = inner if isinstance(inner, (list, tuple)) else []  # it may cycle for ever
        return all(_scan(v, vars_, depth + 1) for v in inner)
    data = getattr(value, "data", None)
    if isinstance(data, (list, tuple)):
        return all(_scan(item, vars_, depth + 1) for item in data)
    return True


def player_cycle(attrs: dict[str, Any]) -> Fraction | None:
    """After how many beats a player's attributes all come round again:
    the events of the longest pattern combination, their durations added
    up, and every var() inside. None if it cannot be said (random
    patterns, a dur that changes in time, a very long cycle)."""
    count, vars_ = 1, []
    for value in attrs.values():
        if not _scan(value, vars_):
            return None
        if hasattr(value, "data") and not _is_var(value):
            try:
                count = math.lcm(count, max(1, len(value)))
            except TypeError:
                return None
    if count > MAX_EVENTS:
        return None
    dur = attrs.get("dur", 1)
    total = Fraction(0)
    for i in range(count):
        try:
            step = dur[i] if hasattr(dur, "data") else dur
        except (TypeError, IndexError):
            return None
        beat = _fraction(step)
        if beat is None or beat <= 0:
            return None
        total += beat
    cycles = [total]
    for var in vars_:
        cycle = _cycle_of_var(var)
        if cycle is None:
            return None
        cycles.append(cycle)
    return lcm_beats(*cycles)


def _beats(value: Fraction) -> str:
    return f"{float(value):g}" if value.denominator in (1, 2, 4, 5, 8) else str(value)


def cycle_hint(names: str, cycle: Fraction | None, dur: float, bar: float) -> str:
    """A word in the log when what is bounced does not come round in `dur`
    beats: the loop would jump at its seam."""
    beats = _fraction(dur)
    if cycle is None or beats is None or (beats / cycle).denominator == 1:
        return ""
    with_bar = lcm_beats(cycle, _fraction(bar) or Fraction(4))
    text = f"bounce: {names} repeats every {_beats(cycle)} beats, not in {_beats(beats)}"
    if cycle > 64:
        return text + ": the loop will jump at its seam"
    whole = lcm_beats(cycle, Fraction(1))  # in whole beats
    text += f": dur={_beats(whole)} loops seamlessly"
    if with_bar != whole and with_bar <= 64:
        text += f", dur={_beats(with_bar)} with the bar too"
    return text


SUGGEST_MAX = 256  # beats: a longer length is not suggested


def fitting_dur(cycle: Fraction | None, bar: float, at_least: float = 0,
                longest: Fraction | None = None) -> float | None:  # fmt: skip
    """The bounce window's suggestion: the fewest whole bars (at least
    `at_least` beats) in which the players come round together (`cycle`);
    if that is more than SUGGEST_MAX beats or not known, those in which the
    longest of them (`longest`) comes round; None if neither fits."""
    for beats_of in (cycle, longest):
        if beats_of is None:
            continue
        whole = lcm_beats(beats_of, _fraction(bar) or Fraction(4))
        if whole > SUGGEST_MAX:
            continue
        beats = whole
        while beats < at_least and beats + whole <= SUGGEST_MAX:
            beats += whole
        return float(beats)
    return None


# --- in Renardo ------------------------------------------------------------------------

LOAD_SECONDS = 5.0  # sclang compiles the defs, then the server has them
LOAD_POLL_SECONDS = 0.2
AFTER_SECONDS = 0.2  # after the last frame, before the buffer is written


COPY = "_jcb_"  # a hidden copy's name before its player's: hidden from the IDE


def copy_line(code: str, name: str, copy: str) -> str | None:
    """`p1 >> pluck(…)` as `_jcb_p1 >> pluck(…)`; None if the code does not
    start with the player's `>>`."""
    found = re.match(rf"(\s*){re.escape(name)}(\s*>>)", code)
    if found is None:
        return None
    return code[: found.start()] + found.group(1) + copy + code[found.end(1) + len(name) :]


def players_in(items: Iterable[Any]) -> list[Any]:
    """Players, also out of Groups (`.players`) and lists."""
    out: list[Any] = []
    for item in items:
        inner = getattr(item, "players", None)
        if isinstance(item, (list, tuple)) or isinstance(inner, list):
            out.extend(p for p in players_in(item if inner is None else inner) if p not in out)
        elif item not in out:
            out.append(item)
    return out


ALIGN_MAX_BEATS = 32  # a longer pattern cycle is not waited for


def start_beat(
    earliest: float, beats: float, bar: float | None = None, cycle: Fraction | None = None
) -> float:
    """The first beat from `earliest` on that `beats` divides: Renardo counts
    a player's events from beat 0, so `loop(name, dur=beats)` starts its file
    on those beats, and the recording lines up with what it was taken from.
    With `bar`, also the first beat of a bar; with the players' `cycle`, also
    where their patterns begin, unless that takes more than ALIGN_MAX_BEATS."""
    step = _fraction(beats) or Fraction(1)
    if bar is not None and (whole_bar := _fraction(bar)):
        step = lcm_beats(step, whole_bar)
    if cycle is not None and (longer := lcm_beats(step, cycle)) <= ALIGN_MAX_BEATS:
        step = longer
    first = _fraction(earliest) or Fraction(0)
    return float(math.ceil(first / step) * step)


class Bouncer:
    """`bounce()` in live code. Hooks Renardo once (`install`): a note of a
    player being bounced gets the tap synth; a play-string character finds
    the pack's samples after Renardo's own."""

    def __init__(
        self,
        namespace: dict[str, Any],
        log: Callable[[str, str], None],
        cache: Path,
        root: Path | None = None,
        report: Callable[[BaseException], None] = lambda exc: None,
        emit: Callable[..., None] | None = None,
    ) -> None:
        self.namespace, self.log, self.cache, self.report = namespace, log, cache, report
        self.emit = emit  # `bounce` events for the IDE's bounce window
        self._cancel = threading.Event()
        # players that were not playing, started for a bounce where nobody hears
        # them (runtime.install_bounce gives the two ways): code runs as from
        # the IDE; silence(names, bus) sends their notes to that bus, or back
        self.run_code: Callable[[str], Any] | None = None
        self.silence: Callable[[list[str], int | None], bool] | None = None
        self.silent_bus: int | None = None
        self.started: list[Any] = []  # hidden copies playing for the bounce under way
        self.labels: dict[int, str] = {}  # id() of a copy -> the name of its player
        self.root = pack_root() if root is None else root
        self.tapping: set[int] = set()  # id() of the players being bounced
        self.busy = False
        self.bus: int | None = None
        self._making = threading.local()  # a bounced player's note is made in this thread
        self.taps = 0  # notes tapped in this bounce: none, and no file is written
        self.nonalpha: dict[str, str] = {}
        self._packs: tuple[dict[int, Path], int] | None = None
        self._packs_at = 0.0
        self._hinted: set[tuple[str, int]] = set()  # old sample numbers checked

    @property
    def server(self) -> Any:
        return self.namespace["Clock"].server

    def install(self, load: bool = True) -> None:
        """`load`: give the server the defs now (else at the first bounce)."""
        try:
            from renardo_gatherer.collections import nonalpha

            self.nonalpha = dict(nonalpha)
        except Exception as exc:
            self.report(exc)
        self._hook_notes()
        self._hook_samples()
        if load:  # early, and sclang may still drop it: each bounce asks the server again
            self.load_defs()

    def load_defs(self) -> None:
        path = self.cache / "jamcoder_bounce.scd"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(SCD, encoding="utf-8")
        self.server.loadSynthDef(str(path))

    def defs_ready(self, probe: Any, sleep: Callable[[float], None] = time.sleep) -> bool | None:
        """The server has both defs; loads them if not and waits a little.
        None: no server answers at all."""
        from . import synthcheck

        # only the recorder is asked about: the meters load a tap of their
        # own, so a tap on the server says nothing about it. One file holds
        # both; a probe starts the recorder with run 0, which writes nothing.
        names = (RECORD,)
        lost = synthcheck.missing(probe, names)
        if lost == []:
            return True
        if lost is None:
            return None
        self.load_defs()
        waited = 0.0
        while waited < LOAD_SECONDS:
            sleep(LOAD_POLL_SECONDS)
            waited += LOAD_POLL_SECONDS
            if synthcheck.missing(probe, names) == []:
                return True
        return False

    def _hook_notes(self) -> None:
        player_class, server = self.namespace["Player"], self.server
        push, make = player_class.push_osc_to_server, server.get_bundle

        def push_osc_to_server(player, *args, **kwargs):
            if id(player) not in self.tapping:
                return push(player, *args, **kwargs)
            self._making.marked = True
            try:
                return push(player, *args, **kwargs)
            finally:
                self._making.marked = False

        def get_bundle(*args, **kwargs):
            result = make(*args, **kwargs)
            if getattr(self._making, "marked", False) and self.bus is not None:
                try:
                    self._add_tap(result)
                except Exception as exc:  # the note sounds anyway
                    self.report(exc)
            return result

        player_class.push_osc_to_server = push_osc_to_server
        server.get_bundle = get_bundle

    def _add_tap(self, note: Any) -> None:
        from renardo_lib.OSC3 import OSCMessage

        values = [[str(m.address), *m.values()] for m in note.values() if hasattr(m, "address")]
        args = tap_args(values, self.bus)
        if os.environ.get("JC_DEBUG_TAP") and self.taps < 2:
            print("DBGTAP", values, args, flush=True)
        if args is not None:
            self.taps += 1
            tap = OSCMessage("/s_new")
            tap.append(args)
            note.append(tap)

    def _hook_samples(self) -> None:
        samples = self.namespace["Samples"]
        original = samples.getBufferFromSymbol

        def getBufferFromSymbol(symbol, spack=0, index=0):  # noqa: N802 - Renardo's name
            try:
                path = self.pack_file(str(symbol), spack, int(index))
                if path is not None:
                    return samples._allocateAndLoad(path)
            except Exception as exc:
                self.report(exc)
            return original(symbol, spack, index)

        samples.getBufferFromSymbol = getBufferFromSymbol
        try:
            if os.path.abspath(self.root) not in samples._paths:
                samples.addAPath(str(self.root))  # loop("loops/name") finds the pack
        except Exception as exc:
            self.report(exc)

    def packs(self) -> tuple[dict[int, Path], int]:
        """{spack: folder} besides pack 0, and the JamCoder pack's number;
        read again after PACKS_FRESH seconds (a pack may be added live)."""
        now = time.monotonic()
        if self._packs is None or now - self._packs_at > PACKS_FRESH:
            self._packs, self._packs_at = pack_folders(renardo_samples(), self.root), now
        return self._packs

    def pack_file(self, char: str, spack: Any, index: int) -> str | None:
        """The file `play(char, spack=…, sample=index)` plays, or None for
        Renardo's own way (pack 0, or a pack without this character)."""
        number = int(spack or 0)
        if number == 0:
            self._hint_old_number(char, index)
            return None
        packs, _ = self.packs()
        files = (
            sound_files(symbol_folder(char, packs[number], self.nonalpha))
            if number in packs
            else []
        )
        return files[index % len(files)] if files else None

    def _hint_old_number(self, char: str, index: int) -> None:
        """Before sample packs, the JamCoder pack's files counted on after
        Renardo's: an old set's `sample=n` past Renardo's files now wraps
        round to Renardo's. Said once per character and number."""
        if index < 1 or (char, index) in self._hinted:
            return
        self._hinted.add((char, index))
        packs, own = self.packs()
        ours = sound_files(symbol_folder(char, packs[own], self.nonalpha))
        theirs = len(self.renardo_files(char))
        if ours and index >= theirs:
            self.log(
                f"{char}: sample={index} is past Renardo's {theirs} files; "
                f"yours are spack={own}, sample=0 and on",
                "normal",
            )

    def renardo_files(self, char: str) -> list[str]:
        from renardo_lib.SynthDefManagement.BufferManagement import sample_path_from_symbol

        folder = sample_path_from_symbol(char)
        return sound_files(Path(folder) if folder is not None else None)

    def files(self, char: str) -> list[tuple[int, str]]:
        """All samples of a character: (spack, path), Renardo's first, then
        each pack's, in the order `sample=n` counts them in its pack."""
        packs, _ = self.packs()
        out = [(0, path) for path in self.renardo_files(char)]
        for number in sorted(packs):
            folder = symbol_folder(char, packs[number], self.nonalpha)
            out += [(number, path) for path in sound_files(folder)]
        return out

    # --- the IDE's bounce window ---

    def _tell(self, state: str, **fields: Any) -> None:
        """A `bounce` event: waiting (from `start`, `beats` long), done (`path`),
        silent, failed (`reason`) or cancelled."""
        if self.emit is None:
            return
        try:
            self.emit("bounce", state=state, **fields)
        except Exception as exc:
            self.report(exc)

    def _players_named(self, names: Iterable[str]) -> list[Any]:
        found = []
        for name in names:
            player = self.namespace.get(str(name))
            if player is None or not hasattr(player, "isplaying"):
                raise ValueError(f"bounce: no player {name}")
            found.append(player)
        return found

    def plan(self, names: list[str], dur: float = 0, filename: str | None = None,
             path: str | None = None) -> dict[str, Any]:  # fmt: skip
        """What the window shows before a bounce: which of `names` play, a
        `dur` in which they come round, where the file goes and if one is there."""
        players = []
        playing = []
        for name in names:
            player = self.namespace.get(str(name))
            on = bool(player is not None and getattr(player, "isplaying", False))
            players.append({"name": str(name), "playing": on})
            if on:
                playing.append(player)
        bar = 4.0
        cycle = longest = None
        try:
            bar = float(self.namespace["Clock"].bar_length())
            # a stopped one counts with what it played last (it plays that unheard)
            known = [self.namespace.get(str(n)) for n in names]
            played = [p for p in known if getattr(p, "synthdef", "") is not None]  # None: never
            attrs = [dict(getattr(p, "attr", {}) or {}) for p in played if p is not None]
            cycles = [player_cycle(a) for a in attrs if a]
            if cycles and all(c is not None for c in cycles):
                cycle = lcm_beats(*cycles)
            longest = max((c for c in cycles if c is not None), default=None)
        except Exception as exc:  # only a suggestion
            self.report(exc)
        on_names = [p["name"] for p in players if p["playing"]] or [str(n) for n in names]
        target = folder_for(path, self.root, self.nonalpha) / file_name(
            filename or "-".join(on_names) or "bounce", on_names
        )
        hint = cycle_hint(", ".join(on_names), cycle, float(dur), bar) if dur else ""
        return {
            "players": players,
            "bar": bar,
            "cycle": float(cycle) if cycle is not None else None,
            "fits": fitting_dur(cycle, bar, bar, longest),
            "hint": hint.removeprefix("bounce: "),
            "target": str(target),
            "exists": target.is_file(),
            "busy": self.busy,
        }

    def start(self, names: list[str], dur: float, filename: str | None = None,
              path: str | None = None, code: dict[str, str] | None = None,
              copy: bool = False) -> str:  # fmt: skip
        """The bounce window's *bounce*: as `bounce(…)` in code, by name. A
        player that does not play but has its line in `code` is bounced from
        a hidden copy (COPY + its name) that plays that line where nobody
        hears it and stops after the bounce: the player itself, the hall and
        everything that plays stay as they are. With `copy`, every player is
        (its line as written, not as it sounds now)."""
        if self.busy:
            raise RuntimeError("bounce: one at a time")
        players = self._players_named(names)
        stopped = [p for p in players if copy or getattr(p, "isplaying", True) is False]
        if stopped:
            copies = self._start_copies(stopped, code or {})
            players = [copies.get(id(p), p) for p in players]
        try:
            return self(*players, dur=dur, filename=filename, path=path)
        except Exception:
            self._stop_started()
            raise

    def _start_copies(self, players: list[Any], code: dict[str, str]) -> dict[int, Any]:
        """{id(player): its hidden copy, playing its line unheard}."""
        names = [str(getattr(p, "id", "")) for p in players]
        without = [n for n in names if not code.get(n)]
        if without:
            raise ValueError(f"bounce: {', '.join(without)} not playing")
        if self.run_code is None or self.silence is None:
            raise RuntimeError("bounce: cannot play stopped players unheard here")
        if self.silent_bus is None:  # a pair nobody reads, below the tap's
            server = self.server
            if self.bus is None:
                server.max_busses -= 2
                self.bus = int(server.max_busses)
            server.max_busses -= 2
            self.silent_bus = int(server.max_busses)
        hidden = [COPY + n for n in names]
        if not self.silence(hidden, self.silent_bus):
            raise RuntimeError("bounce: the engine's synths are not ready, try again")
        copies: dict[int, Any] = {}
        for player, name, copy in zip(players, names, hidden, strict=True):
            line = copy_line(code[name], name, copy)
            if line is None:
                self.silence(hidden, None)
                raise ValueError(f"bounce: {name}: its line does not start it")
            found = self.namespace.get(copy)
            if found is None:
                found = self.namespace[copy] = self.namespace["Player"](copy)
            self.started.append(found)
            self.labels[id(found)] = name
            error = self.run_code(line)
            if error:
                self._stop_started()
                message = error.get("message") if isinstance(error, dict) else error
                raise ValueError(f"bounce: {name}: {message}")
            copies[id(player)] = found
        self.log(f"bounce: {', '.join(names)} play unheard for the bounce", "normal")
        return copies

    def _stop_started(self) -> None:
        """The hidden copies stop and go back to being heard (for next time)."""
        started, self.started = self.started, []
        for player in started:
            try:
                player.stop()
            except Exception as exc:
                self.report(exc)
            self.labels.pop(id(player), None)
        if started and self.silence is not None:
            self.silence([str(getattr(p, "id", "")) for p in started], None)

    def cancel(self) -> bool:
        """Stop the bounce under way: no file is written."""
        if not self.busy:
            return False
        self._cancel.set()
        return True

    def _wait(self, until: float) -> bool:
        """Sleep until the time `until`; False if the bounce was cancelled."""
        return not self._cancel.wait(max(0.0, until - time.time()))

    # --- bounce() ---

    def __call__(self, *players: Any, dur: float = 4, filename: str | None = None,
                 path: str | None = None) -> str:  # fmt: skip
        targets = players_in(players)
        if not targets:
            raise ValueError("bounce: which players?")
        if self.busy:
            raise RuntimeError("bounce: one at a time")
        if not float(dur) > 0:
            raise ValueError("bounce: dur in beats, more than 0")
        names = [self.labels.get(id(p)) or str(getattr(p, "id", None) or "player")
                 for p in targets]  # fmt: skip
        pairs = zip(targets, names, strict=True)
        stopped = [name for p, name in pairs if getattr(p, "isplaying", True) is False]
        if stopped:  # it would be silence, written over a good file
            raise ValueError(f"bounce: {', '.join(stopped)} not playing")
        target = folder_for(path, self.root, self.nonalpha) / file_name(filename, names)
        server = self.server
        if self.bus is None:  # the top pair of Renardo's buses is ours from now on
            server.max_busses -= 2
            self.bus = int(server.max_busses)
        cycle = self._cycle_hint(targets, ", ".join(names), float(dur))
        self.busy = True
        self._cancel.clear()
        args = (float(dur), targets, target, ", ".join(names), cycle)
        import threading

        threading.Thread(target=self._run, args=args, name="caw-agent-bounce", daemon=True).start()
        return str(target)

    def _cycle_hint(self, targets: list[Any], names: str, beats: float) -> Fraction | None:
        """Logs a hint if the players do not come round in `beats`; returns
        their common cycle, None if it cannot be said."""
        try:
            cycles = [player_cycle(dict(getattr(p, "attr", {}) or {})) for p in targets]
            known = [c for c in cycles if c is not None]
            if len(known) == len(cycles) and known:
                cycle = lcm_beats(*known)
                bar = float(self.namespace["Clock"].bar_length())
                hint = cycle_hint(names, cycle, beats, bar)
                if hint:
                    self.log(hint, "normal")
                return cycle
        except Exception as exc:  # only a hint: the bounce goes on
            self.report(exc)
        return None

    def _start(
        self, targets: list[Any], names: str, beats: float, cycle: Fraction | None = None
    ) -> tuple[float, float]:
        """Tap the players from a bar later than the next (tails of the bar
        before are in), on the first beat of a bar that `beats` divides and,
        if it is known, where the patterns begin; returns the bpm and the
        start as OSC time."""
        clock = self.namespace["Clock"]
        bpm = clock.get_bpm()
        bar = float(clock.bar_length())
        start = start_beat(clock.next_bar() + bar, beats, bar, cycle)
        at = clock.osc_message_time() - clock.beat_dur(clock.now() - start)
        self.taps = 0
        self.tapping = {id(p) for p in targets}
        self.log(f"bounce: {names}, {beats:g} beats from beat {start:g}", "normal")
        self._tell("waiting", start=start, beats=beats, bpm=bpm, names=names)
        return bpm, at

    def _run(
        self, beats: float, targets: list[Any], target: Path, names: str,
        cycle: Fraction | None = None,
    ) -> None:  # fmt: skip
        from . import sclang_pipe, synthcheck

        server = self.server
        scsynth = Server(str(server.addr), int(server.port))
        samples = self.namespace["Samples"]
        buf = None
        probe = None
        try:
            sclang_pipe.QUIET_NAMES.add(TAP)  # its questions stay out of the log
            probe = synthcheck.Probe(str(server.addr), int(server.port))
            ready = self.defs_ready(probe)
            if ready is None:
                self._failed("SuperCollider does not answer: restart the engine")
                return
            if not ready:
                self._failed("its synths are not on the server, try again")
                return
            rate = scsynth.sample_rate()
            if rate is None:
                self._failed("SuperCollider does not answer")
                return
            bpm, at = self._start(targets, names, beats, cycle)
            frames = frames_for(beats, bpm, rate)
            buf = samples._getNextBufnum()
            samples._buffers[buf] = object()  # Renardo leaves it alone
            scsynth.send(message("/b_alloc", buf, frames, 2))
            if not scsynth.synced() or time.time() > at - 0.02:
                self._failed("too late for the bar, try again")
                return
            record = message(
                "/s_new", RECORD, RECORD_NODE, 1, 0, "in", self.bus, "buf", buf, "run", 1
            )
            scsynth.send(bundle(at, record))
            if not self._wait(at + frames / rate + AFTER_SECONDS):
                self._stop_recording(scsynth, at)
                self.log(f"bounce: {names} cancelled, {target.name} not written", "normal")
                self._tell("cancelled", path=str(target))
                return
            if self.taps == 0:  # silence: a file there stays as it is
                self.log(f"bounce: {names} played nothing, {target.name} not written", "normal")
                self._tell("silent", path=str(target))
                return
            target.parent.mkdir(parents=True, exist_ok=True)
            write = message("/b_write", buf, str(target), "wav", "int24", frames, 0, 0)
            answer = scsynth.ask(write, _about("/b_write"), 10.0)
            if answer[:2] != ["/done", "/b_write"] or not target.is_file():
                self._failed(f"not written ({' '.join(map(str, answer)) or 'no answer'})")
                return
            if str(target) in samples._fn_to_buf:  # played before: the new one from now on
                samples._allocateAndLoad(str(target), force=True)
            self.log(f"bounce: {names} -> {target} ({frames / rate:.3f} s)", "normal")
            self._tell("done", path=str(target), seconds=frames / rate)
        except Exception as exc:
            self._failed(f"failed: {exc!r}")
        finally:
            self.tapping = set()
            self._stop_started()
            if buf is not None:
                try:
                    scsynth.send(message("/b_free", buf))
                finally:
                    samples._buffers[buf] = None
            scsynth.close()
            if probe is not None:
                probe.close()
            self.busy = False

    def _failed(self, reason: str) -> None:
        self.log(f"bounce: {reason}", "normal")
        self._tell("failed", reason=reason)

    def _stop_recording(self, scsynth: Server, at: float) -> None:
        """Cancelled: the recording synth goes, also one still to come at `at`."""
        scsynth.send(message("/n_free", RECORD_NODE))
        if time.time() < at + 0.05:
            time.sleep(max(0.0, at + 0.05 - time.time()))
            scsynth.send(message("/n_free", RECORD_NODE))


# --- the browser's view ------------------------------------------------------------------

MAX_FOLDERS = 200  # folders listed at most (a huge sample folder must not stall the agent)
MAX_FILES = 500  # files of one folder at most


def loop_folders(roots: Iterable[tuple[Path, bool]], skip: Path | None = None) -> dict:
    """The folders `loop()` searches, each with its samples: key "name/" (the
    path below its root, or the root's own name), `own` (not Renardo's), and
    per file the `loop` name that plays it. The play-string folders of the
    pack (`skip`: single characters and `_`) are left out: they are listed
    under their characters."""
    out: dict[str, Any] = {}
    for root, own in roots:
        root = Path(root)
        if not root.is_dir():
            continue
        for folder, dirs, _ in os.walk(root):
            dirs.sort()
            here = Path(folder)
            if skip is not None and here == skip:
                dirs[:] = [d for d in dirs if len(d) > 1 and d != "_"]
            files = sound_files(here)[:MAX_FILES]
            if not files:
                continue
            below = here.relative_to(root).as_posix()
            key = (root.name if below == "." else below) + "/"
            while key in out:  # the same name in two roots
                key = "~" + key
            out[key] = {
                "description": str(here),
                "own": own,
                "folder": True,
                "files": [
                    {
                        "index": index,
                        "name": os.path.basename(path),
                        "path": path,
                        "own": own,
                        "loop": os.path.splitext(Path(path).relative_to(root).as_posix())[0],
                    }
                    for index, path in enumerate(files)
                ],
            }
            if len(out) >= MAX_FOLDERS:
                return out
    return out
