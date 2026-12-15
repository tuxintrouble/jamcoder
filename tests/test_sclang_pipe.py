"""Reading sclang's pipes so it never blocks on its own output."""

import os
import sys
import time
import types

from jamcoder_agent import sclang_pipe


def test_the_pipes_are_read_and_errors_shown(monkeypatch):
    out_r, out_w = os.pipe()
    err_r, err_w = os.pipe()
    process = types.SimpleNamespace(stdout=os.fdopen(out_r, "rb"), stderr=os.fdopen(err_r, "rb"))
    said = []
    assert sclang_pipe.keep_draining(process, said.append) == 2
    assert sclang_pipe.keep_draining(process, said.append) == 0  # once only
    chunk = b"-> a SynthDef\n" * 10_000  # far more than a pipe holds: would block if unread
    os.write(out_w, chunk)
    os.write(err_w, b"ERROR: syntax error, unexpected BINOP\n")
    os.close(out_w)
    os.close(err_w)
    deadline = time.monotonic() + 2
    while not said and time.monotonic() < deadline:
        time.sleep(0.01)
    assert said == ["[sclang] ERROR: syntax error, unexpected BINOP"]


def test_renardos_process_is_found_on_the_stack(monkeypatch):
    monkeypatch.setitem(sys.modules, "renardo", types.ModuleType("renardo"))
    process = object()

    class RenardoApp:  # launch() never returns in pipe mode
        sc_instance = types.SimpleNamespace(sclang_process=process)

        def launch(self):
            return sclang_pipe.find_process()

    assert RenardoApp().launch() is process


def test_outside_renardo_nothing_is_looked_for(monkeypatch):
    monkeypatch.delitem(sys.modules, "renardo", raising=False)
    assert sclang_pipe.find_process() is None


def test_the_agents_own_probes_are_not_news(monkeypatch):
    monkeypatch.setattr(sclang_pipe, "QUIET_NAMES", {"brass"})
    probe = sclang_pipe.is_probe_line
    assert probe("*** ERROR: SynthDef brass not found", False)
    assert probe("FAILURE IN SERVER /s_new SynthDef not found", True)  # its second line
    assert probe("FAILURE IN SERVER /n_free Node 1999998 not found", False)
    assert not probe("*** ERROR: SynthDef mysynth not found", False)  # someone else's
    assert not probe("FAILURE IN SERVER /s_new SynthDef not found", False)
    assert not probe("ERROR: syntax error, unexpected BINOP", False)
    assert probe("FAILURE IN SERVER: /jamcoder_quiet Command not found", False)
    assert probe("FAILURE IN SERVER: /jamcoder_loud Command not found", False)


def test_renardos_own_known_errors_stay_out_once_per_conflict(tmp_path, monkeypatch):
    for name, text in (("brass", "<<<<<<< HEAD\n"), ("organ", "<<<<<<< HEAD\n"), ("pluck", "ok")):
        (tmp_path / f"{name}.scd").write_text(text)
    assert sclang_pipe.count_conflicts(tmp_path) == 2
    monkeypatch.setattr(sclang_pipe, "known_errors", [2])
    known = sclang_pipe.is_known_line
    error = "ERROR: syntax error, unexpected BINOP, expecting end of file"
    assert known(error, False) and known("ERROR: Command line parse failed", True)
    assert known(error, False)
    assert not known(error, False)  # a third: someone else's, shown
    assert not known("ERROR: Command line parse failed", False)
    assert known("WARNING: Called from SynthDef:buildUgenGraph, method Meta_AudioIn:ar is "
                 "deprecated and will be removed. Use Meta_SoundIn:ar instead.", False)  # fmt: skip
