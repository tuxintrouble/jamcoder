"""Linux: which sound server SuperCollider finds (audio_system.py)."""

import sys
from pathlib import Path

import pytest

from jamcoder import audio_system as au
from jamcoder import setup_check

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux only")


@pytest.fixture
def machine(tmp_path, monkeypatch):
    """A scsynth and two libjacks; the linker takes the first on
    LD_LIBRARY_PATH, else the plain one."""
    plain, pipewire = tmp_path / "plain", tmp_path / "x86/pipewire-0.3/jack"
    for folder, content in ((plain, b"jack2"), (pipewire, b"..libpipewire-0.3.so.0..")):
        folder.mkdir(parents=True)
        (folder / au.LIBRARY).write_bytes(content)

    def loaded(program, environ):
        for folder in filter(None, environ.get("LD_LIBRARY_PATH", "").split(":")):
            if (Path(folder) / au.LIBRARY).exists():
                return str(Path(folder) / au.LIBRARY)
        return str(plain / au.LIBRARY)

    monkeypatch.setattr(au, "loaded_libjack", loaded)
    monkeypatch.setattr(au, "find_scsynth", lambda sclang: "/usr/bin/scsynth")
    monkeypatch.setattr(au, "FOLDERS", (str(tmp_path / "*/pipewire-0.3/jack"),))
    return pipewire


def look(running, **environ):
    return au.look("/usr/bin/sclang", environ, runs=lambda env: running)


def test_pipewires_library_is_put_in_front_where_the_other_would_load(machine):
    audio = look("pipewire")
    assert audio.ok and audio.folder == str(machine)
    # under pw-jack, or with the linker set up, there is nothing to do
    audio = look("pipewire", LD_LIBRARY_PATH=str(machine))
    assert audio.ok and audio.folder == ""


def test_pipewire_without_its_library_says_what_to_install(machine):
    (machine / au.LIBRARY).unlink()
    audio = look("pipewire")
    assert not audio.ok and audio.sure and "pipewire-jack" in audio.hint


def test_a_jack_server_is_left_alone(machine):
    audio = look("jack")
    assert audio.ok and audio.folder == "" and audio.detail == "JACK"


def test_without_a_server_it_is_only_a_hint(machine):
    for running, word in (("pulse", "PulseAudio"), ("", "no JACK")):
        audio = look(running)
        assert not audio.ok and not audio.sure and word in audio.detail
        assert "QjackCtl" in audio.hint and audio.folder == ""
    audio = look("", LD_LIBRARY_PATH=str(machine))  # PipeWire's library, no PipeWire
    assert not audio.ok and "start PipeWire" in audio.hint


def test_nothing_is_said_where_nothing_is_known(machine, monkeypatch):
    for library in (None, ""):  # ldd failed; a scsynth built for something else
        monkeypatch.setattr(au, "loaded_libjack", lambda p, e, said=library: said)
        assert look("pipewire") is None
    monkeypatch.setattr(au, "find_scsynth", lambda sclang: None)
    assert look("pipewire") is None


def test_the_servers_are_told_apart_by_their_sockets(tmp_path, monkeypatch):
    environ = {"XDG_RUNTIME_DIR": str(tmp_path)}
    monkeypatch.setattr(au, "jack_runs", lambda: False)
    assert au.server(environ) == ""
    (tmp_path / "pulse").mkdir()
    (tmp_path / "pulse/native").write_text("")
    assert au.server(environ) == "pulse"
    (tmp_path / "pipewire-0").write_text("")  # answers as PulseAudio too
    assert au.server(environ) == "pipewire"
    monkeypatch.setattr(au, "jack_runs", lambda: True)
    assert au.server(environ) == "jack"


def test_the_linkers_answer_is_read(tmp_path, monkeypatch):
    ldd = tmp_path / "ldd"
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    ldd.write_text("#!/bin/sh\necho '\tlibjack.so.0 => /lib/x/libjack.so.0 (0x00007)'\n")
    ldd.chmod(0o755)
    environ = {"PATH": f"{tmp_path}:/usr/bin:/bin"}
    assert au.loaded_libjack("scsynth", environ) == "/lib/x/libjack.so.0"
    ldd.write_text("#!/bin/sh\necho '\tlibjack.so.0 => not found'\n")
    assert au.loaded_libjack("scsynth", environ) == ""
    ldd.write_text("#!/bin/sh\nexit 1\n")
    assert au.loaded_libjack("scsynth", environ) is None


def test_the_library_path_keeps_what_was_there():
    assert au.in_front("/a", {})["LD_LIBRARY_PATH"] == "/a"
    assert au.in_front("/a", {"LD_LIBRARY_PATH": "/b"})["LD_LIBRARY_PATH"] == "/a:/b"
    assert au.in_front("", {"X": "1"}) == {"X": "1"}


def test_check_setup_has_a_line_for_it(monkeypatch):
    places = setup_check.Places("linux", Path("/nowhere"), {})
    found = au.Audio("", False, "no JACK server runs", "start it", sure=False)
    monkeypatch.setattr(au, "look", lambda sclang, environ: found)
    check = setup_check.audio_check("sclang", places)
    assert (check.ok, check.optional, check.hint) == (False, True, "start it")
    monkeypatch.setattr(au, "look", lambda sclang, environ: 1 / 0)
    assert "cannot check" in setup_check.audio_check("sclang", places).detail
    monkeypatch.setattr(au, "look", lambda sclang, environ: None)
    assert setup_check.audio_check("sclang", places) is None
