"""What the editor may ask a language (no Tk).

A backend hands out a `Language`. The base class knows nothing, so an editor
feature simply stays quiet for a backend that does not support it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import macros


@dataclass(frozen=True)
class Item:
    label: str  # shown in the list
    insert: str  # replaces the typed prefix
    detail: str = ""  # shown dimmed next to the label
    kind: str = ""  # "preset": `insert` is "synth/name", the editor puts its sound in


@dataclass(frozen=True)
class Completion:
    start: int  # column where the typed prefix begins
    items: list[Item]
    auto: bool = False  # worth opening without Ctrl+Space


@dataclass(frozen=True)
class Expansion:
    """What a macro before the cursor becomes. From column `start` to the
    cursor (and `after` characters behind it) goes; then `snippet` comes
    there, or `sound` goes into the player call at the cursor as a preset
    does (its keywords set, the call's others kept; "_" its first argument)."""

    start: int
    snippet: str = ""
    sound: dict | None = None
    after: int = 0
    comment: str = ""  # a `# …` line over the statement names it
    learn: bool = False  # MIDI learn behind the `=` instead, where a controller runs


@dataclass(frozen=True)
class Problem:
    line: int  # 1-based
    start: int  # column, 0-based
    end: int  # exclusive
    message: str


@dataclass(frozen=True)
class PlayerLine:
    """A statement that starts a player, and what can light up in it."""

    name: str
    line: int  # 1-based
    end_line: int
    start: int  # columns of the player's name
    end: int
    sequences: tuple = ()  # each: tuple of (line, start, end), one per step


@dataclass(frozen=True)
class PlayerCall:
    """`b1 >> bass([0, 2], lpf=800)`: what the player view needs of a line.

    `values`: name -> (its number, or None when it is no plain number, and
    where it stands: line, start, end columns). `append`: where a new
    `name=value` goes (line, column) and how: "comma" (`, name=v`), "open"
    (right after the "(") or "after_comma" (after a trailing comma: ` name=v,`)."""

    name: str
    synth: str
    line: int  # 1-based, the statement's first and last line
    end_line: int
    values: dict
    append: tuple[int, int, str]


@dataclass(frozen=True)
class SliderCall:
    """`slider(2000, 200, 8000)` within one line; columns, end exclusive."""

    start: int
    end: int
    value_start: int
    value_end: int
    value: str
    lo: str
    hi: str


@dataclass
class Language:
    name: str = "text"
    snippet_dirs: list = field(default_factory=list)
    macros: list = field(default_factory=list)  # macros.Macro, from files

    def tokenizer(self):
        """Its own `tokenize_line` (as highlight.tokenize_line), or None:
        Python's colours."""
        return

    def complete(self, lines: list[str], line: int, col: int) -> Completion | None:
        """Suggestions at the cursor (`line` 1-based, `col` 0-based)."""
        return None

    def hint(self, line_text: str, col: int) -> str:
        """Status-line help for what is under the cursor."""
        return ""

    def template(self, line_text: str, col: int) -> tuple[int, str] | None:
        """(start column, snippet) to replace the text before the cursor on Tab."""
        return None

    def expand(
        self, row: str, col: int, scale=None, text: str = "", line: int = 0
    ) -> Expansion | None:
        """The macro before the cursor (`:lin200-4000/16`, Tab) or None.
        `scale(name)`: (steps, root, octave) of a scale, for those that need it;
        `text` and `line` (1-based): the document, for what a macro takes from it."""
        found = macros.match(self.macros, row[:col])
        if found is None:
            return None
        macro, start, values = found
        return Expansion(start, macros.fill(macro.body, self.line_values(text, line) | values))

    def line_values(self, text: str, line: int) -> dict[str, str]:
        """What a macro file can name besides its trigger's fields
        (`{player}`, `{synth}`, `{next_player}`): taken from the document."""
        return {}

    def lint(self, text: str) -> list[Problem]:
        return []

    def player_name(self, synth: str, text: str) -> str:
        """A free player name that suits the synth."""
        return "p1"

    def help(self, word: str) -> str:
        """A few lines about a name: parameter, synth, effect, scale, …"""
        return ""

    def fix(self, error_type: str, message: str, code: str = "") -> str:
        """A short suggestion for an error raised by `code`, or ""."""
        return ""

    def players(self, text: str) -> list[PlayerLine]:
        """Player statements, for the gutter and for lighting up notes."""
        return []

    def live_target(self, text: str, line: int, col: int) -> tuple[str, str] | None:
        """(player, attribute) if the number at the cursor is that attribute's
        whole value, so it can be changed without running the block again."""
        return None

    def unheard(self, call: PlayerCall) -> list[str]:
        """The parameters of `call` that neither its synth nor an effect knows."""
        return []

    def unheard_names(self, synth: str, names: list[str]) -> list[str]:
        """Those of `names` that `synth` does not hear (none where it is not known)."""
        return []

    def player_call(self, text: str, line: int) -> PlayerCall | None:
        """The player statement that covers `line`, for the player view."""
        return None

    def synth_params(self, synth: str) -> list:
        """[name, default] of a synth's own arguments, in their order."""
        return []

    def value_range(self, line_text: str, start: int) -> tuple[float, float, bool] | None:
        """(lowest, highest, whole numbers only) that make sense for the
        number starting at column `start`, if the language knows what the
        number is for."""
        return None

    def sliders(self, line_text: str) -> list[SliderCall]:
        return []

    def with_slider_ids(self, code: str, ids: list[str]) -> str:
        """The code to run: every slider call gets its id, in order."""
        return code

    def learn_code(
        self, kind: str, number: int, attr: str | None, value: str, control: str | None = None
    ) -> str:
        """Code that puts a learned controller knob or fader in place of a number."""
        return value


AUTO_CHARS = 1  # letters typed before the completion list opens by itself
AUTO_CHOICES = ("off", "1", "2", "3")


def in_string(before: str) -> bool:
    """Is the end of `before` (a line up to the cursor) inside a string?
    Play patterns such as "x-o-" must not pop up completions."""
    quote, i = "", 0
    while i < len(before):
        char = before[i]
        if quote:
            if char == "\\":
                i += 1
            elif char == quote:
                quote = ""
        elif char in "'\"":
            quote = char
        elif char == "#":
            return False  # a comment: not a string (and no completion anyway)
        i += 1
    return bool(quote)


def opens_by_itself(typed: str, wanted: bool, min_chars: int) -> bool:
    """The list opens without Ctrl+Space once something is typed: at the
    first character where the language wants it (a synth after >>, …), else
    once `min_chars` letters of a name are typed (0: never)."""
    if not typed:
        return False
    if wanted:
        return True
    word = typed[:1].isalpha() or typed[:1] == "_"
    return min_chars > 0 and word and len(typed) >= min_chars


def sounding_lines(players: list, started: dict[str, int]) -> dict[str, object]:
    """Which line's player a note belongs to, by name: the line that was run
    last (`started`: name -> line), else the last line with that name, as
    Renardo keeps only one player per name."""
    out = {player.name: player for player in players}  # the last line of each name
    for player in players:
        if started.get(player.name) == player.line:  # the line that was run, if still there
            out[player.name] = player
    return out
