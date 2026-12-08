"""Print the user manual (docs/manual.md) as a PDF:

    python3 scripts/docs_pdf.py            # build/JamCoder-Manual.pdf

Needs pandoc and Chrome or Chromium on the PATH. A plain printout, its look
is in docs/pdf.css. The handbook in both languages has a script of its own
(handbook_pdf.py).
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
BROWSERS = ("google-chrome", "chromium", "chromium-browser", "chrome")
ONLY_ON_SCREEN = ("The pictures show offline mode.",)  # lines that make no sense on paper


def for_print(text: str) -> str:
    lines = text.splitlines()
    return "\n".join(line for line in lines if not line.startswith(ONLY_ON_SCREEN)) + "\n"


def chrome_print(chrome: str, page: Path, target: Path) -> None:
    subprocess.run(
        [
            chrome,
            "--headless",
            "--no-sandbox",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--print-to-pdf={target}",
            page.as_uri(),
        ],
        check=True,
        capture_output=True,
    )
    print(target)


def manual(target: Path, chrome: str) -> None:
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        text = (DOCS / "manual.md").read_text(encoding="utf-8")
        (work / "book.md").write_text(for_print(text), encoding="utf-8")
        command = [
            "pandoc", str(work / "book.md"), "-f", "gfm", "-t", "html5", "-s",
            "--metadata", "pagetitle=JamCoder – User Manual", "--metadata", "lang=en",
            "--resource-path", str(DOCS), "--embed-resources",
            "--css", str(DOCS / "pdf.css"), "-o", str(work / "book.html"),
        ]  # fmt: skip
        subprocess.run(command, check=True)
        chrome_print(chrome, work / "book.html", target)


def main() -> int:
    chrome = next((path for name in BROWSERS if (path := shutil.which(name))), None)
    if shutil.which("pandoc") is None or chrome is None:
        print("pandoc and Chrome or Chromium are needed", file=sys.stderr)
        return 1
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    manual(build / "JamCoder-Manual.pdf", chrome)
    return 0


if __name__ == "__main__":
    sys.exit(main())
