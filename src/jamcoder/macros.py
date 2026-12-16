"""Editor macros (no Tk): a word typed with `:`, then Tab, becomes code.

Every macro starts with `:` where Python code can have none (after `=`,
`(`, `,`): `lpf=:knob`, `[0, :Am7]`, `:dub` are no variables, as
`pluck:soft` is none. The language brings its own (see
the backend's `expand`); these are the ones written as files, a snippet
with a trigger:

    # lin: a sweep between two values
    # trigger: lin{lo}-{hi}/{bars}
    linvar([{lo}, {hi}], ${1:{bars}})

`:lin200-4000/16` + Tab becomes `linvar([200, 4000], 16)`. A `{name}` in
the trigger takes a word or a number, the body gets it where it names it;
`${1:…}` are tab stops as in snippets. JamCoder brings a few in
`macro_files/`; one's own are in `<config>/macros/`, one of the same name
wins.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from pathlib import Path

from . import documents

BUILTIN_DIR = Path(__file__).with_name("macro_files")
SIGIL = ":"
_HEAD = re.compile(r"#\s*([\w-]+)\s*:\s*(.*)$")
_TRIGGER = re.compile(r"#\s*trigger\s*:\s*(\S+)\s*$")
_FIELD = re.compile(r"\{(\w+)\}")
_VALUE = r"-?[\w.]+?"


@dataclass(frozen=True)
class Macro:
    name: str
    description: str
    trigger: str  # without the $: `lin:{lo}-{hi}/{bars}`
    body: str
    path: Path | None = None

    @property
    def head(self) -> str:
        """The trigger up to its first field: what is typed before any value."""
        return self.trigger.split("{", 1)[0]


def parse_file(name: str, text: str) -> Macro | None:
    """A macro file; None without a `# trigger:` line."""
    lines = text.split("\n")
    title, description, trigger = name, "", None
    while lines and lines[0].startswith("#"):
        line = lines.pop(0)
        if found := _TRIGGER.match(line):
            trigger = found.group(1).removeprefix(SIGIL)
        elif found := _HEAD.match(line):
            title, description = found.group(1), found.group(2).strip()
    if not trigger:
        return None
    return Macro(title, description, trigger, "\n".join(lines).strip("\n"))


def load(directories) -> list[Macro]:
    """All macro files; a later directory replaces a macro of the same name."""
    found: dict[str, Macro] = {}
    for directory in directories:
        if directory is None:
            continue
        try:
            files = sorted(Path(directory).glob("*.py"))
        except OSError:
            continue
        for path in files:
            try:
                macro = parse_file(path.stem, path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError):
                continue
            if macro is not None:
                found[macro.name] = replace(macro, path=path)
    return sorted(found.values(), key=lambda m: m.name.lower())


def pattern(trigger: str) -> re.Pattern:
    """`lin{lo}-{hi}` as a regex for the end of the text before the cursor."""
    parts, pos = [], 0
    for field in _FIELD.finditer(trigger):
        parts.append(re.escape(trigger[pos : field.start()]))
        parts.append(f"(?P<{field.group(1)}>{_VALUE})")
        pos = field.end()
    parts.append(re.escape(trigger[pos:]))
    return re.compile(r"(?<![\w:])" + re.escape(SIGIL) + "".join(parts) + r"\Z")


def match(macros: list[Macro], before: str) -> tuple[Macro, int, dict[str, str]] | None:
    """(macro, column of its `:`, its values) for the text before the cursor."""
    for macro in macros:
        found = pattern(macro.trigger).search(before)
        if found:
            return macro, found.start(), found.groupdict()
    return None


def fill(body: str, values: dict[str, str]) -> str:
    """The body with `{name}` as the value of that name; other braces stay."""
    return _FIELD.sub(lambda m: values.get(m.group(1), m.group(0)), body)


NEW_TEXT = """# {name}: what it does
# trigger: {name}{{value}}
print({{value}})
"""


def file_text(macro: Macro) -> str:
    head = f"# {macro.name}: {macro.description}" if macro.description else f"# {macro.name}:"
    return f"{head}\n# trigger: {macro.trigger}\n{macro.body}\n"


def create(directory: Path, name: str) -> Path:
    """A new macro file of one's own (an example to change); one there is kept."""
    stem = re.sub(r"[^\w-]+", "_", name.strip()).strip("_") or "macro"
    path = Path(directory) / f"{stem}.py"
    if not path.exists():
        documents.write_file(path, NEW_TEXT.format(name=stem))
    return path


def own_copy(macro: Macro, directory: Path) -> Path:
    """The file to edit: the macro's own, or a copy of a built-in one in
    `directory`, which replaces the built-in one from then on."""
    directory = Path(directory)
    if macro.path is not None and macro.path.parent.resolve() == directory.resolve():
        return macro.path
    path = directory / f"{macro.path.stem if macro.path else macro.name}.py"
    if not path.exists():
        documents.write_file(path, file_text(macro))
    return path
