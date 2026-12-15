"""The setup check (setup_check.py): places, finding, the list, putting right."""

import sys
import zipfile
from pathlib import Path

import pytest

from jamcoder import setup_check as sc
from jamcoder.setup_check import Check, Places


def test_places_per_system(tmp_path):
    linux = Places("linux", tmp_path)
    assert linux.extensions == tmp_path / ".local/share/SuperCollider/Extensions"
    assert linux.samples == tmp_path / ".config/renardo/samples/0_foxdot_default"
    windows = Places("windows", tmp_path, {"LOCALAPPDATA": "L", "APPDATA": "R"})
    assert windows.sc_user == Path("L/SuperCollider")
    assert windows.renardo_config == Path("R/renardo")
    mac = Places("macos", tmp_path)
    assert mac.sc_user == tmp_path / "Library/Application Support/SuperCollider"


def test_renardos_python_from_its_starter(tmp_path):
    python = tmp_path / "venv/bin/python"
    python.parent.mkdir(parents=True)
    python.write_text("")
    starter = tmp_path / "renardo"
    starter.write_text(f"#!{python}\nimport sys\n")
    assert sc.renardo_python(str(starter), "linux") == str(python)
    starter.write_text("#!/usr/bin/env python3\n")  # nothing to go by: its folder
    assert sc.renardo_python(str(starter), "linux") is None
    exe = tmp_path / "Scripts/renardo.exe"
    exe.parent.mkdir()
    exe.write_text("")
    (exe.parent / "python.exe").write_text("")
    assert sc.renardo_python(str(exe), "windows") == str(exe.parent / "python.exe")
    assert sc.renardo_python(None) is None


def test_renardos_python_on_windows_in_the_venv_uv_or_pipx_made(tmp_path):
    exe = tmp_path / ".local/bin/renardo.exe"  # uv's starter: no python.exe beside it
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    env = {"APPDATA": str(tmp_path / "AppData/Roaming")}
    assert sc.renardo_python(str(exe), "windows", env, tmp_path) is None
    pipx = tmp_path / "pipx/venvs/renardo/Scripts/python.exe"
    pipx.parent.mkdir(parents=True)
    pipx.write_text("")
    assert sc.renardo_python(str(exe), "windows", env, tmp_path) == str(pipx)
    uv = tmp_path / "AppData/Roaming/uv/tools/renardo/Scripts/python.exe"
    uv.parent.mkdir(parents=True)
    uv.write_text("")
    assert sc.renardo_python(str(exe), "windows", env, tmp_path) == str(uv)
    elsewhere = tmp_path / "tools"
    env["UV_TOOL_DIR"] = str(elsewhere)
    (elsewhere / "renardo/Scripts").mkdir(parents=True)
    (elsewhere / "renardo/Scripts/python.exe").write_text("")
    assert sc.renardo_python(str(exe), "windows", env, tmp_path) == str(
        elsewhere / "renardo/Scripts/python.exe"
    )


def test_writing_the_classes_makes_the_extensions_folder(tmp_path, monkeypatch):
    places = sc.Places("linux", tmp_path, {})
    starter = tmp_path / "renardo"
    starter.write_text("#!/bin/sh\n")
    monkeypatch.setattr(sc, "find_renardo", lambda: str(starter))
    seen = []

    def run(command, say):
        seen.append(places.extensions.is_dir())
        return True

    monkeypatch.setattr(sc, "run", run)
    sc.fix("classes", lambda text: None, places)
    assert seen == [True]


def test_classes_and_plugins_are_found_by_their_files(tmp_path):
    places = Places("macos", tmp_path)
    assert not sc.classes_written(places)
    places.extensions.mkdir(parents=True)
    for name in ("Renardo.sc", "StageLimiter.sc"):
        (places.extensions / name).write_text("")
    (places.sc_user / "start_renardo.scd").write_text("")
    assert sc.classes_written(places)
    classes_only = places.extensions / "SC3plugins/BhobUGens/classes"
    classes_only.mkdir(parents=True)
    (classes_only / "BhobNoise.sc").write_text("")  # classes alone are not enough
    assert sc.sc3_plugins_found(places) is None
    (places.extensions / "SC3plugins/BhobNoise.scx").write_text("")
    assert sc.sc3_plugins_found(places).name == "BhobNoise.scx"


def make_zip(path: Path, names: list[str]) -> Path:
    with zipfile.ZipFile(path, "w") as z:
        for name in names:
            z.writestr(name, "x")
    return path


def test_sc3_plugins_unpack_into_the_extensions(tmp_path):
    archive = make_zip(tmp_path / "a.zip", ["README.txt", "SC3plugins/BhobNoise.scx"])
    extensions = tmp_path / "Extensions"
    old = extensions / "SC3plugins/old.scx"
    old.parent.mkdir(parents=True)
    old.write_text("")
    target = sc.unpack_sc3_plugins(archive, extensions)
    assert (target / "BhobNoise.scx").is_file() and not old.exists()
    bad = make_zip(tmp_path / "b.zip", ["../evil.scx"])
    with pytest.raises(ValueError):
        sc.unpack_sc3_plugins(bad, extensions)
    assert sc.sc3_zip_name("3.13.0", "windows") == "sc3-plugins-3.13.0-Windows-64bit.zip"


def test_the_report_marks_what_is_missing():
    lines = sc.report(
        [
            Check("a", "SuperCollider", True, "/usr/bin/sclang"),
            Check("b", "samples", False, "not downloaded", hint="about 60 MB"),
            Check("c", "sc3-plugins", False, "not found", optional=True),
        ]
    )
    assert lines == [
        "ok  SuperCollider: /usr/bin/sclang",
        "!!  samples: not downloaded",
        "    about 60 MB",
        "--  sc3-plugins: not found",
    ]


def test_main_puts_right_in_order_and_looks_again(monkeypatch):
    state = {"renardo": False, "classes": False}

    def checks():  # the classes can be written once Renardo is there
        return [
            Check("classes", "classes", state["classes"], fix="write" if state["renardo"] else ""),
            Check("renardo", "Renardo", state["renardo"], fix="install"),
            Check("mido", "MIDI", False, fix="add", optional=True),
        ]

    done = []

    def fix(key, say):
        done.append(key)
        state[key] = key != "mido"  # MIDI does not work out
        return state[key]

    monkeypatch.setattr(sc, "checks", checks)
    monkeypatch.setattr(sc, "fix", fix)
    said = []
    assert sc.main(say=said.append) == 0  # what is missing is optional
    assert done == ["renardo", "classes", "mido"]
    assert "--  MIDI: " in said
    done.clear()
    state.update(renardo=False, classes=False)
    assert sc.main(put_right=False, say=said.append) == 1 and done == []


def test_a_command_that_says_nothing_for_too_long_is_stopped():
    said = []
    code = "import time; print('start', flush=True); time.sleep(30)"
    assert not sc.run([sys.executable, "-c", code], said.append, quiet_limit=0.5)
    assert said[1] == "start"
    assert "stopped" in said[-1]
    assert sc.run([sys.executable, "-c", "print('ok')"], said.append)
