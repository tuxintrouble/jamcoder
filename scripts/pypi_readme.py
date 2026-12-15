"""README.md for PyPI: its relative links and pictures point to GitHub.

PyPI shows the README without the repository around it, so `docs/images/x.png`
would not load there. Run before building, in CI only (it rewrites the file):

    python3 scripts/pypi_readme.py v0.2.3
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = "tuxintrouble/jamcoder"
PICTURE = (".png", ".jpg", ".jpeg", ".gif", ".svg")


def absolute(target: str, ref: str) -> str:
    if re.match(r"^[a-z]+:|^#|^/", target):
        return target  # a web address, an anchor in the page or absolute already
    path = target.split("#")[0]
    if path.lower().endswith(PICTURE):
        return f"https://raw.githubusercontent.com/{REPO}/{ref}/{target}"
    return f"https://github.com/{REPO}/blob/{ref}/{target}"


def rewrite(text: str, ref: str) -> str:
    text = re.sub(r"\]\(([^)\s]+)\)", lambda m: f"]({absolute(m.group(1), ref)})", text)
    return re.sub(r'src="([^"]+)"', lambda m: f'src="{absolute(m.group(1), ref)}"', text)


def main() -> None:
    ref = sys.argv[1] if len(sys.argv) > 1 else "main"
    readme = Path(__file__).resolve().parent.parent / "README.md"
    readme.write_text(rewrite(readme.read_text(encoding="utf-8"), ref), encoding="utf-8")
    print(f"README.md: links to {ref}")


if __name__ == "__main__":
    main()
