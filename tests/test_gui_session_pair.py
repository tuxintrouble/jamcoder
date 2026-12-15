"""Two JamCoders, each its own process, play together on this computer:
join, type at the same time, run code at the host, a member that crashes
and one that comes back, the host that leaves.

Opt-in, they need a display:
scripts/headless.sh .venv/bin/python -m pytest -m gui tests/test_gui_session_pair.py
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from jamcoder import shared

pytestmark = [
    pytest.mark.gui,
    pytest.mark.skipif(not shared.available(), reason="sessions need pycrdt"),
]

PEER = Path(__file__).with_name("session_peer.py")


class Peer:
    """A JamCoder in its own process, told what to do line by line."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.proc = subprocess.Popen(
            [sys.executable, str(PEER), name],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            env={**os.environ, "PYTHONPATH": str(Path(__file__).parents[1] / "src")},
        )
        assert self.read() == "ready"

    def read(self):
        line = self.proc.stdout.readline()
        assert line, f"{self.name} has gone"
        reply = json.loads(line)
        assert reply["ok"], reply.get("error")
        return reply["out"]

    def do(self, code: str):
        """Run `code` in its GUI thread; the value it left in `out`."""
        self.proc.stdin.write(json.dumps(code) + "\n")
        self.proc.stdin.flush()
        return self.read()

    def until(self, code: str, seconds: float = 10.0):
        """Wait until the expression `code` is true there."""
        end = time.time() + seconds
        while time.time() < end:
            value = self.do(f"out = {code}")
            if value:
                return value
            time.sleep(0.05)
        pytest.fail(f"{self.name}: never {code}")

    def text(self) -> str:
        return self.do("out = app.session_tab.get_text() if app.session_tab else None")

    def kill(self) -> None:
        self.proc.kill()
        self.proc.wait(5)

    def close(self) -> None:
        if self.proc.poll() is None:
            try:
                self.do("app.close(force=True)")
            except (AssertionError, BrokenPipeError, json.JSONDecodeError):
                pass
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.kill()


@pytest.fixture
def peers():
    started: list[Peer] = []

    def start(name: str) -> Peer:
        peer = Peer(name)
        started.append(peer)
        return peer

    yield start
    for peer in started:
        peer.close()


TYPE = """
def typing(tab, where, letters, step_ms):
    tab.text.mark_set("typing", where)  # moves on with what is typed, as the cursor
    def one(rest):
        if rest:
            tab.text.insert("typing", rest[0])
            tab.text.after(step_ms, one, rest[1:])
    one(letters)
"""


def test_two_jamcoders_type_together_and_one_comes_back(peers):
    ada = peers("Ada")
    ada.do("app.tab.set_text('d1 >> play(\"x-o-\")\\nb1 >> bass([0, 3])\\n')")
    port, token = ada.do(
        "link = app.host_session(port=0, bind='127.0.0.1')\nout = [link.port, link.token]"
    )
    bea = peers("Bea")
    bea.do(f"app.join_session('127.0.0.1', {port}, {token!r})")
    bea.until("app.session_tab is not None")
    assert bea.text() == ada.text() == 'd1 >> play("x-o-")\nb1 >> bass([0, 3])\n'
    ada.until("list(app.members.values()) == ['Bea']")
    assert bea.do("out = app.status_session.get()") == "guest of Ada"

    # both type at once: each in a line of their own, then both at the end of the first
    for peer, where, letters in [(ada, "1.end", "  # ada"), (bea, "2.end", "  # bea")]:
        peer.do(TYPE + f"\ntyping(app.session_tab, {where!r}, {letters!r}, 7)")
    ada.until("'# ada' in app.session_tab.get_text() and '# bea' in app.session_tab.get_text()")
    for peer, letters in [(ada, "AAAAAAAAAA"), (bea, "BBBBBBBBBB")]:
        peer.do(TYPE + f"\ntyping(app.session_tab, '1.end', {letters!r}, 5)")
    for peer in (ada, bea):
        peer.until("app.session_tab.get_text().count('A') == 10")
        peer.until("app.session_tab.get_text().count('B') == 10")
    bea.until(f"app.session_tab.get_text() == {ada.text()!r}")
    first, second = ada.text().split("\n")[:2]
    assert first.startswith('d1 >> play("x-o-")  # ada') and second == "b1 >> bass([0, 3])  # bea"
    assert sorted(first.split("# ada")[1]) == sorted("A" * 10 + "B" * 10)

    # Bea runs her line: it plays at Ada's, and both see it flash
    bea.do(
        "from jamcoder.blocks import find_block\n"
        "app.session_tab.text.mark_set('insert', '2.0')\n"
        "app.run(find_block)"
    )
    ada.until("any('bass' in code for code in app.backend.executed)")
    assert not bea.do("out = [c for c in app.backend.executed if 'bass' in c]")  # not at hers

    # Bea's JamCoder crashes: Ada notices, the text stays
    bea.kill()
    ada.until("not app.members", seconds=15)
    kept = ada.text()

    # Bea starts again and joins: she gets the text as it is now
    bea = peers("Bea")
    bea.do(f"app.join_session('127.0.0.1', {port}, {token!r})")
    bea.until("app.session_tab is not None")
    assert bea.text() == kept
    bea.do(TYPE + "\ntyping(app.session_tab, '1.0', '# back\\n', 5)")
    ada.until("app.session_tab.get_text().startswith('# back\\n')")

    # Ada ends the session: Bea is told, and keeps her copy of the text
    ada.do("app.leave_session()")
    bea.until("app.session_tab is None")
    assert bea.do("out = app.tab.get_text()") == ada.do("out = app.tab.get_text()")
