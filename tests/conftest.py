"""Fixtures for all tests."""

import gc
import sys
import tkinter as tk
import weakref

import pytest
from gui_helpers import pump

from jamcoder.app import App
from jamcoder.backends.fake import FakeBackend


@pytest.fixture(autouse=True)
def _not_the_users_devices(tmp_path, monkeypatch):
    """No test reads the user's device files or profiles or meets a device,
    a learned control or a jcmix strip of an earlier test."""
    from jamcoder_agent.controllers import jcmidi, mapped

    monkeypatch.setattr(mapped, "user_devices", lambda: tmp_path / "devices")
    monkeypatch.setattr(mapped, "devices", weakref.WeakSet())
    monkeypatch.setattr(jcmidi, "jcmidi", jcmidi.Learned())
    module = sys.modules.get("jamcoder_agent.controllers.midi_controller")
    if module is not None:
        monkeypatch.setattr(module, "user_profiles", lambda: tmp_path / "profiles")
    yield
    views = sys.modules.get("jamcoder_agent.controllers.views")
    if views is not None:
        views.jcmix.clear()  # strips a test bound, even when it failed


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
