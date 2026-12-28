"""Scene snapshots and the history of executed blocks (no Tk, unit-tested).

A snapshot (called a scene here) is the whole text of a tab at one moment, kept as a file. The block
history lives in memory: every executed version of a block, found again by
the name the block starts with (`d1`, `Clock`, ...).
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import documents

_FILE = re.compile(r"(\d{8}-\d{6})(?:-(\d+))? (.*)\.py\Z")
_KEY = re.compile(r"[^\W\d]\w*")
_UNSAFE = re.compile(r"[^\w .-]+")


@dataclass(frozen=True)
class Scene:
    path: Path
    name: str  # the document it was taken from
    stamp: str  # "20261206-203000"

    @property
    def label(self) -> str:
        s = self.stamp
        return f"{self.name}   {s[:4]}-{s[4:6]}-{s[6:8]} {s[9:11]}:{s[11:13]}"


def save_scene(directory: Path, name: str, text: str, now: float | None = None) -> Scene:
    """Write a snapshot; never overwrites an earlier one."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
    name = _UNSAFE.sub("_", name).strip() or "scene"
    path = _free(directory, stamp, name)
    documents.write_file(path, text)
    return Scene(path, name, stamp)


def _free(directory: Path, stamp: str, name: str) -> Path:
    """A path for this stamp and name that no file has yet."""
    path = directory / f"{stamp} {name}.py"
    count = 1
    while path.exists():
        count += 1
        path = directory / f"{stamp}-{count} {name}.py"
    return path


def rename_scene(scene: Scene, name: str) -> Scene:
    """Give a snapshot a name of its own; its time stays."""
    name = _UNSAFE.sub("_", name).strip() or scene.name
    if name == scene.name:
        return scene
    path = _free(scene.path.parent, scene.stamp, name)
    scene.path.rename(path)
    return Scene(path, name, scene.stamp)


def delete_scene(scene: Scene) -> None:
    scene.path.unlink(missing_ok=True)


def list_scenes(directory: Path) -> list[Scene]:
    """Snapshots, newest first."""
    try:
        entries = sorted(Path(directory).iterdir(), reverse=True)
    except OSError:
        return []
    out = []
    for entry in entries:
        match = _FILE.match(entry.name)
        if match:
            out.append(Scene(entry, match.group(3), match.group(1)))
    return out


def block_key(code: str) -> str:
    """What identifies a block across edits: the first name in it."""
    for line in code.split("\n"):
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            match = _KEY.match(stripped)
            return match.group() if match else stripped
    return ""


@dataclass
class History:
    """Executed versions per block, oldest first."""

    limit: int = 50
    versions: dict[str, list[str]] = field(default_factory=dict)
    drafts: dict[str, str] = field(default_factory=dict)

    def add(self, code: str) -> None:
        key = block_key(code)
        if not key:
            return
        versions = self.versions.setdefault(key, [])
        if code in versions:
            versions.remove(code)  # running an old version again makes it the newest
        versions.append(code)
        del versions[: -self.limit]
        self.drafts.pop(key, None)

    def step(self, current: str, direction: int) -> str | None:
        """The version before (-1) or after (+1) `current`, None at the ends.

        Text that was never executed counts as the newest version, so going
        back and forth returns to it.
        """
        key = block_key(current)
        versions = list(self.versions.get(key) or [])
        if not versions:
            return None
        if current not in versions:
            self.drafts[key] = current
        draft = self.drafts.get(key)
        if draft is not None and draft not in versions:
            versions.append(draft)
        index = versions.index(current) + direction
        return versions[index] if 0 <= index < len(versions) else None
