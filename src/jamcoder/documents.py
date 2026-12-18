"""Files, titles and autosave backups (no Tk, unit-tested).

Autosave never touches the user's file: every few seconds the editor writes
changed buffers to a backup directory. A backup is removed when its buffer is
saved or closed cleanly, so a leftover backup means the IDE did not exit
normally and the text can be restored.
"""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import shutil
from dataclasses import dataclass
from pathlib import Path

from . import paths

try:
    import fcntl
except ImportError:  # not on Windows
    fcntl = None

AUTOSAVE_SECONDS = 5
FONT_MIN, FONT_MAX, FONT_DEFAULT = 7, 48, 13
_UNTITLED = re.compile(r"untitled-(\d+)\.py\Z")


def default_autosave_dir() -> Path:
    return paths.user_dir("state") / "autosave"


def clamp_font(size) -> int:
    try:
        size = int(size)
    except (TypeError, ValueError):
        size = FONT_DEFAULT
    return max(FONT_MIN, min(FONT_MAX, size))


@dataclass
class Document:
    path: Path | None = None
    number: int = 1  # for untitled documents, 1-based
    dirty: bool = False
    backed_up: bool = True  # False while there are changes newer than the backup
    encoding: str = "utf-8"  # as the file was read, so saving does not change it
    newline: str = "\n"
    text: bool = False  # File > New text file: plain text until saved as code

    @property
    def name(self) -> str:
        if self.path:
            return self.path.name
        return f"untitled {self.number}" + (".txt" if self.text else "")

    @property
    def title(self) -> str:
        return self.name + (" •" if self.dirty else "")

    def backup_path(self, directory: Path) -> Path:
        if self.path is None:
            return directory / f"untitled-{self.number}.py"
        digest = hashlib.sha1(str(self.path.resolve()).encode()).hexdigest()[:10]
        return directory / f"{digest}-{self.path.name}"


def decode(data: bytes) -> tuple[str, str, str]:
    """(text, encoding, newline) of a file's bytes. Not UTF-8 means Latin-1:
    that reads any byte, and writing it back gives the same bytes again."""
    try:
        text, encoding = data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        text, encoding = data.decode("latin-1"), "latin-1"
    newline = "\r\n" if "\r\n" in text else "\n"
    return text.replace("\r\n", "\n"), encoding, newline


def read_file(path: Path) -> str:
    return decode(Path(path).read_bytes())[0]


def read_document(path: Path) -> tuple[Document, str]:
    """A file as a document that remembers encoding and line ends."""
    text, encoding, newline = decode(Path(path).read_bytes())
    return Document(path=Path(path), encoding=encoding, newline=newline), text


def write_file(path: Path, text: str, encoding: str = "utf-8", newline: str = "\n") -> None:
    """Write through a temp file, so a crash never leaves half a file. The
    file keeps its permissions. Where no temp file can be made (a writable
    file in a read-only folder) the file is written in place."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if newline != "\n":
        text = text.replace("\n", newline)
    try:
        data = text.encode(encoding)
    except UnicodeEncodeError:  # a character the old encoding does not have
        data = text.encode("utf-8")
    tmp = path.with_name(f".{path.name}.tmp")
    try:
        tmp.write_bytes(data)
    except OSError:
        if not path.exists():
            raise
        path.write_bytes(data)
        return
    try:
        if path.exists():
            shutil.copymode(path, tmp)
        os.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise


class Instance:
    """One running IDE's own folder for the backups of untitled documents.

    Two IDEs at once would otherwise share `untitled-1.py`, and the second
    would take the first one's text for a leftover and delete it on exit.
    The folder is held by a file lock, so a folder without a lock belongs
    to an IDE that is gone, whatever happened to its process id.
    """

    PREFIX = "instance-"

    def __init__(self, base: Path) -> None:
        self.base = Path(base)
        self.dir = self.base  # until claimed: the shared folder, as before
        self._lock = None

    def claim(self) -> None:
        own = self.base / f"{self.PREFIX}{os.getpid()}-{secrets.token_hex(3)}"
        try:
            own.mkdir(parents=True, exist_ok=True)
            self._lock = _locked(own)
            self.dir = own
        except OSError:
            self.dir = self.base

    def orphans(self) -> list[Path]:
        """Untitled backups nobody owns any more: from folders of IDEs that
        are gone, and loose ones from before there were folders."""
        found = _untitled_in(self.base)
        try:
            folders = sorted(p for p in self.base.iterdir() if p.name.startswith(self.PREFIX))
        except OSError:
            folders = []
        for folder in folders:
            if folder == self.dir or not folder.is_dir():
                continue
            try:
                lock = _locked(folder)
            except OSError:
                continue  # its IDE is running
            found += _untitled_in(folder)
            if lock is not None:
                lock.close()
        return found

    def discard(self, path: Path) -> None:
        """Remove a recovered backup, and its folder once that is empty."""
        path.unlink(missing_ok=True)
        if path.parent != self.base and path.parent != self.dir:
            (path.parent / "lock").unlink(missing_ok=True)
            try:
                path.parent.rmdir()
            except OSError:
                pass

    def release(self) -> None:
        if self._lock is not None:
            self._lock.close()
            self._lock = None
        if self.dir != self.base:
            (self.dir / "lock").unlink(missing_ok=True)
            try:
                self.dir.rmdir()
            except OSError:
                pass  # backups left on purpose (a crash is being simulated, or real)


def _locked(folder: Path):
    """The folder's lock, held. OSError if another IDE holds it."""
    handle = open(folder / "lock", "a+")  # noqa: SIM115 - kept open on purpose
    if fcntl is None:
        return handle
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        raise
    return handle


def _untitled_in(folder: Path) -> list[Path]:
    try:
        return sorted(p for p in Path(folder).iterdir() if _UNTITLED.match(p.name))
    except OSError:
        return []


def write_backup(doc: Document, text: str, directory: Path) -> Path | None:
    """Back up a dirty document. Returns the path, or None if nothing to do."""
    if not doc.dirty or doc.backed_up:
        return None
    path = doc.backup_path(directory)
    write_file(path, text)
    doc.backed_up = True
    return path


def remove_backup(doc: Document, directory: Path) -> None:
    try:
        doc.backup_path(directory).unlink()
    except OSError:
        pass
    doc.backed_up = True


def load_backup(doc: Document, text: str, directory: Path) -> str | None:
    """The backup's text if one exists and differs from `text`."""
    try:
        backup = read_file(doc.backup_path(directory))
    except OSError:
        return None
    return backup if backup != text else None


RECENT_FILES = 10


def recent_files(stored, path: str | None = None, limit: int = RECENT_FILES) -> list[str]:
    """The files opened last, newest first, each once; `path` goes to the front."""
    old = [str(item) for item in stored if item] if isinstance(stored, list) else []
    paths = ([str(path)] if path else []) + old
    return list(dict.fromkeys(paths))[:limit]


def line_number(text: str, last: int) -> int | None:
    """The line someone typed, kept within the text; None if it is no number."""
    try:
        return max(1, min(last, int(text.strip())))
    except (ValueError, AttributeError):
        return None


def next_untitled(used: list[int]) -> int:
    n = 1
    while n in used:
        n += 1
    return n


def clock_text(payload: dict) -> str:
    """Status line text for a clock event: "120 BPM  bar 3  ○●○○"."""
    per_bar = max(1, int(payload.get("beats_per_bar") or 4))
    beat = int(payload.get("beat") or 0) % per_bar
    dots = "".join("●" if i == beat else "○" for i in range(per_bar))
    bpm = payload.get("bpm")
    tempo = f"{bpm:.0f} BPM" if isinstance(bpm, (int, float)) else "? BPM"
    return f"{tempo}  bar {payload.get('bar', '?')}  {dots}"


HEADER_FIELDS = ("date", "time", "name", "title")


def header_text(template: str, now, name: str = "", title: str = "") -> str:
    """The text a new file starts with (Settings > new file): {date},
    {time}, {name} and {title} filled in, other braces kept as they are.
    Ends with a line break, so that typing starts below it."""
    if not template.strip():
        return ""
    values = {
        "date": now.strftime("%Y-%m-%d"),
        "time": now.strftime("%H:%M"),
        "name": name,
        "title": title,
    }
    text = template
    for key in HEADER_FIELDS:
        text = text.replace("{" + key + "}", values[key])
    return text.rstrip("\n") + "\n\n"
