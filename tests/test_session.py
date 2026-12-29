import queue
import random

import pytest

from jamcoder import collab, session, shared
from jamcoder.collab import Change

needs_pycrdt = pytest.mark.skipif(not shared.AVAILABLE, reason="pycrdt not installed")


class Inbox:
    def __init__(self):
        self.items = queue.Queue()

    def post(self, kind, payload):
        self.items.put((kind, payload))

    def get(self, kind, timeout=3.0):
        while True:
            found, payload = self.items.get(timeout=timeout)
            if found == kind:
                return payload

    def empty(self, timeout=0.2):
        try:
            return self.items.get(timeout=timeout)
        except queue.Empty:
            return None


def test_parse_address():
    assert session.parse_address("192.168.1.5:5000 ab12") == ("192.168.1.5", 5000, "ab12")
    assert session.parse_address("studio  ab12") == ("studio", session.DEFAULT_PORT, "ab12")
    assert session.parse_address("studio:5000") == ("studio", 5000, "")
    for bad in ("", ":5000 ab12", "a b c", "studio:x ab12"):
        with pytest.raises(ValueError):
            session.parse_address(bad)
    assert session.decode(session.encode(b"\x00\xff")) == b"\x00\xff"


def test_delta_in_bytes_becomes_changes_in_characters():
    text = "aä€😀b"
    delta = [{"retain": 3}, {"insert": "Xö"}, {"delete": 3}, {"retain": 4}, {"insert": "!"}]
    changes = shared.changes_from_delta(delta, text)
    assert changes == [Change(2, 0, "Xö"), Change(4, 1, ""), Change(5, 0, "!")]
    for change in changes:
        text = collab.apply(text, change)
    assert text == "aäXö😀!b"


@needs_pycrdt
def test_shared_text_two_sides_converge_with_umlauts():
    sides = {}
    remote = {"a": [], "b": []}
    sides["a"] = shared.SharedText(remote["a"].extend, lambda u: sides["b"].apply(u))
    sides["b"] = shared.SharedText(remote["b"].extend, lambda u: sides["a"].apply(u))
    sides["a"].local(Change(0, 0, "d1 >> play('x')  # schön 😀"))
    assert sides["b"].value == "d1 >> play('x')  # schön 😀"
    assert remote["b"] == [Change(0, 0, "d1 >> play('x')  # schön 😀")] and remote["a"] == []
    sides["b"].local(Change(22, 1, "oe"))  # ö -> oe, behind the multi-byte characters' start
    sides["b"].local(Change(len(sides["b"].value), 0, "!"))
    assert sides["a"].value == sides["b"].value == "d1 >> play('x')  # schoen 😀!"
    assert str(sides["a"].text) == sides["a"].value
    assert remote["a"] == [Change(22, 1, ""), Change(22, 0, "oe"), Change(27, 0, "!")]


@needs_pycrdt
def test_shared_text_concurrent_edits_and_late_joiner():
    pending = {"a": [], "b": []}
    seen = {"a": "", "b": ""}

    def mirror(name):
        def on_remote(changes):
            for change in changes:
                seen[name] = collab.apply(seen[name], change)

        return on_remote

    a = shared.SharedText(mirror("a"), pending["b"].append)
    b = shared.SharedText(mirror("b"), pending["a"].append)
    rng = random.Random(3)
    for _ in range(60):  # both type without hearing each other, then sync
        for side, name in ((a, "a"), (b, "b")):
            pos = rng.randint(0, len(side.value))
            change = Change(pos, rng.randint(0, min(2, len(side.value) - pos)), rng.choice("xä€\n"))
            side.local(change)
            seen[name] = collab.apply(seen[name], change)
        if rng.random() < 0.4:
            for side, name in ((a, "a"), (b, "b")):
                for update in pending[name]:
                    side.apply(update)
                pending[name].clear()
    for side, name in ((a, "a"), (b, "b")):
        for update in pending[name]:
            side.apply(update)
    assert a.value == b.value == str(a.text) == str(b.text)
    assert seen["a"] == a.value and seen["b"] == b.value  # an editor fed the changes agrees
    late = shared.SharedText()
    late.apply(a.state())
    assert late.value == a.value


def test_host_and_members_exchange_messages():
    at_host, at_ada, at_bob = Inbox(), Inbox(), Inbox()
    host = session.Host(at_host.post, "Seb", token="secret")
    host.start(port=0, bind="127.0.0.1")
    ada = session.Client(at_ada.post, "Ada")
    bob = session.Client(at_bob.post, "Bob")
    try:
        ada.start("127.0.0.1", host.port, "secret")
        hello = at_host.get("hello")
        assert hello == {"id": 2, "name": "Ada"}
        host.send({"t": "update", "data": "early"})  # not welcomed yet: Ada must not get it
        host.welcome(2, [{"id": 1, "name": "Seb"}], b"state")
        welcome = at_ada.get("welcome")
        assert welcome["id"] == 2 and session.decode(welcome["state"]) == b"state"
        assert ada.id == 2 and welcome["peers"] == [{"id": 1, "name": "Seb"}]

        bob.start("127.0.0.1", host.port, "secret")
        assert at_host.get("hello")["id"] == 3
        host.welcome(3, [], b"")
        at_bob.get("welcome")

        ada.send({"t": "update", "data": "abc", "id": 99})  # a member cannot fake its id
        update = at_host.get("update")
        assert update["id"] == 2 and update["data"] == "abc"
        host.relay(update, skip=2)
        assert at_bob.get("update")["id"] == 2
        assert at_ada.empty() is None  # no echo to the sender

        host.send({"t": "result", "text": "ok"}, to=3)
        assert at_bob.get("result")["id"] == 1 and at_ada.empty() is None

        bob.close()
        assert at_host.get("bye") == {"id": 3}
        host.close()
        assert at_ada.get("closed") == {"text": "session ended"}
    finally:
        host.close()
        ada.close()
        bob.close()


def test_wrong_token_and_no_host():
    at_host, at_eve = Inbox(), Inbox()
    host = session.Host(at_host.post, "Seb")
    host.start(port=0, bind="127.0.0.1")
    port = host.port
    try:
        assert len(host.token) == 8
        eve = session.Client(at_eve.post, "Eve")
        eve.start("127.0.0.1", port, "guess")
        assert at_eve.get("closed") == {"text": "wrong token"}
        assert at_host.empty() is None
    finally:
        host.close()
    nobody = session.Client(at_eve.post, "Eve")
    nobody.start("127.0.0.1", port, "x", timeout=1)
    assert at_eve.get("closed")["text"].startswith("cannot connect")


def test_host_without_a_token_lets_anyone_in():
    at_host, at_ada = Inbox(), Inbox()
    host = session.Host(at_host.post, "Seb", token="")
    host.start(port=0, bind="127.0.0.1")
    ada = session.Client(at_ada.post, "Ada")
    try:
        ada.start("127.0.0.1", host.port, "")
        assert at_host.get("hello") == {"id": 2, "name": "Ada"}
    finally:
        host.close()
        ada.close()


def test_settings_values_are_cleaned():
    from jamcoder.settings_dialog import cleaned

    values = cleaned({"name": "  Seb  ", "session_ask": 0, "session_port": " 6000 ", "theme": "x"})
    assert values == {
        "name": "Seb",
        "session_ask": False,
        "session_port": 6000,
        "theme": "x",
        "ui_size": 100,
        "reopen_tabs": True,
        "console_side": "right",
        "complete_after": 1,  # the default
        "comment_stops": True,  # Ctrl+/ stops the players of the lines
        "auto_pair": True,  # ( [ { " ' typed with their partner
        "note_heights": True,  # each note's height while a list is typed
        "note_result": "layer",  # what a pattern plays: over the notes typed (or behind the line)
        "ruler": 80,  # the line after 80 characters
        "autofold": False,  # long lines stay as typed
        "block_colours": True,  # a line beside the code in the block's colour
        "line_numbers": True,
        "params_on_new_lines": True,  # the player view: a parameter a line
        "pv_order": "split",
        "launcher_mode": "rerun",  # a playing pad pressed again runs again
        "launcher_follow": "cursor",
        "device_colours": "",
        "pad_idle": "dim",
        "mixer_layout": "grow",
        "mixer_step": "page",
        "launcher_step": "column",
        "player_layout": "grow",
        "player_step": "page",
        "controls_layout": "grow",
        "controls_step": "page",
        "pv_fill": "rows",
        "pv_exclude": "dur, sus",
        "views_window": False,  # mixer, player view, launcher under the editor
        "on_top": [],  # no window above the main window
        "new_file_header": "",
        "track_colours": "",
        "record_folder": "",
        "record_format": "flac",
        "record_fps": 25,
        "keep_runtime": False,
        "loop_bars": 4,  # a take of the audio input (Shift+F11)
        "loop_channel": 1,
        "loop_stereo": False,
        "loop_click": True,
        "loop_offset": 0,
        "loop_gain": 0.0,
        "loop_monitor": False,
        "osc_side": "right",
        "auto_hide_bottom": False,
        "auto_hide_right": False,
    }
    assert cleaned({"record_format": "ogg", "record_fps": "7"})["record_format"] == "flac"
    assert cleaned({"record_fps": "30"})["record_fps"] == 30
    loop = cleaned({"loop_bars": "3", "loop_channel": "0", "loop_offset": "900", "loop_gain": 30})
    assert (loop["loop_bars"], loop["loop_channel"], loop["loop_offset"]) == (4, 1, 500)
    assert loop["loop_gain"] == 24.0 and cleaned({"loop_bars": 0})["loop_bars"] == 0  # free
    assert cleaned({"comment_stops": False})["comment_stops"] is False
    assert cleaned({"complete_after": "off"})["complete_after"] == 0
    assert cleaned({"complete_after": "3"})["complete_after"] == 3
    assert cleaned({"complete_after": "9"})["complete_after"] == 1
    assert cleaned({"session_port": "abc"})["session_port"] == session.DEFAULT_PORT
    assert cleaned({"session_port": "70000"})["session_port"] == session.DEFAULT_PORT


def test_a_host_name_that_is_no_host_name_ends_the_attempt():
    inbox = Inbox()
    session.Client(inbox.post, "Eve").start("192.168..1.5", 5, "x", timeout=1)
    assert inbox.get("closed")["text"].startswith("cannot connect")


def test_leaving_before_the_connection_stands_leaves_no_ghost():
    at_host, at_eve = Inbox(), Inbox()
    host = session.Host(at_host.post, "Seb")
    host.start(port=0, bind="127.0.0.1")
    try:
        eve = session.Client(at_eve.post, "Eve")
        eve.close()  # before start: the thread must not say hello afterwards
        eve.start("127.0.0.1", host.port, host.token)
        assert at_host.empty(0.5) is None
    finally:
        host.close()


def test_parse_address_with_ipv6_and_port_range():
    assert session.parse_address("fe80::1 ab12") == ("fe80::1", session.DEFAULT_PORT, "ab12")
    assert session.parse_address("[::1]:5000") == ("::1", 5000, "")
    with pytest.raises(ValueError, match="port must be"):
        session.parse_address("localhost:99999")


@pytest.fixture
def fast(monkeypatch):
    """Heartbeat and limits on a scale a test can wait for."""
    monkeypatch.setattr(session, "PING_SECONDS", 0.1)
    monkeypatch.setattr(session, "SILENCE_SECONDS", 0.5)
    monkeypatch.setattr(session, "WRONG_TOKEN_SECONDS", 0.0)
    monkeypatch.setattr(session, "MAX_WRONG_TOKENS", 2)


def joined(host, at_host, name="Ada"):
    inbox = Inbox()
    client = session.Client(inbox.post, name)
    client.start("127.0.0.1", host.port, host.token)
    member = at_host.get("hello")["id"]
    host.welcome(member, [], b"")
    inbox.get("welcome")
    return client, inbox, member


def raw_member(host, at_host):
    """A member that says hello and then never reads nor writes again."""
    import json
    import socket

    sock = socket.create_connection(("127.0.0.1", host.port))
    sock.sendall(json.dumps({"t": "hello", "name": "Mute", "token": host.token}).encode() + b"\n")
    member = at_host.get("hello")["id"]
    host.welcome(member, [], b"")
    return sock, member


def test_pings_keep_a_quiet_session_alive(fast):
    at_host = Inbox()
    host = session.Host(at_host.post, "Seb")
    host.start(port=0, bind="127.0.0.1")
    try:
        ada, at_ada, member = joined(host, at_host)
        assert at_host.empty(1.2) is None and at_ada.empty(0.1) is None  # nobody dropped
        ada.send({"t": "aware", "name": "Ada", "cursor": 3})
        assert at_host.get("aware")["id"] == member
    finally:
        host.close()


def test_a_silent_member_is_dropped_and_a_vanished_host_is_noticed(fast):
    import json
    import socket

    at_host = Inbox()
    host = session.Host(at_host.post, "Seb")
    host.start(port=0, bind="127.0.0.1")
    try:
        sock, member = raw_member(host, at_host)
        assert at_host.get("bye", timeout=3) == {"id": member}  # no ping from it: gone
        sock.close()
    finally:
        host.close()

    server = socket.create_server(("127.0.0.1", 0))  # a host that welcomes and then freezes
    at_ada = Inbox()
    ada = session.Client(at_ada.post, "Ada")
    try:
        ada.start("127.0.0.1", server.getsockname()[1], "x")
        conn, _ = server.accept()
        conn.sendall(
            json.dumps({"t": "welcome", "id": 2, "peers": [], "state": ""}).encode() + b"\n"
        )
        at_ada.get("welcome")
        assert at_ada.get("closed", timeout=3) == {"text": "connection lost"}
        conn.close()
    finally:
        ada.close()
        server.close()


def test_a_member_that_takes_nothing_never_holds_up_the_host(fast, monkeypatch):
    import time

    monkeypatch.setattr(session, "QUEUE_MAX", 50)
    monkeypatch.setattr(session, "SILENCE_SECONDS", 30)  # only the full queue may drop it
    at_host = Inbox()
    host = session.Host(at_host.post, "Seb")
    host.start(port=0, bind="127.0.0.1")
    try:
        sock, member = raw_member(host, at_host)
        started = time.monotonic()
        for _ in range(2000):  # megabytes that nobody reads
            host.send({"t": "update", "data": "x" * 20000})
        assert time.monotonic() - started < 2.0  # the GUI thread would not have noticed
        assert at_host.get("bye", timeout=5) == {"id": member}
        sock.close()
    finally:
        host.close()


def test_only_known_kinds_reach_the_gui(fast):
    at_host = Inbox()
    host = session.Host(at_host.post, "Seb")
    host.start(port=0, bind="127.0.0.1")
    try:
        ada, at_ada, member = joined(host, at_host)
        ada.send({"t": "closed", "text": "the host should leave"})
        ada.send({"t": "welcome"})
        ada.send({"t": "aware", "name": "Ada", "cursor": 1})
        assert at_host.get("aware")["id"] == member
        assert [kind for kind, _ in list(at_host.items.queue)] == []
        host.send({"t": "closed", "text": "leave"})
        host.send({"t": "clock", "clock": {}})
        assert at_ada.items.get(timeout=3)[0] == "clock"
    finally:
        host.close()


def test_guessing_tokens_locks_the_door(fast):
    at_host, at_eve = Inbox(), Inbox()
    host = session.Host(at_host.post, "Seb")
    host.start(port=0, bind="127.0.0.1")
    try:
        for _ in range(2):
            session.Client(at_eve.post, "Eve").start("127.0.0.1", host.port, "guess")
            assert at_eve.get("closed") == {"text": "wrong token"}
        session.Client(at_eve.post, "Eve").start("127.0.0.1", host.port, host.token)
        assert at_eve.get("closed") == {"text": "locked"}  # even the right one, now
        assert at_host.empty() is None
    finally:
        host.close()


def test_windows_on_top_are_known_ones_in_a_fixed_order():
    from jamcoder.settings_dialog import cleaned

    assert cleaned({"on_top": ["views", "nonsense", "keyboard"]})["on_top"] == ["keyboard", "views"]
    assert cleaned({"on_top": "keyboard"})["on_top"] == []


def test_ui_size_is_one_of_the_steps():
    from jamcoder.settings_dialog import ui_size

    assert ui_size("125 %") == 125 and ui_size(150) == 150
    assert ui_size("133") == 100 and ui_size(None) == 100 and ui_size("big") == 100
