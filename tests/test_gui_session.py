"""GUI tests, shared editing and sessions over the network.

Opt-in, they need a display:
scripts/headless.sh .venv/bin/python -m pytest -m gui
"""

import pytest
from gui_helpers import Peer, press, pump, shot, tagged, type_text, until

from jamcoder import collab, session, shared, stage
from jamcoder.theme import blend

pytestmark = pytest.mark.gui


def test_shared_editing_two_tabs_stay_equal(app):
    """Two editors wired back to back, as a sync layer would do it."""
    a = app.tab
    b = app.new_file()
    a.on_edit = lambda change: b.apply_remote([change], author=1)
    b.on_edit = lambda change: a.apply_remote([change], author=2)
    a.set_show_authors(True)
    b.set_show_authors(True)
    app.notebook.select(a)
    a.text.insert("1.0", "d1 >> play('x-o-')\n")
    pump(app)
    assert b.get_text() == a.get_text() == "d1 >> play('x-o-')\n"
    b.text.insert("2.0", "b1 >> bass([0, 3])  # ä")
    pump(app)  # edits made in one go would arrive as one change
    b.text.delete("1.12", "1.13")
    pump(app)
    assert a.get_text() == b.get_text() == "d1 >> play('-o-')\nb1 >> bass([0, 3])  # ä"
    assert a.authors.runs() == [(0, 18, 0), (18, 41, 2)]
    assert b.authors.runs() == [(0, 18, 1), (18, 41, 0)]
    assert a.text.tag_ranges("author2") == ()  # the text keeps its own background
    assert a._badge.cget("text") == "● session" and a._badge.winfo_ismapped()
    assert a.document.dirty and b.document.dirty

    a.text.mark_set("insert", "2.5")
    selected = (a.offset("2.0"), a.offset("2.11"))  # she has selected "b1 >> bass("
    a.set_peers([collab.Peer(2, "Ada", a.offset("1.6"), selected, "Ad")])
    pump(app)
    peer, label = a.peers[2]
    assert label.cget("text") == "Ad" and label.winfo_ismapped()  # her short tag
    assert [str(i) for i in a.text.tag_ranges("peer_sel2")] == ["2.0", "2.11"]
    assert a._badge.cget("text") == "● session · Ada"
    b.text.insert("1.0", "# drums\n")
    pump(app)
    assert a.text.index("insert") == "3.5"  # the own cursor stays in its text
    assert a.peers[2][0].cursor == peer.cursor + 8  # and the name tag in its
    assert [str(i) for i in a.text.tag_ranges("peer_sel2")] == ["3.0", "3.11"]  # hers too
    shot(app, "authors")
    a.set_peers([])
    assert a.peers == {} and a.text.tag_ranges("peer_sel2") == ()
    a.set_show_authors(False)
    assert a._badge is None


@pytest.mark.skipif(not shared.AVAILABLE, reason="pycrdt not installed")
def test_host_a_session_member_edits_and_runs_code(app, monkeypatch):
    asked = []
    monkeypatch.setattr(
        "jamcoder.prompts.choose", lambda *a, **k: asked.append(a[2]) or "let in"
    )  # the host lets her in
    type_text(app, "d1 >> play('x-o-')  # schön\n")
    host = app.host_session(port=0, name="Seb", bind="127.0.0.1")
    tab = app.tab
    ada = Peer("Ada")
    try:
        ada.link.start("127.0.0.1", host.port, host.token)
        pump(app, 0.4)
        ada.sync()
        assert asked == ["Ada wants to join and run code on this computer."]
        assert ada.text.value == "d1 >> play('x-o-')  # schön\n" and ada.link.id == 2
        assert app.members == {2: "Ada"} and app.status_msg.get() == "Ada joined"

        tab.text.insert("1.0", "# drums\n")  # the host types
        pump(app, 0.3)
        rest = ada.sync()
        assert ada.text.value == "# drums\nd1 >> play('x-o-')  # schön\n"
        assert ("aware", {"t": "aware", "name": "Seb", "cursor": 36, "sel": None, "id": 1}) in rest

        end = len(ada.text.value)  # Ada types behind the umlaut
        ada.text.local(collab.Change(end, 0, "b1 >> bass([0, 3])"))
        ada.link.send({"t": "aware", "name": "Ada", "cursor": end + 18})
        until(
            app,
            lambda: (
                tab.get_text() == "# drums\nd1 >> play('x-o-')  # schön\nb1 >> bass([0, 3])"
                and tab.peers.get(2, [None])[0] == collab.Peer(2, "Ada", 54, None, "Ad")
            ),  # her cursor, too
        )
        # what the host brought along is the host's; hers is in her colour
        assert tab.authors.runs() == [(0, 36, 1), (36, 54, 2)]
        assert tab.line_author(3) == 2 and tab.line_author(2) == 1 and tab.follow_line == 3
        assert app.session_people() == [(1, "Seb"), (2, "Ada")]
        assert app.session_people(app.new_file()) == []  # another tab is not shared
        app.close_tab()
        assert (
            tab.peers[2][0] == collab.Peer(2, "Ada", 54, None, "Ad")
            and tab.peers[2][1].cget("text") == "Ad"
        )
        app.toggle_projection()
        pump(app, 0.3)
        canvas = app.projection.canvas
        owners = canvas.find_withtag("owner")  # at the top of each one's panel
        names = [canvas.itemcget(i, "text") for i in owners if canvas.type(i) == "text"]
        assert names == ["Se", "Seb", "Ad", "Ada"]  # each short tag and whom it means
        assert not canvas.find_withtag("people")  # no list at the bottom any more
        colours = {canvas.itemcget(i, "fill") for i in owners}
        assert {collab.colour_for(1), collab.colour_for(2)} <= colours
        # at both cursors their tags, in the picture as in the editor
        tags = [
            canvas.itemcget(i, "text")
            for i in canvas.find_withtag("cursor")
            if canvas.type(i) == "text"
        ]
        assert "Se" in tags and "Ad" in tags
        shot(app, "session")
        shot(app, "session_projection", app.projection.window)
        app.toggle_projection()

        ada.link.send({"t": "exec", "code": "b1 >> bass([0, 3])", "first_line": 3, "last_line": 3})
        until(app, lambda: app.backend.executed[-1] == "b1 >> bass([0, 3])")  # it plays at the host
        assert app.status_msg.get() == "Ada ran line 3"
        answer = ("result", {"t": "result", "text": "ok", "error": False, "id": 1})
        heard = []
        until(app, lambda: heard.extend(ada.sync()) or answer in heard)  # over the network
        private = {"code": "x = 1", "first_line": 9, "last_line": 9, "private": True}
        ada.link.send({"t": "exec", **private})  # from a tab of hers: runs, nobody sees a flash
        until(
            app, lambda: app.backend.executed[-1] == "x = 1" and tab.text.tag_ranges("flash") == ()
        )
        ada.sync()
        ada.link.send({"t": "exec", "code": "b1 >> bass(", "first_line": 3, "last_line": 3})
        pump(app, 0.3)
        (result,) = [p for k, p in ada.sync() if k == "result"]
        assert result["error"] is True and result["text"].startswith("SyntaxError")

        assert app.status_session.get() == "host · 1 joined"
        for action, args in (
            ("player_action", {"player": "b1", "action": "mute"}),
            ("set_attr", {"player": "b1", "attr": "amp", "value": 0.5}),
            ("set_value", {"target": "m2_s1_1", "value": 0.25}),
            ("set_value", {"target": "m2_s1_1"}),  # broken: ignored, the host keeps going
            ("quit", {}),
        ):
            ada.link.send({"t": "do", "action": action, "args": args})
        pump(app, 0.3)
        assert "b1" in app.backend.muted and app.backend.values[("b1", "amp")] == 0.5
        assert app.backend.values[("m2_s1_1",)] == 0.25
        (players,) = [p for k, p in ada.sync() if k == "players"][-1:]
        assert [p["name"] for p in players["players"]] == ["b1"]
        ada.link.send({"t": "do", "action": "panic", "args": {}})
        until(app, lambda: app.backend.panics == 1 and app.status_msg.get() == "Ada: panic")

        tab.text.mark_set("insert", "2.3")
        press(app, "Control-Return")  # the host runs a block: the members see it flash
        until(
            app,
            lambda: (
                ("flash", {"t": "flash", "first_line": 1, "last_line": 3, "id": 1}) in ada.sync()
            ),
        )

        ada.link.close()
        pump(app, 0.3)
        assert app.members == {} and tab.peers == {} and app.status_msg.get() == "Ada left"
        app.leave_session()
        assert app.link is None and tab.on_edit is None and not tab.show_authors
    finally:
        ada.link.close()
        app.leave_session()


@pytest.mark.skipif(not shared.AVAILABLE, reason="pycrdt not installed")
def test_join_a_session_and_send_code_to_the_host(app):
    events = []
    host = session.Host(lambda kind, payload: events.append((kind, payload)), "Seb", token="tok")
    host.start(port=0, bind="127.0.0.1")
    text = shared.SharedText()
    text.on_update = lambda data: host.send({"t": "update", "data": session.encode(data)})
    text.local(collab.Change(0, 0, "d1 >> play('x-o-')"))
    try:
        app.join_session("127.0.0.1", host.port, "tok", name="Bea")
        pump(app, 0.3)
        assert events.pop(0) == ("hello", {"id": 2, "name": "Bea"})
        host.welcome(2, [{"id": 1, "name": "Seb"}], text.state(), [(0, 2, 3), (99, 120, 3)])
        pump(app, 0.3)
        tab = app.tab
        # who wrote what arrives with the text: a third person's "d1", the rest the host's
        assert tab.authors.runs() == [(0, 2, 3), (2, 18, 1)]
        assert len(app.tabs) == 2 and tab.get_text() == "d1 >> play('x-o-')"
        assert app.members == {1: "Seb"} and tab.author_id == 2 and not tab.document.dirty

        text.local(collab.Change(18, 0, "\n# hi"))  # the host types
        until(app, lambda: tab.get_text() == "d1 >> play('x-o-')\n# hi")
        tab.text.insert("1.12", "x")  # we type
        pump(app, 0.3)
        for kind, payload in events:
            if kind == "update":
                text.apply(session.decode(payload["data"]))
        assert text.value == "d1 >> play('xx-o-')\n# hi" == tab.get_text()

        events.clear()
        tab.text.mark_set("insert", "1.3")
        press(app, "Control-Return")
        pump(app, 0.3)
        (sent,) = [p for k, p in events if k == "exec"]
        assert sent["code"] == "d1 >> play('xx-o-')\n# hi" and sent["id"] == 2
        assert app.backend.executed == [] and app.status_msg.get() == "sent to host"
        # everything that makes sound in this tab goes to the host, nothing plays here
        assert app.status_session.get() == "guest of Seb"
        assert app.status_conn.get() == "sound: host"  # not "offline": the host plays
        host.send({"t": "clock", "clock": {"bpm": 97, "beat": 0, "bar": 5},
                   "piece": {"bars": 32, "seconds": 64, "since": 8}}, to=2)  # fmt: skip
        until(app, lambda: app.status_clock.get().startswith("97 BPM  bar 5"))
        assert app.status_piece.get() == "32 bars  1:04  Δ 8"  # the host's too
        host.send({"t": "players", "players": [{"name": "d1", "synth": "play"}]}, to=2)
        pump(app, 0.3)
        events.clear()
        press(app, "Control-m")  # mute the player of the line
        tab.text.delete("1.0", "end")
        tab.text.insert("1.0", "d1 >> play('x', amp=1, lpf=slider(800, 100, 4000))")
        pump(app, 0.5)
        tab.text.mark_set("insert", "1.20")
        press(app, "Alt-Up")  # amp: a live value
        pump(app, 0.3)
        app.tab_slider(tab, tab.sliders[0].id, 900.0)
        press(app, "Control-Return")
        press(app, "Control-period")
        pump(app, 0.3)
        done = [(p["action"], p["args"]) for k, p in events if k == "do"]
        slider_id = f"m2_{tab.sliders[0].id}"
        assert done == [
            ("player_action", {"player": "d1", "action": "mute"}),
            ("set_attr", {"player": "d1", "attr": "amp", "value": 2.0}),
            ("set_value", {"target": slider_id, "value": 900.0}),
            ("stop_all", {}),
        ]
        (sent,) = [p for k, p in events if k == "exec"]
        assert sent["code"].endswith(f'slider(800, 100, 4000, _id="{slider_id}"))')
        assert app.backend.executed == [] and app.backend.muted == set()
        assert app.backend.values == {}
        events.clear()
        other = app.tabs[0]  # the other tabs play at the host, too, but stay private
        app.notebook.select(other)
        other.text.insert("1.0", "p1 >> pluck()")
        press(app, "Control-Return")
        pump(app, 0.3)
        (sent,) = [p for k, p in events if k == "exec"]
        assert sent["code"] == "p1 >> pluck()" and sent["private"] is True
        assert app.backend.executed == []
        app.notebook.select(tab)
        pump(app)
        host.send({"t": "result", "text": "NameError: nope", "error": True}, to=2)
        until(app, lambda: app.status_msg.get() == "NameError: nope")

        host.close()
        pump(app, 0.4)
        assert app.link is None and app.status_msg.get() == "session ended"
        assert tab.get_text().startswith("d1 >> play('x', amp=2")  # the text stays
        assert app.status_session.get() == "" and app.status_conn.get() == "offline · no sound"
    finally:
        host.close()
        app.leave_session()


def test_join_with_a_wrong_token(app, monkeypatch):
    monkeypatch.setattr(session, "WRONG_TOKEN_SECONDS", 0.05)
    host = session.Host(lambda kind, payload: None, "Seb", token="tok")
    host.start(port=0, bind="127.0.0.1")
    try:
        app.join_session("127.0.0.1", host.port, "guess", name="Eve")
        pump(app, 0.4)
        assert app.link is None and app.status_msg.get() == "wrong token" and len(app.tabs) == 1
    finally:
        host.close()


def test_closing_the_shared_tab_leaves_the_session(app):
    type_text(app, "d1 >> play('x-o-')")
    app.host_session(port=0, name="Seb", bind="127.0.0.1")
    pump(app, 0.2)
    assert app.link is not None
    app.tab.document.dirty = False
    app.close_tab()
    pump(app, 0.4)  # the session tick must survive this
    assert app.link is None and app.session_tab is None
    assert "TclError" not in app.logbox.get("1.0", "end")


def test_alone_nobody_keeps_track_of_who_typed(app):
    tab = app.tab
    type_text(app, "d1 >> play('x')\n")
    assert tab.authors.ids == [] and not tagged(tab, "author1")
    app.host_session(port=0, name="Seb", bind="127.0.0.1")
    try:
        assert tab.authors.runs() == [(0, 16, 1)]
        assert not tagged(tab, "author1")  # kept track of, but no colour behind the text
        tab.text.insert("1.0", "# 🦊\n")
        tab.apply_remote([collab.Change(0, 0, "x = 1\n")], 2)  # before <<Modified>> came
        assert tab.get_text() == "x = 1\n# 🦊\nd1 >> play('x')\n"
        assert tab.authors.runs() == [(0, 6, 2), (6, 26, 1)]
        assert tab.line_author(1) == 2 and tab.line_author(2) == 1 and tab.line_author(9) is None
    finally:
        app.leave_session()
    assert not tagged(tab, "author1")


def test_projection_gives_everyone_in_a_session_a_panel(app, monkeypatch):
    lines = [f"p{n} >> pluck([{n % 7}, 2], dur=1/2)" for n in range(1, 81)]
    type_text(app, "\n".join(lines))
    people = [
        stage.Person(1, "Se", collab.colour_for(1), (5, 3)),
        stage.Person(2, "Ad", collab.colour_for(2), (70, 10), ((70, 6), (71, 12))),
    ]
    monkeypatch.setattr(app, "projection_people", lambda tab: people)
    monkeypatch.setattr(app, "session_people", lambda tab=None: [(1, "Seb"), (2, "Ada")])
    app.toggle_projection()
    pump(app, 0.3)
    projection = app.projection
    canvas = projection.canvas
    (_, mine, _), (_, hers, _) = projection._blocks  # two panels side by side
    assert 5 in [line.number for line in mine] and 70 in [line.number for line in hers]
    tags = [
        canvas.itemcget(i, "text")
        for i in canvas.find_withtag("cursor")
        if canvas.type(i) == "text"
    ]
    assert tags.count("Se") == 2 and tags.count("Ad") == 2  # the panel's owner and the cursor
    named = {
        canvas.itemcget(i, "text"): canvas.bbox(i)
        for i in canvas.find_withtag("owner")
        if canvas.type(i) == "text"
    }
    first_code = min(canvas.bbox(i)[1] for i in canvas.find_withtag("text"))
    width = canvas.winfo_width()
    assert named["Seb"][0] < width / 2 < named["Ada"][0]  # each at the own panel
    assert named["Seb"][3] <= first_code and named["Ada"][3] <= first_code  # over the code
    assert not canvas.find_withtag("people")
    pale = blend(collab.colour_for(2), app.theme["bg"], 0.7)
    marked = [i for i in canvas.find_withtag("code") if canvas.itemcget(i, "fill") == pale]
    assert len(marked) == 2  # her selection: two lines
    width = canvas.winfo_width()
    texts = canvas.find_withtag("text")
    assert any(canvas.bbox(i)[0] < width / 2 for i in texts)
    assert any(canvas.bbox(i)[0] > width / 2 for i in texts)
    shot(app, "projection_panes", projection.window)


def test_own_selection_stays_when_someone_else_selects(app):
    a = app.tab
    a.text.insert("1.0", "d1 >> play('x')\np1 >> pluck([0])")
    b = app.new_file()
    b.text.insert("1.0", "b1 >> bass([0])")
    pump(app)
    a.text.tag_add("sel", "1.0", "1.5")
    b.text.tag_add("sel", "1.0", "1.4")  # another editor (or another JamCoder) selects
    pump(app)
    assert [str(i) for i in a.text.tag_ranges("sel")] == ["1.0", "1.5"]  # ours is ours
    a.set_peers([collab.Peer(2, "Ada", 0, (16, 20), "Ad")])  # and her selection only shows
    pump(app)
    assert [str(i) for i in a.text.tag_ranges("sel")] == ["1.0", "1.5"]
    assert [str(i) for i in a.text.tag_ranges("peer_sel2")] == ["2.0", "2.4"]
    a.text.focus_force()
    a.text.event_generate("<<Copy>>")
    pump(app)
    assert app.root.clipboard_get() == "d1 >>"  # copying still works


@pytest.mark.skipif(not shared.AVAILABLE, reason="pycrdt not installed")
def test_the_host_decides_who_comes_in_and_who_goes(app, monkeypatch):
    answers = ["not now", "let in", "Eve"]
    monkeypatch.setattr("jamcoder.prompts.choose", lambda *a, **k: answers.pop(0))
    host = app.host_session(port=0, name="Seb", bind="127.0.0.1")

    def closed(peer):
        return [p["text"] for kind, p in peer.events if kind == "closed"]

    eve = Peer("Eve")
    try:
        eve.link.start("127.0.0.1", host.port, host.token)
        until(app, lambda: closed(eve))
        assert closed(eve) == ["not let in"] and app.members == {}
        eve = Peer("Eve")
        eve.link.start("127.0.0.1", host.port, host.token)
        until(app, lambda: app.members == {3: "Eve"})
        app.remove_guest()
        until(app, lambda: closed(eve))
        assert closed(eve) == ["removed by the host"] and app.members == {}
    finally:
        app.leave_session()


def test_a_guests_block_that_reaches_the_computer_does_not_run(app):
    type_text(app, "import os\nos.system('ls')\n")
    host = app.host_session(port=0, name="Seb", bind="127.0.0.1")
    sent = []
    host.send = lambda message, to=None: sent.append(message)
    try:
        app._exec_for(2, {"code": "x = 1\nos.system('ls')", "first_line": 1, "last_line": 2})
        pump(app, 0.2)
        (result,) = [m for m in sent if m["t"] == "result"]
        assert result["error"] and "os: not for guests" in result["text"]
        assert [str(i) for i in app.tab.text.tag_ranges("error")] == ["2.0", "2.15"]
        assert "not run: it uses os" in app.logbox.get("1.0", "end")
        assert not app.backend.executed  # nothing ran
    finally:
        app.leave_session()


@pytest.mark.skipif(not shared.AVAILABLE, reason="pycrdt not installed")
def test_a_guest_has_no_looper_keyboard_or_recording(app):
    host = session.Host(lambda kind, payload: None, "Seb", token="tok")
    host.start(port=0, bind="127.0.0.1")
    app.show_keyboard()
    assert app.keyboard_window is not None
    text = shared.SharedText()
    try:
        app.join_session("127.0.0.1", host.port, "tok", name="Bea")
        until(app, lambda: host._waiting)
        host.welcome(2, [{"id": 1, "name": "Seb"}], text.state())
        until(app, lambda: app.session_tab is not None)
        pump(app, 0.1)
        assert app.keyboard_window is None or not app.keyboard_window.window.winfo_exists()
        for action, what in (
            (app.show_keyboard, "keyboard"),
            (app.show_looper, "looper"),
            (app.toggle_record_window, "recording"),
            (app.midi_learn, "MIDI learn"),
            (app.open_sample_file, "sample editor"),
        ):
            action()
            assert app.status_msg.get() == f"{what}: not as guest"
        assert app.looper_window is None and app.record_window is None
    finally:
        host.close()
        app.leave_session()
    assert app.show_keyboard() is not None  # all back after the session


@pytest.mark.skipif(not shared.AVAILABLE, reason="pycrdt not installed")
def test_a_guest_asks_the_host_and_its_faders_take_over_softly(app):
    events = []
    host = session.Host(lambda kind, payload: events.append((kind, payload)), "Seb", token="tok")
    host.start(port=0, bind="127.0.0.1")
    try:
        app.join_session("127.0.0.1", host.port, "tok", name="Bea")
        until(app, lambda: host._waiting)
        host.welcome(2, [{"id": 1, "name": "Seb"}], shared.SharedText().state())
        until(app, lambda: app.session_tab is not None)
        # Alt+I and the player view's values are worked out at the host
        got = []
        app.runtime_ask("inspect", got.append, code="P[0, 2] + PRand(3)")
        until(app, lambda: any(kind == "ask" for kind, _ in events))
        (ask,) = [p for kind, p in events if kind == "ask"]
        assert ask["what"] == "inspect" and ask["args"] == {"code": "P[0, 2] + PRand(3)"}
        host.send({"t": "answer", "ref": ask["ref"], "result": {"values": [1, 2]}}, to=2)
        until(app, lambda: got)
        assert got == [{"values": [1, 2]}]
        # the host's meters
        host.send({"t": "levels", "levels": {"bass": [0.5, 0.3]}}, to=2)
        until(app, lambda: "bass" in getattr(app, "_levels", {}))
        # whose spectrum its tab shows: the host measures it, not the own runtime
        app.tab.set_text("# [spectrum b1 d1]")
        app.visuals.set(True)
        app.visuals_changed()
        until(app, lambda: any(kind == "picture" and p["players"] for kind, p in events))
        asked = [p["players"] for kind, p in events if kind == "picture"]
        assert asked[-1] == ["b1", "d1"] and not app.backend.pictures_wanted.get("spectrum")
        drawn = []
        app.tab.cards.heard = lambda kind, found: drawn.append((kind, found))
        host.send({"t": "picture", "kind": "spectrum", "found": {"b1": [50] * 24}}, to=2)
        until(app, lambda: ("spectrum", {"b1": [50] * 24}) in drawn)
        # a hardware fader: the guest's own mixer moves, the host's follows once caught
        column = {"name": "bass", "strip": 1, "vol": 0.8, "pan": 0.0}
        host.send({"t": "mixer", "columns": [column], "master": {"level": 0.8}}, to=2)
        until(app, lambda: app._host_mixer is not None)
        own = {"columns": [{**column, "vol": 0.1}], "master": {"level": 0.8}}
        app.session_mixer(own)
        app.session_mixer({**own, "columns": [{**column, "vol": 0.3}]})  # far from 0.8
        app.session_mixer({**own, "columns": [{**column, "vol": 0.79}]})  # caught
        until(app, lambda: any(kind == "do" for kind, _ in events))
        moves = [p["args"] for kind, p in events if kind == "do"]
        assert moves == [{"name": "bass", "kind": "vol", "value": 0.79}]
    finally:
        host.close()
        app.leave_session()


@pytest.mark.skipif(not shared.AVAILABLE, reason="pycrdt not installed")
def test_the_host_answers_a_guest_and_passes_its_meters_on(app):
    host = app.host_session(port=0, name="Seb", bind="127.0.0.1")
    sent = []
    host.send = lambda message, to=None: sent.append((message, to))
    app.members = {2: "Bea"}
    try:
        app._answer_for(2, {"what": "inspect", "args": {"code": "os.getcwd()"}, "ref": 7})
        app._answer_for(2, {"what": "inspect", "args": {"code": "[1, 2]"}, "ref": 8})
        pump(app, 0.2)
        answers = {m["ref"]: m["result"] for m, to in sent if m["t"] == "answer" and to == 2}
        assert answers[7] == {"error": "os: not for guests"} and "error" not in answers[8]
        app.post("levels", {"levels": {"bass": [0.4, 0.2]}})
        until(app, lambda: any(m["t"] == "levels" for m, _ in sent))
        # the spectra a guest shows are measured too, and it gets only those
        app._collab("picture", {"t": "picture", "id": 2, "kind": "spectrum", "players": ["b1", 5]})
        app._collab("picture", {"t": "picture", "id": 2, "kind": "x", "players": ["b1"]})
        until(app, lambda: app.backend.pictures_wanted.get("spectrum") == {"b1"})
        app.post("spectrum", {"spectra": {"b1": [1] * 24, "d1": [2] * 24}})
        until(app, lambda: any(m["t"] == "picture" for m, _ in sent))
        assert [(m["found"], to) for m, to in sent if m["t"] == "picture"] == [
            ({"b1": [1] * 24}, 2)
        ]
        app._collab("bye", {"t": "bye", "id": 2})
        until(app, lambda: not app.backend.pictures_wanted.get("spectrum"))
    finally:
        app.members = {}
        app.leave_session()
