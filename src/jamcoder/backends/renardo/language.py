"""Renardo as a language: completion, hints, templates and the linter (no Tk).

Fed with what the runtime reports (synths, attributes, effects), so it also
knows the user's own SynthDefs. The FakeBackend uses it with built-in lists.
"""

from __future__ import annotations

import ast
import difflib
import json
import re
from pathlib import Path

from ... import chords, launcher, note_complete, sounds
from ...highlight import RENARDO_CALLS, RENARDO_NAMES
from ...language import (
    Completion,
    Expansion,
    Item,
    Language,
    PlayerCall,
    PlayerLine,
    Problem,
    SliderCall,
)
from ...library import synth_about, synth_summary
from ...recording import is_player_name

_DATA = Path(__file__).with_name("params.json")
# per synth: method, role, what it is like, how it is built, search words
# (sorted by hand from the synths' SuperCollider code)
_SYNTH_INFO = Path(__file__).with_name("synth_info.json")
# the parameters of JamCoder's own synths, as params.json has Renardo's; the
# manual's tables are made of it (scripts/make_synth_docs.py)
_SYNTH_PARAMS = Path(__file__).with_name("synth_params.json")
HELP_PRESETS = 12  # a synth's help lists at most this many of its presets

# Player keywords that every synth takes, most used first.
COMMON = ("dur", "amp", "oct", "sus", "pan", "delay", "blur", "amplify", "scale", "root")
# every player takes these, whatever its synth (renardo_lib/Players.py: keywords,
# envelope_keywords, base_attributes, alias)
PLAYER_KEYWORDS = frozenset(
    [
        "degree",
        "oct",
        "freq",
        "dur",
        "delay",
        "buf",
        "blur",
        "amplify",
        "scale",
        "bpm",
        "sample",
        "spack",
        "env",
        "atk",
        "decay",
        "rel",
        "legato",
        "curve",
        "gain",
        "sus",
        "fmod",
        "pan",
        "rate",
        "amp",
        "midinote",
        "channel",
        "pitch",
        "char",
        "root",
    ]
)
PLAYER_LETTERS = {"d": "drums", "b": "bass", "p": "pads", "l": "lead", "k": "keys"}
TEMPLATES = {
    "play": '("${1:x-o-}", dur=${2:1/2}, amp=${3:0.8}, sample=${4:0})',
    "pads": "(${1:[0, 2, 4]}, dur=${2:4}, oct=${3:5}, amp=${4:0.7}, lpf=${5:2000}, room=${6:0.3})",
    "bass": "(${1:[0, 0, 3, 4]}, dur=${2:1/2}, oct=${3:3}, amp=${4:0.8}, lpf=${5:1200})",
    "pluck": "(${1:[0, 2, 4, 7]}, dur=${2:1/2}, oct=${3:5}, amp=${4:0.7}, room=${5:0.2})",
    "MidiOut": "(${1:[0, 2, 4, 7]}, dur=${2:1/2}, oct=${3:5}, amp=${4:0.8}, channel=${5:0})",
}
NAME_HELP = {
    "MidiOut": "plays no sound: sends MIDI notes to a synth, a drum machine or a DAW "
    "(midi_out() says where) · amp is the velocity · channel from 0",
    "Clock": "the tempo clock. Clock.bpm = 120 · Clock.clear() stops everything",
    "Scale": "Scale.default = Scale.minor sets the scale for all players",
    "Root": "Root.default = 2 transposes everything (semitones or note name)",
    "var": "var([0, 3], 4): a value that changes every 4 beats",
    "linvar": "linvar([200, 4000], 16): glides between the values over 16 beats",
    "expvar": "expvar([200, 4000], 16): like linvar, with an exponential curve",
    "sinvar": "sinvar([0, 1], 8): swings between the values like a sine",
    "Pvar": "Pvar([P[0, 1], P[2, 3]], 8): switches between whole patterns",
    "PDur": "PDur(3, 8): euclidean rhythm, 3 hits spread over 8 steps",
    "PRand": "PRand(0, 7): a random number for every step",
    "PWhite": "PWhite(0, 1): random floats",
    "PEuclid": "PEuclid(3, 8): euclidean pattern of 1 and 0",
    "PStutter": "PStutter([0, 2], 2): repeats every value",
    "PShuf": "PShuf([0, 1, 2]): the values in random order",
    "PRange": "PRange(0, 8, 2): like range(), as a pattern",
    "PTri": "PTri(0, 8): up and down again",
    "PSine": "PSine(16): one sine cycle in 16 values",
    "PStep": "PStep(4, 1, 0): every 4th value is 1, else 0",
    "PSum": "PSum(3, 4): 3 durations that add up to 4",
    "Group": "Group(d1, d2): change several players at once",
    "Master": "Master(): all running players as one group",
    "nextBar": "nextBar(function): calls it at the start of the next bar",
    "play": 'play("x-o-"): sample player. Each character is a sample folder; '
    "[] plays faster, () alternates, {} picks at random",
    "P": "P[0, 1, 2]: a pattern; P(0, 2) is a chord",
    "rest": "rest(1): a pause of 1 beat in a dur pattern",
    "bounce": 'bounce(p1, dur=4, filename="loop.wav", path="x"): records players '
    "into a sample of exactly dur beats (inaudibly, from the bar after next)",
    "midi_out": "midi_out(amsynth=0, helm=[1, 2]): MidiOut's channel 0 to the MIDI output "
    'named like amsynth, 1 and 2 to Helm; midi_out("scarlett", …) the other channels too. '
    "Without: SuperCollider's own",
    "once": "once(p1): p1 plays its next event once, then stops (a sample plays out); "
    "once(p1, now=True): at once, not at the bar, and ends p1's last once sound (cut=False: not)",
    "after": 'after(bars=8, scene="verse"): in a block, after 8 bars the scene starts · '
    "times=4 instead of bars: after 4 runs of the block's longest player · player=d1: "
    "d1's block (in that scene, else its first) · neither scene nor player: the block "
    "stops · after(): no more",
}
BOUNCE_KEYWORDS = {
    "dur": "beats, the sample's exact length",
    "filename": 'the file, e.g. "loop.wav"',
    "path": '"x": play("x") finds it · "loops": loop("loops/…") · or an absolute folder',
}
LONELY_AFTER = "after: no player in this block, it never counts (alone only under a scene heading)"


def _lonely_afters(text: str, blocks) -> list[Problem]:
    """An `after` in a block without players counts nothing, unless the
    block is a scene's own after (under a `# [scene …]` heading)."""
    headings = [line for line, _name, _colour in launcher.scenes(text)]
    out = []
    for first, _source, tree in blocks:
        if tree is None or (headings and headings[0] <= first):
            continue
        nodes = list(ast.walk(tree))
        if any(isinstance(n, ast.BinOp) and isinstance(n.op, ast.RShift) for n in nodes):
            continue
        for node in nodes:
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "after":
                start = node.col_offset
                out.append(Problem(node.lineno + first - 1, start, start + 5, LONELY_AFTER))
    return out


# JamCoder's own calls: their keywords, and whether players come first
CALL_KEYWORDS = {
    "bounce": (BOUNCE_KEYWORDS, True),
    "after": (
        {
            "bars": "bars before the target starts: after(bars=8, …)",
            "times": "runs of the block's longest player instead of bars",
            "scene": '"verse": the scene that starts then',
            "player": "d1: its block starts (in that scene, else its first)",
        },
        False,
    ),
    "once": (
        {
            "now": "True: at once, not at the next bar",
            "cut": "False: its last once sound plays out",
        },
        True,
    ),
    "LivePlay": (
        {
            "synth": '"pluck": what the keys play',
            "port_name": "part of the MIDI input's name",
            "hold": "False: each note as long as the synth's own sus",
            "velocity": "how much the touch counts, 0 to 1",
            "transpose": "semitones up or down",
            "log": '"quiet", "normal", "verbose" or "debug"',
            "voice": "a player whose sound the keys take",
            "connect": "False: no MIDI input",
            "dock": "True: under the editor · False: a window of its own",
        },
        False,
    ),
}
# Clock. (renardo_lib/TempoClock.py): values to set, then calls
CLOCK_VALUES = {
    "bpm": "tempo, beats per minute",
    "meter": "beats per bar, (4, 4)",
    "latency": "seconds ahead the server is told",
    "nudge": "seconds, to line up with something outside",
    "beat": "beats elapsed",
}
CLOCK_CALLS = {
    "now": "the beat now",
    "next_bar": "the beat the next bar starts on",
    "bar_length": "beats in a bar",
    "bars": "beats in n bars",
    "beat_dur": "seconds of n beats",
    "future": "call a function in n beats",
    "schedule": "call a function at a beat",
    "every": "call a function every n beats",
    "mod": "the next beat that is a multiple of n",
    "clear": "stop every player",
    "set_time": "jump to a beat",
    "shift": "move the beat by n",
    "swing": "swing the timing by an amount",
    "sync_to_midi": "follow a MIDI clock",
    "connect": "follow another Renardo's clock (ip)",
    "players": "the players that play",
}
SCALE_CALLS = {"names": "every scale's name", "choose": "a random scale"}
# the views in code (jamcoder_agent/controllers/views.py): calls after the dot
VIEW_CALLS = {
    "jcmix": {
        "strips": "strips(d1, b1, drums): which player is on which strip",
        "clear": "no strip bound: all follow the text",
        "levels": "levels(b1=-3): the saved mix, in dB; JamCoder writes it",
    },
    "jcmix[]": {"bind": "bind(drums): this strip is a player or group", "unbind": "free again"},
    "jcpar": {"focus": "focus(b1): show this player", "page": "page(2): turn to a page"},
    "jcctl": {
        "page": 'page(1, knobs=["b1.lpf"], faders=["b1.atk"]): a page of fixed controls',
    },
    "jclaunch": {
        "launch": "launch(column, row): a block at the bar",
        "scene": "scene(row): a whole row at the bar",
        "stop": "stop(column): its player at the bar",
        "stop_all": "every column at the bar",
    },
    "jcmidi": {
        "cc": 'cc(21, "device", ch=1): a knob, fader or button by its CC number',
        "note": 'note(36, "device", ch=1): a pad or key by its note number',
        "learn": "learn(): the log names what you move, for 30 s",
    },
}

# Player methods (renardo_lib/Players.py, Repeat.py): F1 help, in completion order
METHOD_HELP = {
    "stop": "p1.stop(): stops at once · stop(1): at the next bar, stop(2) a bar later",
    "solo": "p1.solo(): only p1 is heard, the others play on silently · solo(0) ends it",
    "only": "p1.only(): stops every other player",
    "every": 'p1.every(4, "reverse"): calls a method every 4 beats · pattern methods '
    '("mirror", "palindrome") are undone the next time · cycle=8: on beat 4 of every 8 · '
    'p1.never("reverse") ends it',
    "stutter": "p1.stutter(4): the note playing now sounds 4 times in its step · keywords "
    'change the repeats (oct=6) · mostly with every: p1.every(8, "stutter", 4)',
    "reverse": "p1.reverse(): every keyword's pattern backwards from here",
    "shuffle": "p1.shuffle(): the notes in another order",
    "rotate": "p1.rotate(1): the notes moved on by 1",
    "offbeat": "p1.offbeat(1): dur=1, half a step late: on the off-beat",
    "follow": "b1.follow(p1): plays p1's notes",
    "accompany": "b1.accompany(p1): a chord tone of p1's note (0, 2 or 4 steps away), "
    "mostly the one nearest to its last",
    "spread": "p1.spread(): a second voice a little higher, the two panned left and right · "
    "spread(0) undoes",
    "degrade": "p1.degrade(0.5): leaves out notes at random · degrade(0) plays all",
    "often": 'p1.often("stutter", 2): like every, every 1/2 to 4 beats at random',
    "sometimes": 'p1.sometimes("reverse"): like every, every 4 to 16 beats at random',
    "rarely": 'p1.rarely("shuffle"): like every, every 16 to 32 beats at random',
    "never": 'p1.never("reverse"): ends what every, often … started',
    "after": 'p1.after(16, "stop"): calls a method 16 beats after the next bar begins',
    "reset": "p1.reset(): every keyword back to its default (also ~p1)",
    "kill": "p1.kill(): stops at once and forgets its keywords",
    "changeSynth": 'p1.changeSynth(["pluck", "bell"]): one of these synths, at random · '
    'with every: p1.every(4, "changeSynth", ["pluck", "bell"])',
    "fadein": "p1.fadein(8): from silence to full over 8 beats",
    "fadeout": "p1.fadeout(4): to silence over 4 beats, then stops (autostop=False: not)",
    "fade": "p1.fade(8, fvol=0.5): its volume (amplify) glides to 0.5 over 8 beats",
    "pause": "p1.pause(): marks it as not playing · to stop it: p1.stop()",
    "jump": "p1.jump(): plays the next note now, ahead of time",
    "strum": "p1.strum(0.05): a chord's notes one after another, 0.05 beats apart",
    "unison": "p1.unison(4, 0.25): 4 voices across the stereo field, detuned up to 0.25 "
    "semitones · unison(0) undoes",
    "versus": "p1.versus(b1.degree): only the player with the higher degree sounds, step by step",
    "penta": "p1.penta(): the pentatonic of its scale · penta(0) back",
    "alt_dur": "p1.alt_dur(linvar([1, 1/4], 16)): a step length that changes over time "
    "(through bpm)",
    "multiply": "p1.multiply(2): the notes times 2",
}
_METHODS = list(METHOD_HELP)
# A control's readings (jcmidi.cc(21).  jckey.cc(7).  jckey.volume.  apf[1].): what follows the dot.
_CONTROL = {
    "f": "f(lo, hi): float, linear",
    "i": "i(lo, hi): whole number",
    "hz": "hz(lo, hi): frequency, even to the ear (lpf, hpf)",
    "amp": "amp(hi): volume, finer at low levels",
    "pan": "pan(): -1 left to 1 right",
    "oct": "oct(lo, hi): octave",
    "deg": "deg(lo, hi): scale degree",
    "choice": "choice([...]): one entry of a list",
    "on_change": "on_change(function): called with each new value",
}
# What a button or pad does when pressed (jcmidi.note(36).  jcmidi.cc(42).)
_ACTIONS = {
    "press": "press(function): on every press",
    "release": "release(function): when let go",
    "toggle": "toggle(): every press switches it on or off",
    "mute": "mute(p1): mutes and unmutes the player",
    "solo": "solo(p1): only p1 sounds, press by press",
    "start": "start(p1, bar=False): stops it or starts it as it last ran",
    "stop": "stop(p1, bar=False): stops it",
}
_CONTROL_DOT = re.compile(
    r"\b(?:(?:jcmidi|jckey)\.cc\([^)]*\)|jcmidi\.note\([^)]*\)|jckey\.volume|apf\[[^\]]*\])\.\Z"
)
DEFAULT_TEMPLATE = "(${1:[0, 2, 4]}, dur=${2:1}, oct=${3:5}, amp=${4:0.7})"

_SYNTH = re.compile(r"(\w+)\s*>>\s*(\w*)\Z")
_TEMPLATE = re.compile(r"\s*\w+\s*>>\s*(\w+)\Z")
_MACRO = re.compile(r"\b\w+\s*>>\s*(\w+):([\w-]*)\Z")  # `p1 >> pluck:soft`: a preset
_SIGIL_WORD = re.compile(r"(?<![\w:]):([\w-]*)\Z")  # `:dub`, `:kn`: a macro typed
_KNOB = re.compile(r"(\w+)\s*=\s*:knob\Z")  # `lpf=:knob`
_IN_PLAYER = re.compile(r">>\s*\w+\s*\(")
_COPY = re.compile(r"\b\w+\s*>>\s*:(\w+)\Z")  # `p2 >> :p1`: another player's call
# `p1 >> pluck([0, 2]):rev4`: a variation every n beats (Player.every)
EVERY = {
    "rev": ('"reverse"', "the notes backwards"),
    "shuf": ('"shuffle"', "the notes in another order"),
    "rot": ('"rotate"', "the notes moved on by one"),
    "mirror": ('"mirror"', "the notes mirrored"),
    "stut": ('"stutter", 4', "one note four times"),
    "jump": ('"jump"', "a step skipped"),
}
_EVERY = re.compile(r"\)(\s*):(" + "|".join(EVERY) + r")(\d+(?:\.\d+)?)?\Z")
_PLAYER_CALL = re.compile(r"(\w+)\s*>>\s*(\w+)\s*\(")
_WORD = re.compile(r"[^\W\d]\w*")
VISUALS = {  # the pictures a comment places (launcher.VISUALS)
    "punchcard": "a player's notes, below this line",
    "spectrum": "how a player sounds, below this line",
    "level": "how loud a player is, below this line",
    "scope": "a player's wave, below this line",
    "keyboard": "a player's notes on a small keyboard, below this line",
}
_PLAYER_DEF = re.compile(r"^\s*([a-zA-Z]\w)\s*>>", re.MULTILINE)
_NUM = r"-?(?:\d+\.\d*|\.\d+|\d+)"
_SLIDER = re.compile(rf"\bslider\(\s*({_NUM})\s*,\s*({_NUM})\s*,\s*({_NUM})\s*\)")
_BAD_ZERO = ("lpr", "hpr", "bpr")
_VARS = ("var", "linvar", "expvar", "sinvar", "Pvar")


def load_synth_info() -> dict:
    try:
        return json.loads(_SYNTH_INFO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def load_synth_docs() -> dict[str, dict[str, dict]]:
    try:
        return json.loads(_SYNTH_PARAMS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def load_params() -> dict:
    try:
        return json.loads(_DATA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _rank(prefix: str, names) -> list[str]:
    """Names starting with the prefix first, then those containing it."""
    prefix = prefix.lower()
    starts = [n for n in names if n.lower().startswith(prefix)]
    inside = [n for n in names if prefix in n.lower() and n not in starts] if prefix else []
    return starts + inside


def _line_synth(text: str) -> str:
    """The synth of a player line (`p1 >> pluck(…`), "" if the line has none."""
    found = re.search(r">>\s*([^\W\d]\w*)", text)
    return found.group(1) if found else ""


def _open_call(before: str) -> tuple[int, str] | None:
    """(position of the innermost unclosed "(", name called there) or None."""
    depth = 0
    for i in range(len(before) - 1, -1, -1):
        char = before[i]
        if char in ")]}":
            depth += 1
        elif char in "([{":
            if depth:
                depth -= 1
            elif char == "(":
                name = re.search(r"(\w+)\s*\Z", before[:i])
                return i, name.group(1) if name else ""
            else:
                return None  # inside a list or dict: no keywords here
    return None


def _open_parens(before: str) -> list[int]:
    """Positions of all unclosed "(" before the cursor, innermost first."""
    stack: list[tuple[str, int]] = []
    for i, char in enumerate(before):
        if char in "([{":
            stack.append((char, i))
        elif char in ")]}" and stack:
            stack.pop()
    return [i for char, i in reversed(stack) if char == "("]


def _blanked(text: str, line: int) -> list[str]:
    """The document's lines with the cursor's empty: a macro typed there is
    no Python, the statements around it still parse."""
    lines = text.split("\n")
    if 0 < line <= len(lines):
        lines[line - 1] = ""
    return lines


def free_player(letter: str, text: str) -> str | None:
    """Next unused player name for a letter: d1, d2, …"""
    used = set(_PLAYER_DEF.findall(text))
    for n in range(1, 10):
        if f"{letter}{n}" not in used:
            return f"{letter}{n}"
    return None


# what a controller has and a player has not
CONTROLLER_ATTRS = {
    "cc",
    "volume",
    "free",
    "strips",
    "learn",
    "own_volume",
    "close",
    "synth",
    "note",
}


_DOTTED = re.compile(r"\b(Clock|Scale|Root|jcmix|jcpar|jcctl|jclaunch|jcmidi)(\[\s*\d+\s*\])?\.\Z")


class RenardoLanguage(Language):
    def __init__(self) -> None:
        super().__init__(name="renardo")
        self.synths: dict[str, dict] = {}
        self.synth_files: dict[str, str] = {}  # synth -> its .scd, where Renardo has one
        self.effect_files: dict[str, str] = {}  # effect -> the .scd Renardo wrote for it
        self.effects_source = ""  # the Python file that defines them all
        self.attributes: list[str] = list(COMMON)
        self.effects: dict[str, dict] = {}
        self.params = load_params()
        self.synth_info: dict[str, dict] = load_synth_info()
        self.synth_docs = load_synth_docs()
        self.scales: dict[str, list] = {}
        self.presets: dict[str, dict[str, dict]] = {}  # sounds.load(): {synth: {name: sound}}
        # results per block source, so a keystroke costs one block, not the set
        self._player_cache: dict[str, list[PlayerLine]] = {}
        self._problem_cache: dict[str, list[tuple]] = {}
        # Renardo's own names (the agent's list once connected)
        self.renardo_names: frozenset[str] = RENARDO_NAMES
        self._lint_key: tuple | None = None

    # --- data from the runtime ----------------------------------------------------

    def set_synths(self, synths: list[dict]) -> None:
        self.synths = {s["name"]: dict(s.get("args") or {}) for s in synths}
        self.synth_files = {s["name"]: str(s["file"]) for s in synths if s.get("file")}
        self._synth_params = {s["name"]: list(s.get("params") or []) for s in synths}
        self._lint_key = None  # the check knows the synths' parameters

    def set_attributes(
        self, attributes: list[str], effects: dict[str, dict], names: list[str] | None = None
    ) -> None:
        """`names`: Renardo's own (see runtime.renardo_names); the linter
        warns where code assigns to one."""
        self.attributes = list(attributes) or list(COMMON)
        if names:
            self.renardo_names = frozenset(names) | RENARDO_NAMES
        self.effects = {name: dict(args or {}) for name, args in effects.items()}
        self._lint_key = None

    def effect_params(self) -> list[str]:
        seen: dict[str, None] = {}
        for args in self.effects.values():
            for name in args:
                if name != "sus":
                    seen.setdefault(name)
        return list(seen)

    def param(self, name: str, synth: str = "") -> dict:
        """The reference entry of a parameter: Renardo's, or that of one of
        JamCoder's synths. Without `synth` only if no other synth has an
        argument of that name (epiano's tone is not jc_drum's); {} if none."""
        if name in self.params:
            return self.params[name]
        if synth:
            return self.synth_docs.get(synth, {}).get(name, {})
        if any(name in args for s, args in self.synths.items() if s not in self.synth_docs):
            return {}
        return next((d[name] for d in self.synth_docs.values() if name in d), {})

    def params_of(self, synth: str) -> dict[str, dict]:
        """The whole reference for a line of `synth` (the player view's knobs)."""
        return {**self.synth_docs.get(synth, {}), **self.params}

    # --- completion ---------------------------------------------------------------

    def complete(self, lines: list[str], line: int, col: int) -> Completion | None:
        text = lines[line - 1] if 0 < line <= len(lines) else ""
        before = text[:col]
        prefix = re.search(r"\w*\Z", before).group()
        start = col - len(prefix)
        head = before[:start]
        comment = _comment_start(before)
        if comment < len(before):
            return self._visual(before[comment + 1 : start], prefix, "\n".join(lines), start)

        if _MACRO.search(before) or _SYNTH.search(before) or _SIGIL_WORD.search(before):
            others = "\n".join(_blanked("\n".join(lines), line))
            return self._synth_names(before, prefix, start, col, others)

        # A call may run over several lines: look at the block up to the cursor.
        first = line - 1
        while first > 0 and lines[first - 1].strip():
            first -= 1
        last = line
        while last < len(lines) and lines[last].strip():
            last += 1
        above = "".join(part + "\n" for part in lines[first : line - 1])
        context = above + head
        call = _open_call(context)
        if call:
            done, found = self._in_call(call, context, lines, (first, last), prefix, start)
            if done:
                return found

        if _DOTTED.search(head):  # Scale.  Clock.: only what they have, never other words
            return self._dotted(head, prefix, start)

        if _CONTROL_DOT.search(head):  # jcmidi.cc(21).  jckey.volume.  apf[1].
            # a pad is there to be pressed; a knob to be read
            pad = re.search(r"jcmidi\.note\([^)]*\)\.\Z", head)
            options = {**_ACTIONS, **_CONTROL} if pad else {**_CONTROL, **_ACTIONS}
            items = [Item(n, f"{n}(", options[n]) for n in _rank(prefix, list(options))]
            return Completion(start, items, auto=True) if items else None

        if head.endswith("."):
            on_player = re.search(r"\b[a-zA-Z]\w\.\Z", head)
            after_call = head.endswith(").") and ">>" in context and call is None
            if on_player or after_call:  # p1.  or  p1 >> pluck([0]).
                names = [*self.attributes, *self.effect_params()] if on_player else []
                names = list(
                    dict.fromkeys([*_METHODS, *names] if after_call else [*names, *_METHODS])
                )
                items = [
                    Item(n, f"{n}(", "method")
                    if n in _METHODS
                    else Item(n, n, self._param_detail(n))
                    for n in _rank(prefix, names)
                ]
                return Completion(start, items, auto=bool(after_call)) if items else None

        if not head.strip() and len(prefix) <= 1:
            return self._players(prefix, "\n".join(lines), start)

        if not prefix:
            return None
        words = set(RENARDO_NAMES) | set(self.synths) | {"jcmidi", "jckey", *VIEW_CALLS}
        words.discard("jcmix[]")
        for other in lines:
            words.update(_WORD.findall(other))
        words.discard(prefix)
        items = [
            Item(n, f"{n}(" if n in RENARDO_CALLS else n) for n in _rank(prefix, sorted(words))[:50]
        ]
        return Completion(start, items) if items else None

    def _visual(self, inside: str, prefix: str, text: str, start: int) -> Completion | None:
        """In a comment `# [punchcard p1 16`: the kinds, then the players of the
        set and lengths (visuals.py). Other comments: nothing."""
        found = re.match(r"\s*\[([^\]]*)\Z", inside)
        if found is None:
            return None
        given = found.group(1).replace(",", " ").split()
        if given and given[0] not in VISUALS:  # a launcher mark
            return None
        items = [Item(kind, kind, VISUALS[kind]) for kind in VISUALS if kind not in given]
        if "punchcard" in given and "names" not in given:
            items.append(Item("names", "names", "the notes' names, written on the punchcard"))
        if given:
            players = dict.fromkeys(_PLAYER_DEF.findall(text))
            found = [(p, "player") for p in players]
            found += [(name, "group") for name in launcher.groups(text)]
            items[:0] = [Item(n, n, what) for n, what in found if n not in given]
            if not any(word.isdigit() for word in given):
                items += [Item(n, n, "beats") for n in ("4", "8", "16", "32")]
        items = [item for item in items if item.label.startswith(prefix)]
        return Completion(start, items, auto=True) if items else None

    def _dotted(self, head: str, prefix: str, start: int) -> Completion | None:
        """What Clock., Scale. and Root. have (renardo_lib's TempoClock,
        Scale and Root): Clock.bpm, Scale.minor, Root.default."""
        dotted = _DOTTED.search(head)
        if dotted is None:
            return None
        name = dotted.group(1) + ("[]" if dotted.group(2) else "")
        if name in VIEW_CALLS:
            items = [Item(n, f"{n}(", d) for n, d in VIEW_CALLS[name].items()]
        elif name == "Clock":
            items = [Item(n, n, d) for n, d in CLOCK_VALUES.items()]
            items += [Item(n, f"{n}(", d) for n, d in CLOCK_CALLS.items()]
        elif name == "Scale":
            items = [Item("default", "default", "the scale players use")]
            items += [Item(n, n, " ".join(map(str, s))) for n, s in sorted(self.scales.items())]
            items += [Item(n, f"{n}(", d) for n, d in SCALE_CALLS.items()]
        else:
            items = [Item("default", "default", "the key players use, Root.default = 'E'")]
        found = [i for i in items if i.label.lower().startswith(prefix.lower())]
        return Completion(start, found, auto=True) if found else None

    def _in_call(
        self,
        call: tuple[int, str],
        context: str,
        lines: list[str],
        block: tuple[int, int],
        prefix: str,
        start: int,
    ) -> tuple[bool, Completion | None]:
        """Inside an open call: (whether this decides, what to offer). After
        `(` or `,`: a player's keywords, or those of JamCoder's own calls;
        after(scene=…, player=…): their values."""
        text = "\n".join(lines)
        if re.search(r"[(,]\s*\Z", context):
            opened = context[: call[0] + 1]
            player = [m for m in _PLAYER_CALL.finditer(opened) if m.end() == len(opened)]
            if player:
                code = "\n".join(lines[block[0] : block[1]])
                return True, self._params(player[0].group(2), code, prefix, start)
            if call[1] in CALL_KEYWORDS:
                return True, self._call_args(call[1], context[call[0] + 1 :], text, prefix, start)
            return True, None
        if call[1] == "after":  # after(scene="…  or  after(player=…
            value = self._after_value(context[call[0] + 1 :] + prefix, text, start + len(prefix))
            if value is not None:
                return True, value
        return False, None

    def _call_args(
        self, name: str, inside: str, text: str, prefix: str, start: int
    ) -> Completion | None:
        """In bounce(…), after(…), once(…), LivePlay(…): the players of the
        set where they come first, then the call's keywords not given yet."""
        keywords, players_first = CALL_KEYWORDS[name]
        used = set(re.findall(r"(\w+)\s*=(?!=)", inside))
        given = set(re.findall(r"\b([a-zA-Z]\w)\b", inside))
        low = prefix.lower()
        items = [
            Item(word, f"{word}=", detail)
            for word, detail in keywords.items()
            if word not in used and word.lower().startswith(low)
        ]
        if players_first and not used:
            players = dict.fromkeys(_PLAYER_DEF.findall(text))
            items[:0] = [
                Item(p, p, "player") for p in players if p not in given and p.startswith(prefix)
            ]
        return Completion(start, items, auto=True) if items else None

    def _after_value(self, inside: str, text: str, col: int) -> Completion | None:
        """after(scene=…: the scenes of the file, quoted; after(player=…: its players."""
        found = re.search(r"\b(scene|player)\s*=\s*(\"?)(\w*)\Z", inside)
        if found is None:
            return None
        kind, quote, typed = found.groups()
        begin = col - len(typed) - len(quote)
        if kind == "scene":
            names = dict.fromkeys(label for _, label, _ in launcher.scenes(text) if label)
            items = [Item(n, f'"{n}"', "scene") for n in names if n.startswith(typed)]
        else:
            players = dict.fromkeys(_PLAYER_DEF.findall(text))
            items = (
                [Item(p, p, "player") for p in players if p.startswith(typed)] if not quote else []
            )
        return Completion(begin, items, auto=True) if items else None

    def _synth_detail(self, name: str) -> str:
        if name in MIDI_OUT:
            return "MIDI out · channel"
        args = [a for a in self.synths.get(name, {}) if a not in ("amp", "sus", "pan", "freq")]
        return ", ".join(args[:4])

    def _param_detail(self, name: str, default=None, synth: str = "") -> str:
        if name == "channel":
            return CHANNEL_HELP.partition(": ")[2]
        info = self.param(name, synth)
        if info:
            return f"{info['type']} · {info['doc']}"
        return "" if default is None else f"default {default}"

    def _synth_names(
        self, before: str, prefix: str, start: int, col: int, text: str = ""
    ) -> Completion | None:
        """After `>>` the synths; after `>> pluck:` its presets, one chosen
        becomes the call."""
        if _SIGIL_WORD.search(before):
            return self._macro_names(before, col, text)
        macro = _MACRO.search(before)
        if macro is None:
            names = [*sorted(self.synths), "MidiOut"]
            found = [Item(n, f"{n}(", self._synth_detail(n)) for n in _rank(prefix, names)]
            return Completion(start, found, auto=True) if found else None
        synth, typed = macro.group(1), macro.group(2)
        items = [
            Item(f"♪ {n}", n, sounds.text(s), kind="macro")
            for n, s in self.presets.get(synth, {}).items()
            if n.lower().startswith(typed.lower())
        ]
        return Completion(col - len(typed), items, auto=True) if items else None

    def _params(self, synth: str, text: str, prefix: str, start: int) -> Completion | None:
        used = set(re.findall(r"(\w+)\s*=(?!=)", text))
        own = MIDI_OUT[synth] if synth in MIDI_OUT else self.synths.get(synth, {})
        groups = [
            [
                (n, own[n])
                for n in own
                if n not in ("freq", "bus", "fmod", "rate", "blur", "beat_dur")
            ],
            [(n, None) for n in (*COMMON, *self.attributes)],
            # MIDI goes to a device: Renardo's effects do nothing there
            [] if synth in MIDI_OUT else [(n, None) for n in self.effect_params()],
        ]
        ordered: dict[str, object] = {}
        low = prefix.lower()
        # Names starting with the prefix first; within that: synth parameters,
        # then player keywords, then effects.
        for matches in (lambda n: n.lower().startswith(low), lambda n: low in n.lower()):
            for group in groups:
                for name, default in group:
                    if matches(name) and (name not in used or name == prefix):
                        ordered.setdefault(name, default)
        items = [Item(n, f"{n}=", self._param_detail(n, d, synth)) for n, d in ordered.items()]
        # the synth's presets: a sound in place of the line's (sounds.py)
        presets = [
            Item(
                f"♪ {name}",
                f"{synth}/{name}",
                ", ".join(f"{k}={v}" for k, v in sound.items()),
                kind="preset",
            )  # fmt: skip
            for name, sound in self.presets.get(synth, {}).items()
            if not prefix or name.lower().startswith(low)
        ]
        items = presets + items
        return Completion(start, items, auto=True) if items else None

    def _players(self, prefix: str, text: str, start: int) -> Completion | None:
        items = []
        for letter, category in PLAYER_LETTERS.items():
            if letter.startswith(prefix):
                name = free_player(letter, text)
                if name:
                    items.append(Item(name, f"{name} >> ", f"next free · {category}"))
        return Completion(start, items) if items else None

    # --- status-line hint -----------------------------------------------------------

    def hint(self, line_text: str, col: int) -> str:
        """Type and range of the keyword argument the cursor is in."""
        before = line_text[:col]
        name = None
        opened = _open_parens(before)
        for paren in opened:  # innermost call first, then the calls around it
            start, depth = paren + 1, 0
            for i in range(paren + 1, col):  # last comma directly inside this call
                char = line_text[i]
                depth += (char in "([{") - (char in ")]}")
                if char == "," and depth == 0:
                    start = i + 1
            keyword = re.match(r"\s*(\w+)\s*=(?!=)", line_text[start:])
            if keyword:
                name = keyword.group(1)
                break
        if not opened:
            attribute = re.match(r"\s*\w+\.(\w+)\s*=(?!=)", line_text)
            name = attribute.group(1) if attribute else None
        if name is None:
            word_end = re.match(r"\w*", line_text[col:]).end() + col
            word = re.search(r"\w*\Z", before).group() + line_text[col:word_end]
            name = word if self.param(word, _line_synth(line_text)) else None
        return self.describe(name, _line_synth(line_text)) if name else self._signature(before)

    def _signature(self, before: str) -> str:
        """Right inside a synth's brackets (not in a list in them): what it takes."""
        stack = []
        for i, char in enumerate(before):
            if char in "([{":
                stack.append((char, i))
            elif char in ")]}" and stack:
                stack.pop()
        if not stack or stack[-1][0] != "(":
            return ""
        head = re.search(r"(\w+)\s*\Z", before[: stack[-1][1]])
        synth = head.group(1) if head else ""
        if synth in CALL_KEYWORDS:  # JamCoder's own: after(bars, times, scene, player)
            keywords, players_first = CALL_KEYWORDS[synth]
            return f"{synth}({'players, ' if players_first else ''}{', '.join(keywords)})"
        if synth in MIDI_OUT:
            return f"{synth}(degree, dur, oct, amp, sus, channel) · MIDI: amp is the velocity"
        if synth not in self.synths:
            return ""
        first = '"pattern"' if synth in ("play", "loop") else "degree"
        own = self._synth_detail(synth)
        return f"{synth}({first}, dur, oct, amp, …)" + (f" · own: {own}" if own else "")

    def describe(self, name: str, synth: str = "") -> str:
        if name == "channel":
            return CHANNEL_HELP
        info = self.param(name, synth)
        if not info:
            own = self.synths.get(synth, {})
            for args in (own, *self.synths.values(), *self.effects.values()):
                if name in args:
                    return f"{name}: default {args[name]}"
            return ""
        parts = [f"{name}: {info['type']}", f"default {info['default']}"]
        if info.get("range"):
            lo, hi = sorted(info["range"])
            parts.append(f"try {lo:g}–{hi:g}")
        return " · ".join(parts) + f" · {info['doc']}"

    def player_name(self, synth: str, text: str) -> str:
        letter = "d" if synth == "play" else "b" if "bass" in synth else "p"
        letter = "m" if synth in MIDI_OUT else letter
        return free_player(letter, text) or f"{letter}1"

    # --- help ---------------------------------------------------------------------

    def help(self, word: str) -> str:
        lines = []
        info = self.params.get(word)
        if info:
            lines += [self.describe(word), f"bind: {info['binding']}"]
        else:
            lines += [f"{synth} · {self.describe(word, synth)}"
                      for synth, docs in self.synth_docs.items() if word in docs]  # fmt: skip
        if word in self.synths:
            args = ", ".join(f"{k}={v}" for k, v in self.synths[word].items())
            info = self.synth_info.get(word) or {}
            kind = synth_summary(info)
            lines.append(f"{word}: synth" + (f" · {info['role']}" if info.get("role") else "")
                         + (f" · {kind}" if kind else ""))  # fmt: skip
            if info:
                lines.append(synth_about(info))
            if args:
                lines.append(args)
            presets = list(self.presets.get(word, {}).items())
            for name, sound in presets[:HELP_PRESETS]:
                lines.append(f"preset {name}: " + ", ".join(f"{k}={v}" for k, v in sound.items()))
            if len(presets) > HELP_PRESETS:
                lines.append(f"… {len(presets) - HELP_PRESETS} more presets")
            if word in self.synth_docs:
                lines.append("guide: Help › JamCoder's synths")
        if word in self.effects:
            args = ", ".join(f"{k}={v}" for k, v in self.effects[word].items())
            lines.append(f"{word}: effect ({args})")
        elif not info and word in self.effect_params():
            owner = next(n for n, args in self.effects.items() if word in args)
            lines.append(
                f"{word}: parameter of the effect {owner}, default {self.effects[owner][word]}"
            )
        if word in self.scales:
            lines.append(f"Scale.{word}: {self.scales[word]}")
        if word in NAME_HELP:
            lines.append(f"{word}: {NAME_HELP[word]}")
        if word in METHOD_HELP:
            lines.append(f"{word}: {METHOD_HELP[word]}")
        if word in CLOCK_CALLS:
            lines.append(f"Clock.{word}: {CLOCK_CALLS[word]}")
        if not lines and word in self.attributes:
            lines.append(f"{word}: player keyword")
        return "\n".join(lines)

    # --- errors ------------------------------------------------------------------------

    def _closest(self, name: str, pool) -> str:
        found = difflib.get_close_matches(name, sorted(pool), n=1, cutoff=0.75)
        return f"did you mean {found[0]}?" if found and found[0] != name else ""

    def _player_fix(self, message: str, name: str, code: str) -> str:
        """`mc.knobs` while `mc` is still Renardo's player of that name:
        every name of two characters is one until code gives it a value."""
        if not message.startswith("Player Object has no attribute"):
            return ""
        used = re.findall(rf"\b([a-z][a-z0-9])\.{re.escape(name)}\b", code)
        if not used:
            return ""
        var = used[0]
        if name in CONTROLLER_ATTRS:  # not a typo of a player's keyword
            return f"{var} is one of Renardo's players: give it a value first ({var} = …)"
        return ""

    def _controller_fix(self, error_type: str, message: str, name: str, code: str) -> str:
        if error_type == "IndexError" and "valid:" in message:
            return "strips and controls count from 1"
        if error_type == "AttributeError" and "'Control' object" in message:
            return self._closest(name, {**_ACTIONS, **_CONTROL})
        return ""

    def fix(self, error_type: str, message: str, code: str = "") -> str:  # noqa: C901
        """What usually helps with this error, as short as a status line."""
        quoted = re.findall(r"'([^']*)'", message)
        name = quoted[-1] if quoted else ""
        controller = self._controller_fix(error_type, message, name, code)
        if error_type == "AttributeError" and not controller:
            controller = self._player_fix(message, name, code)
        if error_type == "TypeError" and "object is not callable" in message:
            for synth in re.findall(r">>\s*(\w+)\s*\(", code):
                if synth in self.synths and is_player_name(synth):  # Renardo made it a player
                    return f'{synth}: two letters are a player; write SynthDefs["{synth}"](…)'
                if synth in self.synths:  # a variable of the set took its name
                    back = f"from renardo_lib.runtime import {synth}"
                    return f"{synth} is hidden: rename yours, then {back}"
        if controller:
            return controller
        if error_type == "TypeError" and re.search(
            r">>[ \t]*[^\W\d]\w*[ \t]*(?:#.*)?$", code, re.M
        ):
            return "a synth needs brackets: p1 >> pluck()"
        if error_type == "NameError" and name:
            if re.search(rf">>\s*{re.escape(name)}\b", code):
                return self._closest(name, self.synths) or "unknown synth (F2 lists them)"
            known = {*self.synths, *NAME_HELP, *RENARDO_NAMES}
            return self._closest(name, known) or "not defined yet: run its line first"
        if error_type == "SyntaxError":
            plain = re.sub(r"\"[^\"\n]*\"|'[^'\n]*'|#.*", "", code)
            for opener, closer in ("()", "[]", "{}"):
                missing = plain.count(opener) - plain.count(closer)
                if missing:
                    return f"a {closer if missing > 0 else opener} is missing"
            if "unterminated string" in message or "EOL while scanning" in message:
                return "a quote is missing"
            if "=" in message and "==" in message:
                return "use == to compare"
            return ""
        if error_type == "TypeError" and "unexpected keyword argument" in message:
            return self._closest(name, {*self.attributes, *self.params, *self.effect_params()})
        if error_type == "AttributeError" and name:
            pool = {*self.attributes, *self.params, *self.scales, *_METHODS}
            return self._closest(name, pool)
        if error_type == "KeyError" and len(name) == 1:
            if re.search(r"\b(?:var|linvar|expvar|sinvar|Pvar)\s*\(", code):
                return "a string in a var() is split into characters; use numbers"
            return f"no sample for {name!r} (F2 lists them)" if "play(" in code else ""
        if error_type == "KeyError" and name:
            return self._closest(name, {*self.scales, *self.synths})
        if error_type == "ZeroDivisionError":
            return "something is divided by 0 (a dur or a var value?)"
        if error_type == "IndexError":
            return "an empty pattern or list: [] has no values"
        return ""

    # --- templates -------------------------------------------------------------------

    def template(self, line_text: str, col: int) -> tuple[int, str] | None:
        """`d1 >> pads` + Tab becomes a full player line with placeholders."""
        match = _TEMPLATE.match(line_text[:col])
        if not match or line_text[col:].strip() or match.group(1) not in self.synths:
            return None
        return col, self.synth_template(match.group(1))

    # --- macros -------------------------------------------------------------------

    def expand(
        self, row: str, col: int, scale=None, text: str = "", line: int = 0
    ) -> Expansion | None:
        """The macro before the cursor: `pluck:soft`, `lpf=:knob`, `:Am7` in
        a note list, `:dub` in a player call, then those of files."""
        before, after = row[:col], row[col:]
        for found in (
            self._preset_macro(before, after),
            self._knob_macro(before),
            self._chord_macro(before, after, scale),
            self._effects_macro(before, after),
            self._copy_macro(before, text, line),
            self._every_macro(before),
        ):
            if found is not None:
                return found
        return super().expand(row, col, scale, text, line)

    @staticmethod
    def fixed_macros() -> list[tuple[str, str, str]]:
        """(form, what the palette types, what it does) of those built in."""
        return [
            ("pluck:soft", ":", "a preset; before the ( of a line: its sound only"),
            ("play:house", ":", "a drum pattern"),
            ("lpf=:knob", ":knob", "a controller knob: move one"),
            ("[0, :Am7", ":", "the chord in the line's scale"),
            ("p2 >> :p1", ":", "another player's call"),
            ("p1 >> pluck():rev4", ":", "a variation every n beats"),
        ]

    def _preset_macro(self, before: str, after: str) -> Expansion | None:
        """`p1 >> pluck:soft`: the call with the preset's sound; before a call
        that is there (`pluck:soft|([0, 2], …)`) only the sound goes in."""
        match = _MACRO.search(before)
        if not match or match.group(2) not in self.presets.get(match.group(1), {}):
            return None
        synth, name = match.group(1), match.group(2)
        start = len(before) - len(name) - 1
        comment = f"{synth}:{name}"
        if re.match(r"\s*\((?!\s*\)\s*\Z)", after):  # a call with arguments
            return Expansion(start, sound=dict(self.presets[synth][name]), comment=comment)
        empty = re.match(r"\s*\(\s*\)\s*\Z", after)  # `pluck:soft|()`: the pair goes
        snippet = self.preset_template(synth, name)
        return Expansion(start, snippet, after=len(after) if empty else 0, comment=comment)

    def _knob_macro(self, before: str) -> Expansion | None:
        """`lpf=:knob`: MIDI learn behind the `=`; without a controller the
        parameter's knob with its range, the CC number to fill in."""
        match = _KNOB.search(before)
        if match is None:
            return None
        info = self.param(match.group(1), _line_synth(before))
        binding = info.get("binding")
        if not binding:
            lo, hi = info.get("range") or (0, 1)
            method = {"Hz": "hz", "int": "i"}.get(info.get("type", ""), "f")
            binding = f"jcmidi.cc(21).{method}({lo}, {hi})"
        snippet = re.sub(r"cc\((\d+)\)", r"cc(${1:\1})", binding, count=1)
        return Expansion(len(before) - len(":knob"), snippet, learn=True)

    def _chord_macro(self, before: str, after: str, scale) -> Expansion | None:
        """`[0, :Am7`: the chord's degrees in the line's scale and root."""
        match = chords.CHORD.search(before)
        if match is None or scale is None:
            return None
        notes = note_complete.context(before[: match.start()], after)
        if notes is None:
            return None
        steps, root, _octave = scale(notes.scale)
        found = chords.text(match.group(0), steps, notes.root if notes.root is not None else root)
        return Expansion(match.start(), found) if found else None

    def _effects_macro(self, before: str, after: str) -> Expansion | None:
        """`:dub` where an argument of a player call goes: the effects of
        that preset, set as a preset's are (sounds.EFFECTS)."""
        match = _SIGIL_WORD.search(before)
        effects = self.presets.get(sounds.EFFECTS, {})
        if match is None or match.group(1) not in effects or not self._argument_at(before):
            return None
        tail = re.match(r"\s*,\s*", after)  # `:dub, dur=1`: its comma goes too
        return Expansion(
            match.start(),
            sound=dict(effects[match.group(1)]),
            after=len(tail.group()) if tail else 0,
        )

    @staticmethod
    def _argument_at(before: str) -> bool:
        """Is the text before a `:word` the place of an argument of a player call?"""
        head = _SIGIL_WORD.sub("", before)
        call = _open_call(head)
        return (
            call is not None
            and bool(_IN_PLAYER.search(head[: call[0] + 1]))
            and bool(re.search(r"[(,]\s*\Z", head))
        )

    def _copy_macro(self, before: str, text: str, line: int) -> Expansion | None:
        """`p2 >> :p1`: p1's call (with what follows it, `.every` …) after `>>`."""
        match = _COPY.search(before)
        call = match and self._call_of(match.group(1), text, line)
        if not call:
            return None
        return Expansion(match.start(1) - 1, call + "$0")

    def _call_of(self, name: str, text: str, line: int = 0) -> str:
        """What follows `name >>` in its statement: the one last above `line`,
        else the last one."""
        lines = _blanked(text, line)
        found = [p for p in self.players("\n".join(lines)) if p.name == name]
        if not found:
            return ""
        above = [p for p in found if p.line < line]
        player = (above or found)[-1]
        source = "\n".join(lines[player.line - 1 : player.end_line])
        return source.split(">>", 1)[1].strip() if ">>" in source else ""

    @staticmethod
    def _every_macro(before: str) -> Expansion | None:
        """`p1 >> pluck([0, 2]):rev4`: `.every(4, "reverse")` behind the call."""
        match = _EVERY.search(before)
        if match is None or not _IN_PLAYER.search(before):
            return None
        if _open_call(before[: match.start() + 1]):  # the `)` closes no call of its own
            return None
        method = EVERY[match.group(2)][0]
        beats = match.group(3) or "${1:4}"
        return Expansion(match.start() + 1, f".every({beats}, {method})$0")

    def line_values(self, text: str, line: int) -> dict[str, str]:
        """`{player}` and `{synth}` of the player at or last above the cursor's
        line, `{next_player}` a free name for its synth."""
        above = [p for p in self.players("\n".join(_blanked(text, line))) if p.line < line]
        if not above:
            return {"next_player": self.player_name("", text)}
        player = above[-1]
        source = "\n".join(text.split("\n")[player.line - 1 : player.end_line])
        synth = _PLAYER_CALL.search(source)
        synth = synth.group(2) if synth else ""
        values = {"player": player.name, "next_player": self.player_name(synth, text)}
        return values | ({"synth": synth} if synth else {})

    def _macro_names(self, before: str, col: int, text: str = "") -> Completion | None:
        """After `:`: the macros that fit there."""
        typed = _SIGIL_WORD.search(before).group(1)
        head = before[: len(before) - len(typed) - 1]
        items: list[Item] = []
        if re.search(r"\b\w+\s*>>\s*\Z", head):  # `p2 >> :`: the players there are
            names = dict.fromkeys(p.name for p in self.players(text))
            items += [Item(f":{n}", n, self._call_of(n, text)[:60], kind="macro") for n in names]
        if head.endswith(")") and _IN_PLAYER.search(head) and not _open_call(head):
            items += [Item(f":{n}4", f"{n}", f"every 4 beats {d}", kind="macro")
                      for n, (_m, d) in EVERY.items()]  # fmt: skip
        if re.search(r"\w\s*=\s*\Z", head):
            items.append(Item(":knob", "knob", "a controller knob: move one", kind="macro"))
        if self._argument_at(before):
            effects = self.presets.get(sounds.EFFECTS, {})
            items += [Item(f":{n}", n, sounds.text(e), kind="macro") for n, e in effects.items()]
        if re.search(r"[=(,]\s*\Z", head) or not head.strip():  # a value goes, a line starts
            items += [Item(f":{m.trigger}", m.head, m.description) for m in self.macros]
        low = typed.lower()
        items = [i for i in items if i.label[1:].lower().startswith(low)]
        return Completion(col - len(typed), items, auto=True) if items else None

    def preset_template(self, synth: str, preset: str) -> str:
        """The synth's template with its notes and dur, then the preset's
        sound; a drum pattern's own pattern first (sounds.FIRST)."""
        sound = self.presets[synth][preset]
        if sounds.FIRST in sound:
            rest = sounds.snippet(sound)
            return f"({sound[sounds.FIRST]}{', ' + rest if rest else ''})$0"
        template = self.synth_template(synth)
        head = re.match(r"\(([\"']?\$\{1:[^}]*\}[\"']?|\$1)(, dur=\$\{2:[^}]*\})?", template)
        start = head.group(0) if head else "(${1:[0, 2, 4]}, dur=${2:1}"
        return f"{start}, {sounds.snippet(sound, start.count('$') + 1)})"

    def synth_template(self, synth: str) -> str:
        if synth in TEMPLATES:
            return TEMPLATES[synth]
        for key, template in TEMPLATES.items():
            if key != "play" and key in synth:  # acidbass, spacepads, …
                return template
        return DEFAULT_TEMPLATE

    # --- players, notes, live values ---------------------------------------------

    def players(self, text: str) -> list[PlayerLine]:
        found = []
        for first_line, source in _blocks(text):
            if source not in self._player_cache:
                _keep(self._player_cache, source, self._block_players(source))
            shift = first_line - 1
            found += [_moved(player, shift) for player in self._player_cache[source]]
        return found

    def _block_players(self, source: str) -> list[PlayerLine]:
        """The player lines of one block; line numbers count from its start."""
        tree = _parsed(source)
        lines = source.split("\n")
        found = []
        for node in tree.body if tree else ():
            shift = node.value if isinstance(node, ast.Expr) else None
            if not (isinstance(shift, ast.BinOp) and isinstance(shift.op, ast.RShift)):
                continue
            if not isinstance(shift.left, ast.Name):
                continue
            name = shift.left
            sequences = []
            call = _synth_call(shift.right)
            if call is not None:
                for value in [*call.args, *(k.value for k in call.keywords)]:
                    steps = self._steps(value, lines)
                    if steps and len(steps) > 1:
                        sequences.append(tuple(steps))
            found.append(
                PlayerLine(
                    name.id,
                    node.lineno,
                    node.end_lineno,
                    _char_col(lines[name.lineno - 1], name.col_offset),
                    _char_col(lines[name.lineno - 1], name.end_col_offset),
                    tuple(sequences),
                )
            )
        return found

    def _steps(self, node, lines: list[str]) -> list[tuple[int, int, int]] | None:
        """Text positions of the steps of a literal pattern, else None."""
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
            if node.value.id != "P":
                return None
            node = node.slice
            elements = node.elts if isinstance(node, ast.Tuple) else [node]
        elif isinstance(node, ast.List):
            elements = node.elts
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if node.lineno != node.end_lineno:
                return None
            line = lines[node.lineno - 1]
            start = _char_col(line, node.col_offset)
            end = _char_col(line, node.end_col_offset)
            literal = line[start:end]
            if len(literal) < 2 or literal[0] not in "'\"" or literal[1:-1] != node.value:
                return None  # prefixed, triple-quoted or escaped: positions differ
            steps = string_steps(node.value)
            return steps and [(node.lineno, start + 1 + a, start + 1 + b) for a, b in steps]
        else:
            return None
        out = []
        for element in elements:
            if element.lineno != element.end_lineno:
                return None
            line = lines[element.lineno - 1]
            out.append(
                (
                    element.lineno,
                    _char_col(line, element.col_offset),
                    _char_col(line, element.end_col_offset),
                )
            )
        return out

    def synth_params(self, synth: str) -> list:
        """The synth's own arguments from its file; Renardo's general ones
        (SimpleSynthDef.defaults) for a synth without one."""
        found = getattr(self, "_synth_params", {}).get(synth)
        if found:
            return found
        return [[name, value] for name, value in self.synths.get(synth, {}).items()]

    def unheard(self, call: PlayerCall) -> list[str]:
        return self._unheard(call.synth, call.values)

    def unheard_names(self, synth: str, names: list[str]) -> list[str]:
        return self._unheard(synth, names)

    def _unheard(self, synth: str, names) -> list[str]:
        """Those of `names` that nothing hears. Only where the synth's own
        arguments (its file) and Renardo's effects are known, else none."""
        own = getattr(self, "_synth_params", {}).get(synth)
        if not own or not self.effects or synth in NOT_SYNTHDEFS | STRING_SYNTHS:
            return []
        heard = {str(p[0]) for p in own} | set(self.synths.get(synth, {}))
        heard |= PLAYER_KEYWORDS | set(self.attributes) | set(self.params)
        heard |= set(self.effects) | {n for args in self.effects.values() for n in args}
        return [name for name in names if name not in heard]

    def player_call(self, text: str, line: int) -> PlayerCall | None:
        for first_line, source in _blocks(text):
            last = first_line + source.count("\n")
            if not first_line <= line <= last:
                continue
            tree = _parsed(source)
            lines = source.split("\n")
            for node in tree.body if tree else ():
                if not node.lineno <= line - first_line + 1 <= node.end_lineno:
                    continue
                shift = node.value if isinstance(node, ast.Expr) else None
                if not (isinstance(shift, ast.BinOp) and isinstance(shift.op, ast.RShift)):
                    return None
                call = _synth_call(shift.right)
                if not isinstance(shift.left, ast.Name) or call is None:
                    return None
                return _player_call(shift.left.id, call, lines, first_line, node)
            return None
        return None

    def live_target(self, text: str, line: int, col: int) -> tuple[str, str] | None:
        for first_line, source in _blocks(text):
            if not first_line <= line <= first_line + source.count("\n"):
                continue
            tree = _parsed(source)
            lines = source.split("\n")
            row = line - first_line + 1
            for node in tree.body if tree else ():
                shift = node.value if isinstance(node, ast.Expr) else None
                if not (isinstance(shift, ast.BinOp) and isinstance(shift.op, ast.RShift)):
                    continue
                call = _synth_call(shift.right)
                if not isinstance(shift.left, ast.Name) or call is None:
                    continue
                for keyword in call.keywords:
                    value = keyword.value
                    if isinstance(value, ast.UnaryOp) and isinstance(value.op, ast.USub):
                        number = value.operand
                    else:
                        number = value
                    if not (isinstance(number, ast.Constant) and keyword.arg):
                        continue
                    if isinstance(number.value, bool) or not isinstance(number.value, (int, float)):
                        continue
                    text_line = lines[value.lineno - 1]
                    start = _char_col(text_line, value.col_offset)
                    end = _char_col(text_line, value.end_col_offset)
                    if value.lineno == row == value.end_lineno and start <= col <= end:
                        return shift.left.id, keyword.arg
            return None
        return None

    def value_range(self, line_text: str, start: int) -> tuple[float, float, bool] | None:
        """From the parameter reference, for the value of `name=` or `p1.name =`."""
        name = re.search(r"(\w+)\s*=\s*\Z", line_text[:start])
        info = self.param(name.group(1), _line_synth(line_text)) if name else {}
        if not info.get("range"):
            return None
        lo, hi = sorted(info["range"])
        return float(lo), float(hi), info.get("type") == "int"

    # --- sliders and MIDI learn -------------------------------------------------------

    def sliders(self, line_text: str) -> list[SliderCall]:
        return [
            SliderCall(m.start(), m.end(), m.start(1), m.end(1), m.group(1), m.group(2), m.group(3))
            for m in _SLIDER.finditer(line_text[: _comment_start(line_text)])
        ]

    def with_slider_ids(self, code: str, ids: list[str]) -> str:
        remaining = list(ids)

        def add_id(match) -> str:
            if not remaining:
                return match.group()
            return f'{match.group()[:-1]}, _id="{remaining.pop(0)}")'

        out = []
        for line in code.split("\n"):  # the same calls `sliders` finds: none in a comment
            cut = _comment_start(line)
            out.append(_SLIDER.sub(add_id, line[:cut]) + line[cut:])
        return "\n".join(out)

    def learn_code(
        self, kind: str, number: int, attr: str | None, value: str, control: str | None = None
    ) -> str:
        """The mapping for the control learned; `control` its name in code
        when the device says it ("apf[2]", "jckey.cc(7)"), else jcmidi.cc(number)."""
        control = control or f"jcmidi.cc({number})"
        info = self.param(attr or "")
        kind_of = info.get("type", "")
        if not value:  # nothing there yet: the range of the parameter, start in the middle
            if attr in ("pan", "oct"):
                return f"{control}.{attr}()"
            lo, hi = info.get("range") or (0, 1)
            method = {"Hz": "hz", "int": "i"}.get(kind_of, "f")
            return f"{control}.{method}({lo}, {hi})"
        number_value = float(value)
        if attr == "pan":
            return f"{control}.pan(default={value})"
        if attr == "oct":
            return f"{control}.oct(default={value})"
        if info.get("range"):
            lo, hi = info["range"]
            if not min(lo, hi) <= number_value <= max(lo, hi):  # keep the value reachable
                lo, hi = (min(lo, number_value), max(hi, number_value))
                lo, hi = (f"{lo:g}", f"{hi:g}")
        else:
            lo, hi = "0", f"{max(1.0, abs(number_value) * 2):g}"
        method = {"Hz": "hz", "int": "i"}.get(kind_of, "i" if "." not in value else "f")
        if kind_of == "float":
            method = "f"
        return f"{control}.{method}({lo}, {hi}, default={value})"

    # --- linter -----------------------------------------------------------------------

    def lint(self, text: str) -> list[Problem]:
        """Warnings only: they never stop a block from running."""
        blocks = [(first, source, _parsed(source)) for first, source in _blocks(text)]
        # a block that does not parse is left out: the runtime reports syntax errors
        defined: set[str] = set()
        for _first, source, tree in blocks:
            if tree is not None:
                defined |= _defined(source, tree)
        key = (frozenset(defined), frozenset(self.synths), self.renardo_names)
        if key != self._lint_key:  # what one block may use depends on all the others
            self._lint_key, self._problem_cache = key, {}
        problems: list[Problem] = []
        for first, source, tree in blocks:
            if tree is None:
                continue
            if source not in self._problem_cache:
                _keep(self._problem_cache, source, self._block_problems(source, tree, defined))
            shift = first - 1
            for line, start, end, message, other in self._problem_cache[source]:
                text_of = message.format(other + shift) if other else message
                problems.append(Problem(line + shift, start, end, text_of))
        problems += _lonely_afters(text, blocks)
        return sorted(problems, key=lambda p: (p.line, p.start))

    def _block_problems(self, source: str, tree, defined: set[str]) -> list[tuple]:
        """(line, start, end, message, line named in the message or 0) for
        one block, lines counted from its start, columns in characters."""
        lines = source.split("\n")
        found: list[Problem] = []
        # per block: running a player's line again further down is how
        # live coding works, twice in one block is a slip
        players: dict[str, int] = {}
        for node in ast.walk(tree):
            self._check(node, defined, players, found)
            if _is_page_call(node):
                found += _page_twice(node)
        out = []
        for p in found:
            line = lines[p.line - 1]
            end = len(line) if p.end >= 10**6 else _char_col(line, p.end)
            message, _, other = p.message.partition("\0")
            out.append((p.line, _char_col(line, p.start), end, message, int(other or 0)))
        return out

    def _check(self, node, defined: set[str], players: dict[str, int], out: list[Problem]) -> None:  # noqa: C901
        def add(target, message: str) -> None:
            end = target.end_col_offset if target.end_lineno == target.lineno else 10**6
            out.append(Problem(target.lineno, target.col_offset, end, message))

        if isinstance(node, ast.keyword) and node.arg:
            if node.arg in _BAD_ZERO and _is_zero(node.value):
                add(node, f"{node.arg}=0 breaks the filter; use 0.1–1")
            elif node.arg == "att":
                add(node, "att is not a keyword; the attack is atk")
        elif isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name) and target.id in self.synths:
                add(target, f"{target.id} is a synth; this name hides it")
            elif isinstance(target, ast.Name) and target.id in self.renardo_names:
                add(target, f"{target.id} is Renardo's; this name hides it")
            elif isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name):
                if target.attr in _BAD_ZERO and _is_zero(node.value):
                    add(node, f"{target.attr}=0 breaks the filter; use 0.1–1")
                elif target.attr == "att":
                    add(target, "att is not an attribute; the attack is atk")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in _VARS and node.args:
                for value in ast.walk(node.args[0]):
                    if (
                        isinstance(value, ast.Constant)
                        and isinstance(value.value, str)
                        and len(value.value) > 1
                    ):
                        add(value, f"{node.func.id}() splits strings into characters")
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.RShift):
            if isinstance(node.left, ast.Name):
                name = node.left.id
                if name in players and players[name] != node.lineno:
                    # the line number is filled in where the block stands
                    add(node.left, f"{name} is already used in line {{}}\0{players[name]}")
                players.setdefault(name, node.lineno)
            call = _synth_call(node.right)
            if call is not None and synth_name(call) == "play" and call.args:
                first = call.args[0]
                if (
                    isinstance(first, ast.Constant)
                    and isinstance(first.value, str)
                    and _SOUND_FILE.search(first.value)
                ):
                    add(first, "play() plays one sample per character; a file: loop()")
            if call is not None and synth_name(call) not in STRING_SYNTHS and call.args:
                first = call.args[0]
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    add(
                        first,
                        f"{synth_name(call)}() plays degrees (numbers); characters: play(),"
                        " a rest: rest(1)",
                    )
            if call is not None and self.synths:
                synth = synth_name(call)
                if synth in self.synths and is_player_name(synth) and synth not in defined:
                    if isinstance(call.func, ast.Name):  # Renardo made the name a player
                        add(call.func, f'{synth} is a player\'s name: SynthDefs["{synth}"](…)')
                elif (
                    synth not in self.synths
                    and synth not in defined
                    and synth not in NOT_SYNTHDEFS | STRING_SYNTHS
                ):
                    add(call.func, f"unknown synth {synth}")
                self._check_unheard(call, synth, add)

    def _check_unheard(self, call: ast.Call, synth: str, add) -> None:
        unheard = set(self._unheard(synth, [k.arg for k in call.keywords if k.arg]))
        for keyword in call.keywords:
            if keyword.arg in unheard and keyword.arg != "att":  # told above
                add(keyword, f"{keyword.arg}: not in {synth}")


# player targets that are no SynthDef, so no synth list has them:
# MidiOut sends MIDI through sclang (renardo_lib/Midi.py; `midi` is its alias)
NOT_SYNTHDEFS = frozenset({"MidiOut", "midi"})
# what MidiOut sends (ServerManager.get_midi_message): note, velocity from
# amp, sus, channel (from 0); every other keyword stays in Renardo
MIDI_OUT = {"MidiOut": {"channel": 0}, "midi": {"channel": 0}}  # midi: its alias
CHANNEL_HELP = "channel: MIDI channel from 0 · 0 is channel 1, 9 the drums"
# synths whose first argument may be a string: samples by character, a file
STRING_SYNTHS = frozenset({"play", "loop", "stretch", "gsynth"})
_SOUND_FILE = re.compile(r"\.(wav|wave|aiff?|flac)$", re.IGNORECASE)
CACHE_MAX = 2000  # blocks kept per cache; a long set has a few hundred
_trees: dict[str, ast.Module | None] = {}


def _is_page_call(node) -> bool:
    """jcctl.page(…): a page of the controls."""
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "page"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "jcctl"
    )


def _page_twice(call: ast.Call) -> list[Problem]:
    """A parameter is on a page once: each later "b1.lpf" of the same page."""
    seen: set[str] = set()
    out = []
    for keyword in call.keywords:
        if keyword.arg not in ("knobs", "faders") or not isinstance(keyword.value, ast.List):
            continue
        for item in keyword.value.elts:
            if isinstance(item, ast.Constant) and isinstance(item.value, str):
                if item.value in seen:
                    end = item.end_col_offset if item.end_lineno == item.lineno else 10**6
                    message = f"{item.value} is on this page already"
                    out.append(Problem(item.lineno, item.col_offset, end, message))
                seen.add(item.value)
    return out


def _keep(cache: dict, key, value) -> None:
    if len(cache) >= CACHE_MAX:
        cache.clear()
    cache[key] = value


def _parsed(source: str) -> ast.Module | None:
    """The syntax tree of one block (lines counted from its start), None if
    it does not parse. Kept by source text: while someone types, only the
    block under the cursor is new. Nobody may change the tree."""
    if source not in _trees:
        try:
            tree = ast.parse(source)
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            tree = None
        _keep(_trees, source, tree)
    return _trees[source]


_names: dict[str, frozenset[str]] = {}


def _defined(source: str, tree: ast.Module) -> frozenset[str]:
    """The names a block defines."""
    if source not in _names:
        defined = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                defined.add(node.name)
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                defined.add(node.id)
            elif isinstance(node, ast.alias):
                defined.add((node.asname or node.name).split(".")[0])
        _keep(_names, source, frozenset(defined))
    return _names[source]


def _synth_call(node) -> ast.Call | None:
    """The `synth(...)` call right of a `>>`. Methods chained to it are
    stepped over: in `pluck([0, 1]).every(4, "reverse")` it is `pluck(...)`.
    A synth of two letters is written `SynthDefs["fm"](...)` (its name is a
    player's); `synth_name` gives "fm" for it."""
    while isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        node = node.func.value
    if isinstance(node, ast.Call) and synth_name(node):
        return node
    return None


def synth_name(call: ast.Call) -> str:
    """`pluck` of `pluck(...)`, `fm` of `SynthDefs["fm"](...)`, else ""."""
    func = call.func
    if isinstance(func, ast.Name):
        return func.id
    if (
        isinstance(func, ast.Subscript)
        and isinstance(func.value, ast.Name)
        and func.value.id == "SynthDefs"
        and isinstance(func.slice, ast.Constant)
        and isinstance(func.slice.value, str)
    ):
        return func.slice.value
    return ""


def _moved(player: PlayerLine, shift: int) -> PlayerLine:
    sequences = tuple(
        tuple((line + shift, start, end) for line, start, end in steps)
        for steps in player.sequences
    )
    return PlayerLine(
        player.name,
        player.line + shift,
        player.end_line + shift,
        player.start,
        player.end,
        sequences,
    )


def _comment_start(line: str) -> int:
    """Where the comment of a line starts (its length if there is none)."""
    if "#" not in line:
        return len(line)
    quote, skip = "", False
    for i, char in enumerate(line):
        if skip:
            skip = False
        elif char == "\\":
            skip = True
        elif quote:
            quote = "" if char == quote else quote
        elif char in "'\"":
            quote = char
        elif char == "#":
            return i
    return len(line)


def _player_call(name: str, call: ast.Call, lines: list[str], first: int, node) -> PlayerCall:
    """A PlayerCall from the parsed `name >> synth(...)` of a block whose
    first line is `first`."""
    values = {}
    for keyword in call.keywords:
        if not keyword.arg:
            continue
        value = keyword.value
        number = value.operand if isinstance(value, ast.UnaryOp) else value
        plain = (
            isinstance(number, ast.Constant)
            and isinstance(number.value, (int, float))
            and not isinstance(number.value, bool)
            and (number is value or isinstance(value.op, (ast.USub, ast.UAdd)))
        )
        amount = None
        if plain:
            amount = float(number.value) * (
                -1 if number is not value and isinstance(value.op, ast.USub) else 1
            )
        row = lines[value.lineno - 1]
        where = (
            first + value.lineno - 1,
            _char_col(row, value.col_offset),
            _char_col(lines[value.end_lineno - 1], value.end_col_offset),
        )
        values[keyword.arg] = (amount if value.lineno == value.end_lineno else None, where)
    close_row = lines[call.end_lineno - 1]
    close = _char_col(close_row, call.end_col_offset) - 1  # the call's ")"
    rows = [*lines[: call.end_lineno - 1], close_row[:close]]
    while len(rows) > 1 and not rows[-1].strip():
        rows.pop()  # the ")" on a line of its own: append after the last argument
    last = rows[-1].rstrip()
    mode = "open" if last.endswith("(") else "after_comma" if last.endswith(",") else "comma"
    return PlayerCall(
        name,
        synth_name(call),
        first + node.lineno - 1,
        first + node.end_lineno - 1,
        values,
        (first + len(rows) - 1, len(last), mode),
    )


def _char_col(line: str, byte_col: int) -> int:
    """ast counts UTF-8 bytes; the editor counts characters."""
    return byte_col if line.isascii() else len(line.encode("utf-8")[:byte_col].decode("utf-8"))


def string_steps(text: str) -> list[tuple[int, int]] | None:
    """(start, end) of each step in a play string: a character or a bracket
    group. None for layered patterns (`<...>`), which have no single position."""
    steps, i = [], 0
    pairs = {"[": "]", "(": ")", "{": "}"}
    while i < len(text):
        char = text[i]
        if char in "<>":
            return None
        if char in pairs:
            depth, j = 0, i
            while j < len(text):
                depth += (text[j] in pairs) - (text[j] in pairs.values())
                j += 1
                if depth == 0:
                    break
            if depth:
                return None
            steps.append((i, j))
            i = j
        else:
            steps.append((i, i + 1))
            i += 1
    return steps


def _is_zero(node) -> bool:
    return isinstance(node, ast.Constant) and node.value == 0 and node.value is not False


def _blocks(text: str):
    """(first line, source) of every run of non-blank lines."""
    start, lines = None, text.split("\n")
    for i, line in enumerate([*lines, ""]):
        if line.strip():
            start = i if start is None else start
        elif start is not None:
            yield start + 1, "\n".join(lines[start:i])
            start = None
