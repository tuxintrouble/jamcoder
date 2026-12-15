"""`jamcoder --uninstall`: what it offers, what it asks, what it leaves."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from jamcoder import starter
from jamcoder import uninstall as un
from jamcoder.setup_check import Places


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A home with everything the one-command install puts in, under uv."""
    places = Places("linux", tmp_path, {"XDG_DATA_HOME": str(tmp_path / ".local/share")})
    tools = tmp_path / ".local/share/uv/tools"
    (tools / "jamcoder/bin").mkdir(parents=True)
    (tools / "renardo/bin").mkdir(parents=True)
    entry = starter.where("linux", tmp_path, places.environ)
    entry.parent.mkdir(parents=True)
    entry.write_text("[Desktop Entry]\n")
    settings = tmp_path / ".config/jamcoder"
    settings.mkdir(parents=True)
    (settings / "settings.json").write_text("{}")
    samples = places.renardo_config / "samples/0_foxdot_default"
    samples.mkdir(parents=True)
    (samples / "x.wav").write_bytes(b"0" * 2000)
    places.extensions.mkdir(parents=True)
    for name in ("Renardo.sc", "StageLimiter.sc"):
        (places.extensions / name).write_text("")
    (places.extensions / "SC3plugins").mkdir()
    (places.extensions / "MyOwn.sc").write_text("")  # not Renardo's: stays
    music = tmp_path / "Music/JamCoder/samples"
    music.mkdir(parents=True)

    ran = []
    monkeypatch.setattr(starter, "refresh_menu", lambda: None)
    monkeypatch.setattr(un, "find_uv", lambda environ=None: "uv")
    monkeypatch.setattr(un, "tool_dir", lambda uv: tools)
    monkeypatch.setattr(un, "find_renardo", lambda: "renardo")
    monkeypatch.setattr(un, "renardo_python", lambda *a: str(tools / "renardo/bin/python"))
    monkeypatch.setattr(un.paths, "user_dir", lambda kind: tmp_path / f".{kind}/jamcoder")
    monkeypatch.setattr(sys, "prefix", str(tools / "jamcoder"))

    class Done:
        returncode = 0

    monkeypatch.setattr(un.subprocess, "run", lambda command, **kw: ran.append(command) or Done())
    return places, ran, entry, settings, music


def test_without_all_the_entry_and_jamcoder_go_renardo_is_asked(world):
    places, ran, entry, settings, music = world
    asked, said = [], []
    code = un.main(places=places, say=said.append, ask=lambda q: asked.append(q) or False)
    assert code == 0
    assert not entry.exists()
    assert asked == ["Remove Renardo (installed with uv)?"]
    assert ran == [["uv", "tool", "uninstall", "jamcoder"]]
    assert settings.exists() and music.exists()
    assert any("SuperCollider stays" in line for line in said)


def test_all_asks_each_part_and_removes_only_what_it_made(world):
    places, ran, entry, settings, music = world
    asked = []
    code = un.main(everything=True, places=places, say=lambda t: None,
                   ask=lambda q: asked.append(q) or True)  # fmt: skip
    assert code == 0
    assert [q.splitlines()[0] for q in asked] == [
        "Remove JamCoder's settings, backups and cache?",
        "Remove Renardo's settings and samples (also those of packs you added there)?",
        "Remove Renardo's SuperCollider classes?",
        "Remove sc3-plugins JamCoder unpacked?",
        "Remove Renardo (installed with uv)?",
    ]
    assert "MB" in asked[1] or "kB" in asked[1]  # it says how much
    assert not places.renardo_config.exists()
    assert not (places.extensions / "Renardo.sc").exists()
    assert not (places.extensions / "SC3plugins").exists()
    assert (places.extensions / "MyOwn.sc").exists()
    assert music.exists()
    assert ran == [["uv", "tool", "uninstall", "renardo"], ["uv", "tool", "uninstall", "jamcoder"]]


def test_yes_asks_nothing_and_a_no_keeps_it(world):
    places, ran, *_ = world
    un.main(everything=True, yes=True, places=places, say=lambda t: None,
            ask=lambda q: pytest.fail("asked"))  # fmt: skip
    assert ["uv", "tool", "uninstall", "renardo"] in ran


def test_not_from_uv_it_says_so_and_takes_only_the_entry(world, monkeypatch, tmp_path):
    places, ran, entry, *_ = world
    monkeypatch.setattr(sys, "prefix", str(tmp_path / "jamcoder-0.2.2/.venv"))
    monkeypatch.setattr(un, "renardo_python", lambda *a: "/usr/bin/python3")
    said = []
    un.main(places=places, say=said.append, ask=lambda q: pytest.fail("asked"))
    assert not entry.exists()
    assert ran == []
    assert "not installed with uv" in said[0]


def test_inside_does_not_follow_the_venv_link(tmp_path):
    tools = tmp_path / "tools"
    (tools / "renardo/bin").mkdir(parents=True)
    real = tmp_path / "python3.12"
    real.write_text("")
    link = tools / "renardo/bin/python"
    link.symlink_to(real)
    assert un.inside(link, tools)
    assert not un.inside(real, tools)
    assert not un.inside(None, tools)
    assert Path(tools).exists()


def test_windows_line_for_cmd_keeps_its_quotes():
    line = un.later_command(r"C:\Users\a b\.local\bin\uv.exe", Path(r"C:\Temp\x.log"))
    assert line == (
        r'cmd /c "ping -n 4 127.0.0.1 >nul & "C:\Users\a b\.local\bin\uv.exe" tool uninstall'
        r' jamcoder >"C:\Temp\x.log" 2>&1"'
    )
