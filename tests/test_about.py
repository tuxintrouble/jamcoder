from jamcoder import __author__, __license__, about


def test_author_and_licence():
    assert __author__ == "Sebastian Stetter" and __license__ == "GPL-3.0-or-later"
    facts = dict(about.facts())
    assert facts["author"] == __author__ and facts["licence"] == __license__
    assert "Renardo (CC BY-SA 4.0)" in facts["runs"] and "SuperCollider" in facts["runs"]
    assert "OpenCV (Apache-2.0)" in facts["uses"]
    assert facts["home"] == "github.com/tuxintrouble/jamcoder" and about.HOME.endswith(
        facts["home"]
    )
    assert about.copyright_line() == "© 2026 Sebastian Stetter"


def test_licence_text_comes_from_the_file(tmp_path):
    assert "GNU GENERAL PUBLIC LICENSE" in about.licence_text()
    assert "Version 3" in about.licence_text()
    missing = about.licence_text(tmp_path)  # an install without the file still says which
    assert "version 3 or later" in missing and about.URL in missing


def test_every_library_jamcoder_installs_is_named():
    import re
    import tomllib
    from pathlib import Path

    project = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())
    wanted = list(project["project"]["dependencies"])
    for extra, packages in project["project"]["optional-dependencies"].items():
        if extra != "dev":  # tools for working on JamCoder, not part of it
            wanted += packages
    names = {re.split(r"[<>=!~\[; ]", spec, maxsplit=1)[0].lower() for spec in wanted}
    assert names == set(about.LIBRARIES)
