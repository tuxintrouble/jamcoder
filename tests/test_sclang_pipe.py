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
