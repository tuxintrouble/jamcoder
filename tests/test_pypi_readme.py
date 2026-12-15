"""scripts/pypi_readme.py: README links that work on PyPI."""

import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "pypi_readme", Path(__file__).parent.parent / "scripts" / "pypi_readme.py"
)
pypi_readme = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pypi_readme)


def test_relative_links_and_pictures_point_to_github_at_the_tag():
    text = (
        '<img src="docs/images/banner.png" width="260">\n'
        "![The window](docs/images/window.png)\n"
        "see the [manual](docs/manual.md#11-playing-together),"
        " [SonoBus](https://sonobus.net/), [up](#install)\n"
    )
    out = pypi_readme.rewrite(text, "v0.2.3")
    raw = "https://raw.githubusercontent.com/tuxintrouble/jamcoder/v0.2.3/"
    blob = "https://github.com/tuxintrouble/jamcoder/blob/v0.2.3/"
    assert f'src="{raw}docs/images/banner.png"' in out
    assert f"]({raw}docs/images/window.png)" in out
    assert f"]({blob}docs/manual.md#11-playing-together)" in out
    assert "](https://sonobus.net/)" in out and "](#install)" in out


def test_the_real_readme_keeps_no_relative_link():
    readme = (Path(__file__).parent.parent / "README.md").read_text(encoding="utf-8")
    out = pypi_readme.rewrite(readme, "v1")
    import re

    targets = re.findall(r"\]\(([^)\s]+)\)", out) + re.findall(r'src="([^"]+)"', out)
    assert targets and all(re.match(r"^(https?:|#|mailto:)", t) for t in targets), [
        t for t in targets if not re.match(r"^(https?:|#|mailto:)", t)
    ]
