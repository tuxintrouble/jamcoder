"""Fixtures for all tests."""

import gc
import tkinter as tk

import pytest
from gui_helpers import pump

from jamcoder.app import App
from jamcoder.backends.fake import FakeBackend


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr("jamcoder.videocopy.cache", lambda: tmp_path / "video")  # not the user's
    root = tk.Tk()
    app = App(root, FakeBackend, autosave_dir=tmp_path / "autosave", config_dir=tmp_path / "cfg")
    pump(app)
    yield app
    if not app._closed:
        app.close(force=True)
    # Free this test's Tk interpreter here, in the main thread. Left to the
    # garbage collector it may go in a worker thread of the next test, and Tcl
    # aborts the process then (Tcl_AsyncDelete).
    del app, root
    gc.collect()
