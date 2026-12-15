"""The start menu entry (jamcoder.starter)."""

from pathlib import Path, PureWindowsPath

from jamcoder import starter


def test_where_the_starter_goes():
    home = Path("/h")
    assert starter.where("linux", home, {}) == Path("/h/.local/share/applications/jamcoder.desktop")
    assert starter.where("linux", home, {"XDG_DATA_HOME": "/d"}).parent == Path("/d/applications")
    assert starter.where("macos", home, {}) == Path("/h/Applications/JamCoder.command")
    lnk = starter.where("windows", home, {"APPDATA": "/r"})
    assert lnk == Path("/r/Microsoft/Windows/Start Menu/Programs/JamCoder.lnk")  # a shortcut


def test_the_windows_shortcut_starts_pythonw():
    text = starter.windows_shortcut(
        PureWindowsPath("C:/Users/x/Start/JamCoder.lnk"),
        PureWindowsPath("C:/Bob's tools/jamcoder/Scripts/pythonw.exe"),
        PureWindowsPath("C:/i/icon.ico"),
        PureWindowsPath("C:/Users/x"),
    )
    assert "CreateShortcut('C:\\Users\\x\\Start\\JamCoder.lnk')" in text
    assert "$s.TargetPath = 'C:\\Bob''s tools\\jamcoder" in text  # a quote is doubled
    assert "$s.Arguments = '-m jamcoder'" in text and "icon.ico" in text


def test_pythonw_beside_python_when_there(tmp_path):
    python = tmp_path / "python.exe"
    assert starter.windowed(python) == python
    (tmp_path / "pythonw.exe").write_text("")
    assert starter.windowed(python) == tmp_path / "pythonw.exe"


def test_linux_and_macos_starters_are_written_and_removed(tmp_path, monkeypatch):
    monkeypatch.setattr(starter, "refresh_menu", lambda: None)
    python = Path("/my tools/jamcoder/bin/python")
    said = starter.install(python, "linux", tmp_path, {})
    entry = tmp_path / ".local/share/applications/jamcoder.desktop"
    assert said == f"wrote {entry}"
    lines = entry.read_text().split("\n")
    assert 'Exec="/my tools/jamcoder/bin/python" -m jamcoder %F' in lines  # blanks survive
    assert "StartupWMClass=JamCoder" in lines and any(x.startswith("Icon=/") for x in lines)
    assert starter.ASSETS.joinpath("icon_256.png").is_file()
    starter.remove("linux", tmp_path, {})
    assert not entry.exists()
    starter.install(python, "macos", tmp_path, {})
    command = tmp_path / "Applications/JamCoder.command"
    assert (
        command.read_text() == '#!/bin/sh\nexec "/my tools/jamcoder/bin/python" -m jamcoder "$@"\n'
    )
    assert command.stat().st_mode & 0o111
