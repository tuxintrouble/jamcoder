"""Presets: a synth's sound under a name (no Tk). A preset is the keywords
of a player line that make its sound, `amp=0.8, sus=2, lpf=1200, room=0.4`,
effects, `sus` and `oct` among them; the notes and the rhythm (`dur`,
`delay` …, see KEEP) stay the line's own, and an effect that is off (0)
is not kept. Put into a line, a preset is written out there as ordinary
keywords; it sets the values it names, everything else the line has (an
effect the preset does not use, too) stays.

Kept as JSON, a file per synth: `<config>/presets/<synth>.json`,
`{"name": {"amp": "0.8", …}}` (values as code text). JamCoder brings a few
in `preset_files/`; one's own of the same name wins.

A drum pattern is the sound of `play`: its presets keep the first argument
too, under FIRST (`play:house`). `effects.json` holds presets of any
synth, effects only (`:dub`).
"""

from __future__ import annotations

import ast
import json
import re
from collections.abc import Callable
from pathlib import Path

from . import documents
from . import piano_edit as pe

BUILTIN_DIR = Path(__file__).with_name("preset_files")
# not the sound: the line's notes, rhythm and place stay when a preset comes
FIRST = "_"  # a preset's first argument: the pattern of a PATTERN_SYNTHS line
PATTERN_SYNTHS = ("play",)
EFFECTS = "effects"  # presets of no synth: `:dub` in any player call
KEEP = ("dur", "delay", "scale", "root", "degree", "bpm", "amplify", "sample", "spack", "dock")


def load(directory: Path | None) -> dict[str, dict[str, dict[str, str]]]:
    """{synth: {name: {keyword: code}}}: the built-in ones, then one's own;
    a name of one's own set to null hides the built-in one."""
    out: dict[str, dict[str, dict[str, str]]] = {}
    for folder in (BUILTIN_DIR, directory):
        if folder is None:
            continue
        try:
            files = sorted(Path(folder).glob("*.json"))
        except OSError:
            continue
        for path in files:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, ValueError):
                continue
            if not isinstance(data, dict):
                continue
            for name, sound in data.items():
                if sound is None and folder is directory:
                    out.get(path.stem, {}).pop(str(name), None)
                elif isinstance(sound, dict):
                    out.setdefault(path.stem, {})[str(name)] = {
                        str(k): str(v) for k, v in sound.items()
                    }
    return out


def own_file(directory: Path, synth: str) -> Path:
    """The file of the synth's own presets; made (with the built-in ones in
    it, to change) if there is none yet."""
    path = Path(directory) / f"{synth}.json"
    if not path.exists():
        builtin = load(None).get(synth, {})
        documents.write_file(path, json.dumps(builtin, indent=2) + "\n")
    return path


def save(directory: Path, synth: str, name: str, sound: dict[str, str]) -> str:
    """Keep `sound` as `name` among the synth's own presets; the name used."""
    name = re.sub(r"[^\w-]+", "_", name.strip()) or "default"  # p1 >> pluck:name
    path = Path(directory) / f"{synth}.json"
    try:
        mine = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(mine, dict):
            mine = {}
    except (OSError, UnicodeDecodeError, ValueError):
        mine = {}
    mine[name] = sound
    documents.write_file(path, json.dumps(mine, indent=2) + "\n")
    return name


def text(sound: dict[str, str]) -> str:
    """`amp=0.8, sus=2` (a pattern first: `"x-o-", amp=0.8`)"""
    return ", ".join(v if k == FIRST else f"{k}={v}" for k, v in sound.items())


def snippet(sound: dict[str, str], first: int = 1) -> str:
    """The keywords with each value a tab stop, numbered from `first` (not
    the pattern: see FIRST)."""
    keys = [(k, v) for k, v in sound.items() if k != FIRST]
    return ", ".join(f"{k}=${{{n}:{v.replace('}', '')}}}" for n, (k, v) in enumerate(keys, first))


def keywords(text: str) -> dict[str, str] | None:
    """`lpf=800, room=0.4` as {name: code}; None if it is not such code."""
    source = f"f({text})"
    try:
        call = ast.parse(source, mode="eval").body
    except SyntaxError:
        return None
    if not isinstance(call, ast.Call) or call.args or any(k.arg is None for k in call.keywords):
        return None
    return {k.arg: ast.get_source_segment(source, k.value) or "" for k in call.keywords}


def merged(text: str, sound: dict[str, str], drop=()) -> str:
    """The keywords `text` with a preset's: its values set, the others kept;
    those in `drop` not taken from it."""
    have = keywords(text) or {}
    new = {k: v for k, v in sound.items() if k not in drop}
    return ", ".join(f"{k}={v}" for k, v in {**{k: v for k, v in have.items() if k not in new},
                                             **new}.items())  # fmt: skip


def heard(text: str, unheard: Callable[[list[str]], list[str]]) -> str:
    """The keywords `text` without those `unheard(names)` names (what the
    synth played does not hear); as it is if it is not such code."""
    have = keywords(text)
    gone = set(unheard(list(have))) if have else set()
    if not gone:
        return text
    return ", ".join(f"{k}={v}" for k, v in have.items() if k not in gone)


def find(code: str, line: int) -> pe.MelodyCall | None:
    """The player statement over `line`, of any synth."""
    return pe.find(code, line, skip=())


def of_line(code: str, call: pe.MelodyCall, effects=()) -> dict[str, str]:
    """The line's sound: its keywords but those of KEEP, as written; of the
    `effects` only those in use (not 0)."""
    lines = code.split("\n")
    out = {}
    first = call.degrees
    if call.synth in PATTERN_SYNTHS and first is not None and first.line == call.line:
        out[FIRST] = lines[first.line - 1][first.start : first.end]
    for key in call.keywords:
        if key in KEEP:
            continue
        value = call.keywords[key].value
        if (
            key in effects
            and value is not None
            and not isinstance(value, (list, tuple))
            and (value == 0)
        ):
            continue
        line, start = call.key_at[key]
        arg = call.keywords[key]
        if arg.end_line != line:  # a value over several lines: as one
            parts = [lines[line - 1][start:]] + lines[line : arg.end_line - 1]
            parts.append(lines[arg.end_line - 1][: arg.end])
            raw = " ".join(p.strip() for p in parts)
        else:
            raw = lines[line - 1][start : arg.end]
        out[key] = re.sub(r"\s+", " ", raw.split("=", 1)[1].strip())
    return out


def without(
    code: str, line: int, names, pattern: str | None = None
) -> tuple[int, int, str, tuple[int, int]] | None:
    """(first line, last line, their new text, place for the new keywords):
    the statement over `line` with the keywords `names` taken out; with
    `pattern`, that as its first argument."""
    call = find(code, line)
    if call is None:
        return None
    first, last = call.line, call.end_line
    until = last  # the new text may have fewer lines
    lines = code.split("\n")
    while True:  # one keyword at a time: their commas would overlap
        gone = [k for k in call.keywords if k in names]
        if not gone:
            break
        key = gone[-1]
        row, start = call.key_at[key]
        arg = call.keywords[key]
        if arg.end_line != row:  # a value over several lines: as one
            bottom = arg.end_line
            lines[row - 1 : bottom] = [lines[row - 1][:start] + lines[bottom - 1][arg.end :]]
            last -= bottom - row
            tail = re.match(r"\s*,[ \t]*", lines[row - 1][start:])
            end = start + (tail.end() if tail else 0)
        else:
            row, start, end, _ = pe._without(lines, call, key)
        lines[row - 1] = lines[row - 1][:start] + lines[row - 1][end:]
        if not lines[row - 1].strip():  # it had the line to itself: a blank one ends a block
            del lines[row - 1]
            last -= 1
        call = find("\n".join(lines), line)
        if call is None:
            return None
    arg = call.degrees
    if pattern is not None and arg is not None:
        row = lines[arg.line - 1]
        if arg.end <= len(row) and arg.end > arg.start:
            lines[arg.line - 1] = row[: arg.start] + pattern + row[arg.end :]
            call = find("\n".join(lines), line)
            if call is None:
                return None
    end = call.close
    ends = [(a.end_line, a.end) for a in (call.degrees, *call.keywords.values()) if a is not None]
    if ends and not lines[end[0] - 1][: end[1]].strip():  # `)` alone: a comma before it
        row, col = max(ends)
        if not lines[row - 1][col:].lstrip().startswith(","):
            lines[row - 1] = lines[row - 1][:col] + "," + lines[row - 1][col:]
    return first, until, "\n".join(lines[first - 1 : last]), end


def own_lines(above: str, sound: dict[str, str]) -> str:
    """The keywords (tab stops, as `snippet`) for a `)` that stands alone:
    a line each, indented as the line `above` it."""
    indent = re.match(r"\s*", above).group()
    if above.rstrip().endswith("("):
        indent += "    "
    parts = [snippet({k: v}, n) for n, (k, v) in enumerate(sound.items(), 1)]
    return "".join(f"{indent}{part},\n" for part in parts)


def joined(before: str) -> str:
    """What goes between the text before `)` and the new keywords."""
    stripped = before.rstrip()
    if stripped.endswith("("):
        return ""
    if stripped.endswith(","):
        return "" if before.endswith(" ") else " "
    return ", "
