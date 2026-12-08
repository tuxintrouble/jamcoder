"""Print the user manual and the tutorial (docs/*.md) as PDFs:

    python3 scripts/docs_pdf.py            # build/JamCoder-Manual.pdf, -Tutorial.pdf

Needs pandoc and Chrome or Chromium on the PATH. The manual is a plain
printout (docs/pdf.css). The tutorial is set as a small book, like the German
handbook: cover, contents, the look of docs/book.css. The handbook itself has
a script of its own (handbook_pdf.py).
"""

from __future__ import annotations

import datetime
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
REPO = "https://github.com/tuxintrouble/jamcoder"
BROWSERS = ("google-chrome", "chromium", "chromium-browser", "chrome")
ONLY_ON_SCREEN = ("The pictures show offline mode.",)  # lines that make no sense on paper

COVER = """<div class="cover">
<div class="kicker">The Tutorial</div>
<div class="title">Live Coding Music<br>with <em>Renardo</em><br>in <em>JamCoder</em></div>
<div class="sub">The ideas behind live coding and how the pieces fit together,
from the first note to a jam with friends.</div>
<pre><code>d1 &gt;&gt; play("x-o-")

b1 &gt;&gt; bass([0, 0, 3, 4], dur=1/2)</code></pre>
<div class="author">Compiled by Sebastian Stetter</div>
<div class="repo">github.com/tuxintrouble/jamcoder</div>
<div class="foot">{date} · Licence: CC BY-SA 4.0, code examples CC0</div>
</div>
"""
HEAD = '<style>nav#TOC::before { content: "Contents"; }</style>\n'


def for_print(text: str) -> str:
    lines = text.splitlines()
    return "\n".join(line for line in lines if not line.startswith(ONLY_ON_SCREEN)) + "\n"


def as_book(text: str) -> str:
    """The tutorial for the book layout: cover and contents come from the
    layout, so title and the list of contents go; the lines before the first
    chapter become a chapter; links to files beside it lead to the repository."""
    text = re.sub(r"\A# [^\n]*\n+", "## About this tutorial\n\n", text)
    text = re.sub(r"\n## Contents\n.*?(?=\n## )", "\n", text, flags=re.DOTALL)
    return re.sub(r"\]\(([\w.-]+\.(?:md|txt))\)", rf"]({REPO}/blob/main/docs/\1)", text)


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


def tutorial(target: Path, chrome: str) -> None:
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        text = (DOCS / "tutorial.md").read_text(encoding="utf-8")
        (work / "book.md").write_text(as_book(text), encoding="utf-8")
        date = datetime.date.today().strftime("%d %B %Y")
        (work / "cover.html").write_text(COVER.format(date=date), encoding="utf-8")
        (work / "head.html").write_text(HEAD, encoding="utf-8")
        command = [
            "pandoc", str(work / "book.md"), "-f", "gfm", "-t", "html5", "-s",
            "--metadata", "pagetitle=Live Coding Music with Renardo in JamCoder",
            "--metadata", "lang=en", "--toc", "--toc-depth=2",
            "--include-before-body", str(work / "cover.html"),
            "--include-in-header", str(work / "head.html"),
            "--resource-path", str(DOCS), "--embed-resources",
            "--css", str(DOCS / "book.css"), "--highlight-style=pygments",
            "-o", str(work / "book.html"),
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
    tutorial(build / "JamCoder-Tutorial.pdf", chrome)
    return 0


if __name__ == "__main__":
    sys.exit(main())
