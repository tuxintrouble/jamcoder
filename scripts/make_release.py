"""Pack JamCoder as one zip file to download, unpack and install:

    python3 scripts/make_release.py          # writes dist/jamcoder-<version>.zip

The zip holds one folder with the program, the install script, a starter to
double-click for each system (from packaging/) and the manual. The manual's
PDF comes along if it is in build/. The German handbook is a download of its
own (scripts/handbook_pdf.py) and stays out. Standard library only.
"""

from __future__ import annotations

import sys
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROGRAM = ("src/jamcoder", "src/jamcoder_agent")
FILES = (
    "pyproject.toml",
    "LICENSE",
    "scripts/install.py",
    "scripts/install_desktop.py",
    "docs/manual.md",
    "docs/tutorial.md",
    "docs/LICENSE-CC-BY-SA-4.0.txt",
)
DOCS = ("manual.md", "tutorial.md")
TOP = ("INSTALL.txt", "install.sh", "install.command", "install.bat")  # from packaging/
PDFS = ("JamCoder-Manual.pdf",)  # from build/, if there
STARTERS = ("install.sh", "install.command")  # keep their executable bit
SKIP = ("__pycache__", ".pyc", ".egg-info")


def version(root: Path) -> str:
    with (root / "pyproject.toml").open("rb") as file:
        return tomllib.load(file)["project"]["version"]


def members(root: Path) -> list[tuple[Path, str]]:
    """(file, its place in the folder of the zip), in a fixed order."""
    found: list[tuple[Path, str]] = []
    for folder in PROGRAM:
        for path in sorted((root / folder).rglob("*")):
            if path.is_file() and not any(word in str(path) for word in SKIP):
                found.append((path, path.relative_to(root).as_posix()))  # noqa: PERF401
    found += [(root / name, name) for name in FILES]
    found += [(path, path.relative_to(root).as_posix()) for path in _manual_pictures(root)]
    found += [(root / "packaging" / name, name) for name in TOP]
    pdfs = [root / "build" / name for name in PDFS]
    found += [(path, f"docs/{path.name}") for path in pdfs if path.exists()]
    return found


def _manual_pictures(root: Path) -> list[Path]:
    """The pictures manual and tutorial show, and no others."""
    text = "".join((root / "docs" / name).read_text(encoding="utf-8") for name in DOCS)
    pictures = sorted((root / "docs" / "images").glob("*.png"))
    return [path for path in pictures if f"images/{path.name})" in text]


def content(path: Path, name: str) -> bytes:
    """The file as it goes into the zip. The project's README (German, for
    developers) stays out, so pyproject.toml must not name it."""
    data = path.read_bytes()
    if name != "pyproject.toml":
        return data
    lines = data.decode("utf-8").splitlines(keepends=True)
    return "".join(line for line in lines if not line.startswith("readme =")).encode("utf-8")


def pack(root: Path, target: Path) -> list[str]:
    """Write the zip; returns the names in it."""
    folder = target.stem
    target.parent.mkdir(parents=True, exist_ok=True)
    names = []
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, name in members(root):
            info = zipfile.ZipInfo.from_file(path, f"{folder}/{name}")
            info.compress_type = zipfile.ZIP_DEFLATED
            mode = 0o755 if name in STARTERS else 0o644
            info.external_attr = (0o100000 | mode) << 16  # a regular file with these rights
            archive.writestr(info, content(path, name))
            names.append(info.filename)
    return names


def main() -> int:
    target = ROOT / "dist" / f"jamcoder-{version(ROOT)}.zip"
    names = pack(ROOT, target)
    missing = [name for name in PDFS if not (ROOT / "build" / name).exists()]
    print(f"{target}  ({len(names)} files, {target.stat().st_size // 1024} KiB)")
    for name in missing:
        print(f"without docs/{name}: it is not in build/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
