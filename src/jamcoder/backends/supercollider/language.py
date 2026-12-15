"""SuperCollider code in the editor (.scd): colours, completion, hints, a
bracket check. Pure text logic, no Tk.

The UGens and their arguments come from `ugens.json`, which
scripts/make_ugens.py asks sclang for.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from functools import cache
from pathlib import Path

from ...highlight import START, State, Token
from ...language import Completion, Item, Language, Problem

UGENS_FILE = Path(__file__).with_name("ugens.json")
RATES = ("ar", "kr", "ir", "new")
KEYWORDS = frozenset(
    [
        "arg",
        "var",
        "classvar",
        "const",
        "this",
        "super",
        "thisProcess",
        "thisThread",
        "thisFunction",
        "nil",
        "true",
        "false",
        "inf",
        "pi",
        "if",
        "while",
        "do",
        "collect",
    ]
)
# what a Renardo synth gets: its bus, the note's length and the like
RENARDO_ARGS = [
    "amp",
    "sus",
    "pan",
    "freq",
    "vib",
    "fmod",
    "rate",
    "bus",
    "blur",
    "beat_dur",
    "atk",
    "decay",
    "rel",
    "peak",
    "level",
]
# Env's makers, besides Env.new
ENV_METHODS = {
    "perc": "attackTime: 0.01, releaseTime: 1.0, level: 1.0, curve: -4.0",
    "adsr": "attackTime: 0.01, decayTime: 0.3, sustainLevel: 0.5, releaseTime: 1.0",
    "asr": "attackTime: 0.01, sustainLevel: 1.0, releaseTime: 1.0, curve: -4.0",
    "linen": "attackTime: 0.01, sustainTime: 1.0, releaseTime: 1.0, level: 1.0",
    "sine": "dur: 1.0, level: 1.0",
    "triangle": "dur: 1.0, level: 1.0",
}

_TOKEN = re.compile(
    r"""
      (?P<line_comment>//.*)
    | (?P<block_comment>/\*)
    | (?P<string>")
    | (?P<symbol>\\\w+|'(?:\\.|[^\\'])*')
    | (?P<char>\$\\?.)
    | (?P<number>(?<![\w.])(?:\d+r[0-9a-zA-Z.]+|\d+(?:\.\d+)?(?:e[+-]?\d+)?(?:pi)?))
    | (?P<env>~\w+)
    | (?P<keyarg>\b[a-z]\w*(?=:(?!:)))
    | (?P<name>[A-Za-z_]\w*)
    """,
    re.VERBOSE,
)
_STRING_END = re.compile(r'(?:\\.|[^\\"])*"')
_COMMENT_MARK = re.compile(r"/\*|\*/")
_CALL = re.compile(r"\b([A-Z]\w*)\.(\w+)\s*\(\Z")
_WORD = re.compile(r"\b[a-z_]\w*")


@cache
def ugens() -> dict:
    """{name: {"ar": [[arg, default], …], "kr": …, "plugin": bool}}."""
    try:
        return json.loads(UGENS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def tokenize_line(  # noqa: C901
    line: str, state: State = START, synths: Iterable[str] = ()
) -> tuple[list[Token], State]:
    """Tokens of one line of SuperCollider and the state for the next line:
    State.quote is '"' in a string, "/*" in a comment (State.depth: how
    deep, they nest)."""
    tokens: list[Token] = []
    pos = 0
    quote, depth = state.quote, state.depth
    if quote == "/*":
        pos, depth = _comment_end(line, 0, depth)
        tokens.append(Token(0, pos, "comment"))
        if depth:
            return tokens, State("/*", depth)
        quote = ""
    elif quote == '"':
        end = _STRING_END.match(line)
        if end is None:
            return [Token(0, len(line), "string")] if line else [], state
        pos = end.end()
        tokens.append(Token(0, pos, "string"))
        quote = ""
    known = ugens()
    while True:
        match = _TOKEN.search(line, pos)
        if match is None:
            break
        kind, start, pos = match.lastgroup, match.start(), match.end()
        if kind == "line_comment":
            tokens.append(Token(start, pos, "comment"))
            break
        if kind == "block_comment":
            pos, depth = _comment_end(line, pos, 1)
            tokens.append(Token(start, pos, "comment"))
            if depth:
                return tokens, State("/*", depth)
        elif kind == "string":
            end = _STRING_END.match(line, pos)
            if end is None:
                tokens.append(Token(start, len(line), "string"))
                return tokens, State('"', 0)
            pos = end.end()
            tokens.append(Token(start, pos, "string"))
        elif kind in ("symbol", "char"):
            tokens.append(Token(start, pos, "synth"))
        elif kind == "number":
            tokens.append(Token(start, pos, "number"))
        elif kind == "env":
            tokens.append(Token(start, pos, "player"))
        elif kind == "keyarg":
            tokens.append(Token(start, pos, "param"))
        else:
            name = match.group()
            if name in KEYWORDS:
                tokens.append(Token(start, pos, "keyword"))
            elif name in known:
                tokens.append(Token(start, pos, "builtin"))
            elif name[0].isupper():
                tokens.append(Token(start, pos, "renardo"))
    return tokens, State()


def _comment_end(line: str, pos: int, depth: int) -> tuple[int, int]:
    """Where a /* comment that is `depth` deep ends in the line (its length
    if not), and how deep it still is there."""
    for mark in _COMMENT_MARK.finditer(line, pos):
        depth += 1 if mark.group() == "/*" else -1
        if depth == 0:
            return mark.end(), 0
    return len(line), depth


def _rank(prefix: str, names) -> list[str]:
    prefix = prefix.lower()
    starts = [n for n in names if n.lower().startswith(prefix)]
    inside = [n for n in names if prefix in n.lower() and n not in starts] if prefix else []
    return starts + inside


def signature(name: str, rate: str) -> str:
    """`SinOsc.ar(freq: 440.0, phase: 0.0, mul: 1.0, add: 0.0)`, or ""."""
    if name == "Env" and rate in ENV_METHODS:
        return f"Env.{rate}({ENV_METHODS[rate]})"
    args = ugens().get(name, {}).get(rate)
    if args is None:
        return ""
    return f"{name}.{rate}(" + ", ".join(f"{a}: {d}" for a, d in args) + ")"


def _open_call(before: str) -> tuple[int, str, str] | None:
    """The innermost unclosed `Name.rate(` before the cursor: (its column,
    name, rate)."""
    depth = 0
    for i in range(len(before) - 1, -1, -1):
        char = before[i]
        if char in ")]}":
            depth += 1
        elif char in "([{":
            if depth:
                depth -= 1
            elif char == "(":
                found = _CALL.search(before[: i + 1])
                return (i, found.group(1), found.group(2)) if found else None
            # in a list or a function: look further out
    return None


class SuperColliderLanguage(Language):
    """Colours, completion and hints for .scd files."""

    def __init__(self) -> None:
        super().__init__(name="supercollider")

    def tokenizer(self):
        return tokenize_line

    def complete(self, lines: list[str], line: int, col: int) -> Completion | None:
        text = lines[line - 1] if 0 < line <= len(lines) else ""
        before = text[:col]
        if "//" in before:
            return None
        prefix = re.search(r"\w*\Z", before).group()
        start = col - len(prefix)
        head = before[:start]
        known = ugens()
        dotted = re.search(r"\b([A-Z]\w*)\.\Z", head)
        if dotted:  # SinOsc.  Env.
            name = dotted.group(1)
            rates = [r for r in RATES if r in known.get(name, {})]
            if name == "Env":
                rates += list(ENV_METHODS)
            items = [Item(r, f"{r}(", signature(name, r)) for r in _rank(prefix, rates)]
            return Completion(start, items, auto=True) if items else None
        context = "\n".join(lines[: line - 1] + [head])
        call = _open_call(context)
        if call is not None and re.search(r"[(,]\s*\Z", head.rstrip() or context):
            _col, name, rate = call
            args = known.get(name, {}).get(rate) or []
            items = [Item(a, f"{a}: ", d) for a, d in args if a.lower().startswith(prefix.lower())]
            if items:
                return Completion(start, items, auto=True)
        if not prefix:
            return None
        if prefix[0].isupper():
            names = _rank(prefix, sorted(known))[:60]
            items = [Item(n, n, "plugin" if known[n].get("plugin") else "") for n in names]
            return Completion(start, items, auto=len(prefix) >= 2) if items else None
        words = set(KEYWORDS) | set(RENARDO_ARGS)
        for other in lines:
            words.update(_WORD.findall(other))
        words.discard(prefix)
        items = [Item(w, w) for w in _rank(prefix, sorted(words))[:50]]
        return Completion(start, items) if items else None

    def hint(self, line_text: str, col: int) -> str:
        """The UGen call the cursor is in: its arguments and defaults."""
        call = _open_call(line_text[:col])
        if call is not None:
            return signature(call[1], call[2])
        word = re.search(r"\b([A-Z]\w*)(?:\.(\w*))?\w*\Z", line_text[:col])
        if word and word.group(1) in ugens():
            name = word.group(1)
            rate = word.group(2) or next((r for r in RATES if r in ugens()[name]), "")
            return signature(name, rate) or name
        return ""

    def help(self, word: str) -> str:
        found = ugens().get(word)
        if found is None:
            return ""
        lines = [signature(word, r) for r in RATES if r in found]
        if found.get("plugin"):
            lines.append("from the sc3-plugins")
        return "\n".join(lines)

    def lint(self, text: str) -> list[Problem]:
        """Brackets that do not close or close what is not open."""
        problems: list[Problem] = []
        stack: list[tuple[str, int, int]] = []
        state = State()
        pairs = {")": "(", "]": "[", "}": "{"}
        for number, line in enumerate(text.split("\n"), start=1):
            tokens, state_after = tokenize_line(line, state)
            skip = [(t.start, t.end) for t in tokens if t.tag in ("comment", "string", "synth")]
            for col, char in enumerate(line):
                if char not in "([{)]}" or any(a <= col < b for a, b in skip):
                    continue
                if char in "([{":
                    stack.append((char, number, col))
                elif any(open_ == pairs[char] for open_, _, _ in stack):
                    # what was opened after its partner is where the mistake
                    # is: a ")" missing on line 11 shows on line 11, not at
                    # the "})" of the last line
                    while stack[-1][0] != pairs[char]:
                        ch, n, c = stack.pop()
                        problems.append(Problem(n, c, c + 1, f"'{ch}' is never closed"))
                    stack.pop()
                else:
                    problems.append(Problem(number, col, col + 1, f"'{char}' closes nothing"))
            state = state_after
        problems += [Problem(n, c, c + 1, f"'{ch}' is never closed") for ch, n, c in stack]
        return sorted(problems, key=lambda p: (p.line, p.start))


def synth_name(text: str) -> str | None:
    r"""The name in `SynthDef(\name, …)` or `SynthDef.new(\name, …)`."""
    found = re.search(r"SynthDef(?:\.new)?\s*\(\s*(?:\\(\w+)|['\"](\w+)['\"])", text)
    return (found.group(1) or found.group(2)) if found else None


TEMPLATE = """// {name}: a synth of your own. Ctrl+Enter loads it,
// then it plays like Renardo's: p1 >> {name}([0, 2, 4])
SynthDef.new(\\{name}, {{
    |amp=1, sus=1, pan=0, freq=0, vib=0, fmod=0, rate=0,
     bus=0, blur=1, beat_dur=1,
     atk=0.01, decay=0.01, rel=0.01, peak=1, level=0.8|
    var osc, env;
    sus = sus * blur;
    freq = In.kr(bus, 1);  // the note's pitch, from Renardo
    freq = [freq, freq + fmod];
    osc = Saw.ar(freq) + SinOsc.ar(freq / 2, mul: 0.5);
    osc = RLPF.ar(osc, freq * 4, 0.3);
    env = EnvGen.ar(Env.perc(atk, sus * 2));
    osc = osc * env * amp * 0.2;
    osc = Mix(osc) * 0.5;
    osc = Pan2.ar(osc, pan);
    ReplaceOut.ar(bus, osc)
}}).add;
"""


_ERROR_AT = re.compile(r"line (\d+) char (\d+)")


def sclang_error(lines: list[str]) -> tuple[str, int, int] | None:
    """The first error sclang printed in `lines` (its log): (message, line,
    column), line 0 when it named none."""
    for i, text in enumerate(lines):
        if text.lstrip().startswith("ERROR:"):
            message = text.strip()[len("ERROR:") :].strip()
            for after in lines[i + 1 : i + 4]:
                found = _ERROR_AT.search(after)
                if found:
                    return message, int(found.group(1)), int(found.group(2))
            return message, 0, 0
    return None
