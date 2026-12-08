"""Print the user manual and the tutorial (docs/*.md) as PDFs:

    python3 scripts/docs_pdf.py            # build/JamCoder-Manual.pdf, -Tutorial.pdf

Needs pandoc and Chrome or Chromium on the PATH. The look is in docs/pdf.css.
The German handbook has a script of its own (handbook_pdf.py).
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
BOOKS = (
    ("manual.md", "JamCoder-Manual.pdf", "JamCoder – User Manual"),
    ("tutorial.md", "JamCoder-Tutorial.pdf", "Live Coding Music with Renardo in JamCoder"),
)
BROWSERS = ("google-chrome", "chromium", "chromium-browser", "chrome")
ONLY_ON_SCREEN = ("The pictures show offline mode.",)  # lines that make no sense on paper


def for_print(text: str) -> str:
    lines = text.splitlines()
    return "\n".join(line for line in lines if not line.startswith(ONLY_ON_SCREEN)) + "\n"


def build(source: Path, target: Path, title: str, chrome: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        (work / "book.md").write_text(for_print(source.read_text(encoding="utf-8")), "utf-8")
        command = [
            "pandoc", str(work / "book.md"), "-f", "gfm", "-t", "html5", "-s",
            "--metadata", f"pagetitle={title}", "--metadata", "lang=en",
            "--resource-path", str(DOCS), "--embed-resources",
            "--css", str(DOCS / "pdf.css"), "-o", str(work / "book.html"),
        ]  # fmt: skip
        subprocess.run(command, check=True)
        subprocess.run(
            [
                chrome,
                "--headless",
                "--no-sandbox",
                "--disable-gpu",
                "--no-pdf-header-footer",
                f"--print-to-pdf={target}",
                (work / "book.html").as_uri(),
            ],
            check=True,
            capture_output=True,
        )
    print(target)


def main() -> int:
    chrome = next((path for name in BROWSERS if (path := shutil.which(name))), None)
    if shutil.which("pandoc") is None or chrome is None:
        print("pandoc and Chrome or Chromium are needed", file=sys.stderr)
        return 1
    for name, pdf, title in BOOKS:
        build(DOCS / name, ROOT / "build" / pdf, title, chrome)
    return 0


if __name__ == "__main__":
    sys.exit(main())
