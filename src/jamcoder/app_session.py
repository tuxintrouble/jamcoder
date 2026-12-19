"""The part of the main window that plays together: one IDE hosts and has
the sound, the others join (see `session` for the network side)."""

from __future__ import annotations

import getpass
import socket
import sys
import tkinter as tk

from . import (
    collab,
    documents,
    guest_guard,
    mixer_takeover,
    piece_time,
    prompts,
    session,
    shared,
    stage,
    visuals,
)
from .backends.base import ExecResult
from .blocks import Block
from .editor import EditorTab
from .tkindex import offset, position

SESSION_TICK_MS = 150
MAX_PICTURES = 64  # players whose spectrum (or wave) one guest may ask for
LONGEST_NAME = 200  # of a group, "d1+d2+…"


class SessionPart:
    """Mixed into `App`; uses its tabs, backend, status line and settings."""

    _own_muted: frozenset | set = frozenset()  # as this IDE's runtime says
    _own_cued: frozenset | set = frozenset()
    _host_muted: frozenset | set = frozenset()  # … and as a guest, the host's
    _host_cued: frozenset | set = frozenset()
    host_waiting: frozenset | set = frozenset()  # players that wait for the bar at the host
    _marks_sent: dict | None = None  # last run marks sent to members
    _mixer_heard: dict | None = None  # the own runtime's last `mixer` event
    _away: dict | None = None  # a guest's own tabs: {ref: (tab, block, mark, quantize)}
    _host_mixer: dict | None = None  # as a guest: the host's last `mixer`
    _knocking: list = []  # as the host: (member, name) that want in, the first asked now

    @property
    def user_name(self) -> str:
        return str(self.settings.get("name") or getpass.getuser())

    def _session_post(self, link):
        events = self.events  # the session's threads must not keep the window alive
        return lambda kind, payload: events.put(
            ("collab", {"link": link, "kind": kind, "payload": payload})
        )

    def _guest(self, tab: EditorTab | None = None) -> bool:
        """True while this IDE is a guest: all its sound is made at the host,
        in every tab, and its own runtime is left alone."""
        return self.link is not None and not self.link.is_host and self.session_tab is not None

    def runtime_ask(self, what: str, on_done, **args) -> None:
        """`inspect` (code) or `player_values` (player, attrs) of the runtime
        that has the sound: one's own, for a guest the host's."""
        if not self._guest():
            if what == "inspect":
                self.backend.inspect(args["code"], on_done)
            else:
                self.backend.player_values(args["player"], args["attrs"], on_done)
            return
        self._asked_ref = getattr(self, "_asked_ref", 0) + 1
        self._asked = {**(getattr(self, "_asked", None) or {}), self._asked_ref: on_done}
        self.link.send({"t": "ask", "what": what, "args": args, "ref": self._asked_ref})

    def _answer_for(self, sender: int, message: dict) -> None:
        """As the host: a guest wants something worked out by the runtime here."""
        link, ref = self.link, message.get("ref")
        args = message.get("args") if isinstance(message.get("args"), dict) else {}

        def answer(result) -> None:
            if self.link is link:
                link.send({"t": "answer", "ref": ref, "result": result}, to=sender)

        try:
            if message.get("what") == "inspect":
                code = str(args["code"])
                blocked = guest_guard.problem(code)
                if blocked is not None:
                    answer({"error": f"{blocked[0]}: not for guests"})
                else:
                    self.backend.inspect(code, answer)
            elif message.get("what") == "player_values":
                attrs = [str(a) for a in args["attrs"]]
                self.backend.player_values(str(args["player"]), attrs, answer)
        except (KeyError, TypeError):
            answer({"error": "bad request"})

    def not_as_guest(self, what: str) -> bool:
        """True (and says so) while a guest: what needs a sound or files of
        one's own stays with the host's computer (docs/entscheidungen.md)."""
        if not self._guest():
            return False
        self.say(f"{what}: not as guest")
        return True

    def _states(self, tab: EditorTab | None) -> dict[str, dict]:
        return self.host_players if self._guest(tab) else self.player_states

    def _slider_id(self, tab: EditorTab, slider_id: str) -> str:
        """At the host a member's sliders get a prefix, so they cannot collide."""
        return f"m{self.link.id}_{slider_id}" if self._guest(tab) else slider_id

    def _sound(self, tab: EditorTab | None, method: str, /, **args) -> None:
        """A sound action for a tab: at the host if the tab is a guest's session tab."""
        if method == "player_action" and args.get("action") == "mute":
            self._mix_hand = self._mix_hand | {(self.tab, "mute", args.get("player"))}
        if self._guest(tab):
            self.link.send({"t": "do", "action": method, "args": args})
        else:
            getattr(self.backend, method)(**args)

    # --- what the host shows its guests ------------------------------------------------

    def session_names(self) -> None:
        """Who is muted and cued: a guest sees the host's players, but the
        cue switches of its own keyboard, looper and previews ("@…")."""
        if self._guest():
            own = {name for name in self._own_cued if name.startswith("@")}
            there = {name for name in self._host_cued if not name.startswith("@")}
            self.muted_names, self.cued_names = set(self._host_muted), own | there
        else:
            self.muted_names, self.cued_names = set(self._own_muted), set(self._own_cued)

    def players_message(self) -> dict:
        return {
            "t": "players",
            "players": list(self.player_states.values()),
            "muted": sorted(self._own_muted),
            "cued": sorted(self._own_cued),
        }

    def session_notes(self, payload: dict) -> list[dict]:
        """The own runtime's notes, as they are to light up here; a host
        passes them on, a guest keeps only its editors' previews ("_…")."""
        items = payload.get("items") or []
        if self.link is None:
            return items
        if self._guest():
            return [i for i in items if str(i.get("player")).startswith("_")]
        if self.link.is_host and self.members:
            seen = [i for i in items if not str(i.get("player")).startswith("_")]
            if seen:
                self.link.send({"t": "notes", "items": seen, "latency": payload.get("latency")})
        return items

    guest_pictures: dict = {}  # host: {guest: {kind: the players whose picture it shows}}
    _pictures_asked: dict = {}  # guest: {kind: players}, what the host was told

    def session_picture(self, kind: str, shown: frozenset[str]) -> None:
        """A guest tells the host whose spectrum or wave (visuals.SOUND) its tab shows."""
        if self._guest() and shown != self._pictures_asked.get(kind, frozenset()):
            self._pictures_asked = {**self._pictures_asked, kind: shown}
            self.link.send({"t": "picture", "kind": kind, "players": sorted(shown)})

    def picture_event(self, kind: str, found: dict) -> None:
        """What the own runtime measured: shown here, and each guest gets what
        it shows. (A guest's own runtime sends none, it has asked the host.)"""
        if self.tab is not None:
            self.tab.cards.heard(kind, found)
        for member, asked in self.guest_pictures.items():
            theirs = {name: v for name, v in found.items() if name in asked.get(kind, ())}
            if theirs and self.link is not None:
                self.link.send({"t": "picture", "kind": kind, "found": theirs}, to=member)

    def _picture_message(self, link, sender: int, message: dict) -> None:
        kind = message.get("kind")
        if kind not in visuals.SOUND:
            return
        if not link.is_host:
            if self.tab is not None:
                self.tab.cards.heard(kind, message.get("found") or {})
        elif sender in self.members:
            players = message.get("players")
            names = players[:MAX_PICTURES] if isinstance(players, list) else []
            wanted = frozenset(name for name in names
                               if isinstance(name, str) and len(name) <= LONGEST_NAME)  # fmt: skip
            asked = {**self.guest_pictures.get(sender, {}), kind: wanted}
            self.guest_pictures = {**self.guest_pictures, sender: asked}

    def session_mixer(self, payload: dict) -> bool:
        """The own runtime's mixer: shown here (True) and passed on by a
        host; a guest shows the host's, and what its hardware faders move
        in its own goes to the host (soft takeover: mixer_takeover)."""
        before, self._mixer_heard = self._mixer_heard, payload
        if self._guest():
            own, host = mixer_takeover.values(before), mixer_takeover.values(self._host_mixer)
            for name, kind, value in self._takeover.moves(
                own, mixer_takeover.values(payload), host
            ):
                self.link.send(
                    {"t": "do", "action": "mixer",
                     "args": {"name": name, "kind": kind, "value": value}}
                )  # fmt: skip
            return False
        if self.link is not None and self.link.is_host:
            self.link.send({"t": "mixer", **payload})
        return True

    def send_run_marks(self, to: int | None = None) -> None:
        """As the host: which lines run, wait and failed, when that changed
        (`to`: to one member, in any case)."""
        link, tab = self.link, self.session_tab
        if link is None or not link.is_host or tab is None or tab not in self.tabs:
            return
        tab.flush_local()  # line numbers of a text the others have
        waiting = {n for owner, _, names in self._waiting.values() if owner is tab for n in names}
        marks = {"t": "marks", **tab.run_marks(), "waiting": sorted(waiting)}
        if to is not None:
            link.send(marks, to=to)
        elif marks != self._marks_sent:
            self._marks_sent = marks
            link.send(marks)

    def _run_away(self, tab: EditorTab, block: Block, quantize: str) -> int:
        """A guest runs a block of a tab the host does not have: its marks are
        kept here. The number comes back with the result."""
        mark = self._mark_run(tab, block, quantize)
        self._away = self._away or {}
        self._away[self._run_id] = (tab, block, mark, quantize)
        return self._run_id

    def _came_back(self, message: dict) -> None:
        sent = (self._away or {}).pop(message.get("ref"), None)
        if sent is None:
            return
        result = ExecResult(
            ok=not message.get("error_type"),
            error_type=message.get("error_type"),
            line=message.get("line"),
        )
        self._block_done(*sent, result)

    def _tell_host(self, action: str) -> None:
        if self.link is not None and not self.link.is_host and self.session_tab is not None:
            self.link.send({"t": "do", "action": action, "args": {}})

    def _show_role(self) -> None:
        if self.link is None or self.session_tab is None:
            text = ""
        elif self.link.is_host:
            text = f"host · {len(self.members)} joined"
        else:
            text = f"guest of {self.members.get(session.HOST_ID, '?')}"
        self.status_session.set(text)
        if self._guest():  # the own runtime does not matter now
            self.status_conn.set("sound: host")
        else:
            self.status_conn.set(self._conn_text)
        self.conn_label.configure(fg=self.theme[self._conn_colour()])

    def host_dialog(self) -> None:
        if self.host_session() is not None:
            address = f"{session.local_address()}:{self.link.port} {self.link.token}".strip()
            self.log(f"session: others join with  {address}")
            self.log(f"session: this computer's name is {socket.gethostname()}")
            self.log("session: guests run Python here with your rights: only people you trust")
            self.say(f"hosting: {address}")

    def join_dialog(self) -> None:
        text = prompts.ask_text(
            self.root, "Join session", "host:port [token]", self.theme, ok="join"
        )
        if not text:
            return
        try:
            self.join_session(*session.parse_address(text))
        except ValueError as exc:
            self.say(f"join: {exc}", error=True)

    def _can_share(self) -> bool:
        if not shared.available():
            self.say("sessions need pycrdt (see log)", error=True)
            self.log(f"session: no pycrdt in {sys.executable}")
            self.log("session: run the install script again (scripts/install.py), it adds pycrdt")
        elif self.link is not None:
            self.say("already in a session", error=True)
        else:
            return True
        return False

    def host_session(
        self, port: int | None = None, name: str | None = None, bind: str = ""
    ) -> session.Host | None:
        """Share the current tab. Members may run code here, so they need the token."""
        tab = self.tab
        if tab is None or not self._can_share():
            return None
        link = session.Host(None, name or self.user_name)  # always with a token
        self._knocking = []
        link.post = self._session_post(link)
        if port is None:
            port = int(self.settings.get("session_port") or session.DEFAULT_PORT)
        try:
            link.start(port, bind)
        except OSError as exc:
            self._failed("cannot host", exc)
            return None
        text = shared.SharedText()
        text.local(collab.Change(0, 0, tab.get_text()))
        self._players_sent = None  # members get the list when they join
        self._marks_sent = None
        self._session_start(link, text, tab)
        return link

    def join_session(self, host: str, port: int, token: str, name: str | None = None) -> None:
        if not self._can_share():
            return
        self.link = link = session.Client(None, name or self.user_name)
        link.post = self._session_post(link)
        link.start(host, port, token)
        self.say("joining…")

    def _session_start(self, link, text: shared.SharedText, tab: EditorTab) -> None:
        self.link, self.shared, self.session_tab = link, text, tab
        self._takeover, self._host_mixer = mixer_takeover.Takeover(), None
        text.on_remote = lambda changes: tab.apply_remote(changes, self._update_from)
        text.on_update = lambda data: link.send({"t": "update", "data": session.encode(data)})
        tab.author_id = link.id
        # the text a host brings along counts as the host's
        tab.authors.reset(len(tab.get_text()), link.id if link.is_host else None)
        tab.on_edit = text.local
        tab.set_show_authors(True)
        self._sent_cursor = None
        self._show_role()
        self._players_changed()
        self.root.after(SESSION_TICK_MS, self._session_tick)

    def session_people(self, tab: EditorTab | None = None) -> list[tuple[int, str]]:
        """(number, name) of everyone in the session, oneself first; [] outside
        a session or for a tab that is not the shared one."""
        if self.link is None or (tab is not None and tab is not self.session_tab):
            return []
        return [(self.link.id, self.link.name), *sorted(self.members.items())]

    def leave_session(self) -> None:
        link, tab = self.link, self.session_tab
        if link is None:
            return
        self.link, self.shared, self.session_tab = None, None, None
        self.members, self.cursors, self.host_players = {}, {}, {}
        self.selections = {}
        self.guest_pictures, self._pictures_asked = {}, {}
        self._host_muted = self._host_cued = self.host_waiting = frozenset()
        link.close()
        self.session_names()
        self._show_role()
        self._players_changed()
        if not link.is_host:  # nothing of the host's lights up any more
            for owner, block, mark, _ in (self._away or {}).values():
                if owner in self.tabs:
                    first = owner.block_line(mark, block.first_line)
                    owner.set_pending(first, first + block.last_line - block.first_line, False)
            self._away = None
            if tab is not None and tab in self.tabs:
                tab.set_run_marks({})
            # the own mixer again
            self.post("mixer", self._mixer_heard or {"columns": [], "master": {"level": 1.0}})
        if tab is not None and tab in self.tabs:
            tab.on_edit = None
            tab.set_peers([])
            tab.set_show_authors(False)
        self.say("session left")

    def _session_tick(self) -> None:
        """Tell the others where the cursor is, when it has moved."""
        link, tab = self.link, self.session_tab
        if self._closed or link is None or tab is None:
            return
        try:
            cursor = tab.offset("insert")
            selected = None
            if tab.text.tag_ranges("sel"):
                selected = [tab.offset("sel.first"), tab.offset("sel.last")]
            if (cursor, selected) != self._sent_cursor:
                self._sent_cursor = (cursor, selected)
                link.send({"t": "aware", "name": link.name, "cursor": cursor, "sel": selected})
            self.send_run_marks()
        except tk.TclError:
            return  # the tab is gone; leave_session cleans up
        finally:
            if self.link is link:
                self._again(SESSION_TICK_MS, self._session_tick)

    def _show_peers(self) -> None:
        self._show_role()
        if self.session_tab is not None:
            self.session_tab.set_peers(self.peers())

    def projection_people(self, tab: EditorTab | None) -> list[stage.Person]:
        """Everyone in the shared tab for the projection, oneself first: short
        tag, colour, cursor and selection as (line, column)."""
        if self.link is None or tab is None or tab is not self.session_tab:
            return []
        text = tab.text

        def where(pos: int) -> tuple[int, int]:
            return position(text, offset(pos))

        selected = None
        if text.tag_ranges("sel"):
            selected = (position(text, "sel.first"), position(text, "sel.last"))
        names = [self.link.name, *(name for _, name in sorted(self.members.items()))]
        own = stage.Person(
            self.link.id,
            collab.shorts(names)[0],
            collab.colour_for(self.link.id),
            position(text, "insert"),
            selected,
        )
        out = [own]
        for peer in self.peers():
            sel = peer.selection
            out.append(
                stage.Person(
                    peer.author,
                    peer.short,
                    peer.colour,
                    where(peer.cursor),
                    (where(sel[0]), where(sel[1])) if sel else None,
                )
            )
        return out

    def peers(self) -> list[collab.Peer]:
        """The others, with cursor, selection and a short tag that differs from
        everyone's (one's own included)."""
        if self.link is None:
            return []
        people = [(self.link.id, self.link.name), *sorted(self.members.items())]
        tags = dict(zip((n for n, _ in people), collab.shorts([m for _, m in people]), strict=True))
        return [
            collab.Peer(n, name, self.cursors.get(n, 0), self.selections.get(n), tags[n])
            for n, name in sorted(self.members.items())
        ]

    def _collab(self, kind: str, message: dict) -> None:  # noqa: C901
        link, tab = self.link, self.session_tab
        sender = int(message.get("id") or 0)
        if kind == "welcome":  # we joined: the shared text opens in a new tab
            text = shared.SharedText()
            text.apply(session.decode(message.get("state") or ""))
            tab = self._add_tab(self._untitled(), text.value)
            self.members = {int(p["id"]): str(p["name"]) for p in message.get("peers") or []}
            self.host_players = {}
            self._session_start(link, text, tab)
            # who wrote what so far; what nobody is known for came with the host
            tab.authors.fill(len(tab.get_text()), message.get("authors"), session.HOST_ID)
            self._show_peers()
            for window in (self.keyboard_window, self.looper_window, self.record_window):
                if window is not None:  # not as a guest: see not_as_guest
                    try:
                        window.close()
                    except tk.TclError:
                        pass
            self.say(f"joined: {', '.join(self.members.values())}")
            return
        if kind == "closed":
            self.leave_session()
            self.say(str(message.get("text") or "session ended"), error=True)
            return
        if tab is None or tab not in self.tabs:
            return
        if kind == "hello":  # only the host gets this
            self._knock(sender, str(message.get("name")))
            return
        if link.is_host and kind in ("update", "aware", "flash", "bye"):
            link.relay(message, skip=sender)
        if kind == "update":
            self._update_from = sender
            if self.session_tab is not None:
                self.session_tab.flush_local()  # ours first, or theirs lands beside it
            self.shared.apply(session.decode(message.get("data") or ""))
        elif kind == "aware":
            self.members[sender] = str(message.get("name") or self.members.get(sender, "?"))
            self.cursors[sender] = int(message.get("cursor") or 0)
            selected = message.get("sel")
            if isinstance(selected, list) and len(selected) == 2 and selected[1] > selected[0]:
                self.selections[sender] = (int(selected[0]), int(selected[1]))
            else:
                self.selections.pop(sender, None)
            self._show_peers()
        elif kind == "flash":
            lines = int(message.get("first_line") or 1), int(message.get("last_line") or 1)
            tab.flash(*lines, colour=collab.colour_for(sender))
            if self.projection is not None and tab is self.tab:
                self.projection.flash(*lines)
        elif kind == "exec" and link.is_host:
            self._exec_for(sender, message)
        elif kind == "do" and link.is_host:
            self._do_for(sender, message)
        elif kind == "ask" and link.is_host:
            self._answer_for(sender, message)
        elif kind == "answer" and not link.is_host:
            on_done = (getattr(self, "_asked", None) or {}).pop(message.get("ref"), None)
            if on_done is not None:
                on_done(message.get("result") or {})
        elif kind == "picture":
            self._picture_message(link, sender, message)
        elif kind == "levels" and not link.is_host:
            self.levels_event(message.get("levels") or {})
        elif kind == "clock" and not link.is_host:
            self.status_clock.set(documents.clock_text(message.get("clock") or {}))
            self.status_piece.set(piece_time.text(message.get("piece") or {}))
        elif kind == "players" and not link.is_host:
            self.host_players = {str(p["name"]): p for p in message.get("players") or []}
            self._host_muted = set(message.get("muted") or [])
            self._host_cued = set(message.get("cued") or [])
            self.session_names()
            self.player_view_follow()
            self.mixer_players_changed()
            self._players_changed()
        elif kind == "notes" and not link.is_host:
            items = message.get("items") or []
            latency = float(message.get("latency") or 0)
            delay = int(latency * 1000)  # heard then
            self.notes_coming(items, latency)
            self.root.after(delay, lambda: self._notes(items) if self.link is link else None)
        elif kind == "marks" and not link.is_host:
            tab.set_run_marks(message)
            self.host_waiting = set(message.get("waiting") or [])
        elif kind == "mixer" and not link.is_host:
            self._host_mixer = message
            self.mixer_bound(message.get("bound") or {})
            self.show_mixer(message.get("columns") or [], message.get("master"))
            self._strips_of(message.get("columns") or [])
        elif kind == "result":
            self._came_back(message)
            self.say(str(message.get("text") or ""), error=bool(message.get("error")))
        elif kind == "bye":
            self._knocking = [k for k in self._knocking if k[0] != sender]
            name = self.members.pop(sender, None)
            self.guest_pictures = {m: p for m, p in self.guest_pictures.items() if m != sender}
            self.cursors.pop(sender, None)
            self.selections.pop(sender, None)
            self._show_peers()
            if name:
                self.say(f"{name} left")

    def _knock(self, member: int, name: str) -> None:
        """Someone with the token wants in. A guest runs code here with this
        computer's rights: the host lets each in (setting "session_ask")."""
        if not self.settings.get("session_ask", True):
            self._let_in(member, name)
            return
        self._knocking.append((member, name))
        if len(self._knocking) == 1:  # one question at a time
            self.root.after(0, self._ask_in)

    def _ask_in(self) -> None:
        if not self._knocking or self.link is None or not self.link.is_host:
            self._knocking.clear()
            return
        member, name = self._knocking[0]
        answer = prompts.choose(
            self.root, "Session", f"{name} wants to join and run code on this computer.",
            ["let in", "not now"], self.theme,
        )  # fmt: skip
        if self._knocking[:1] == [(member, name)]:
            self._knocking.pop(0)
        link = self.link
        if link is not None and link.is_host:
            if answer == "let in":
                self._let_in(member, name)
            else:
                link.refuse(member)
                self.say(f"{name}: not let in")
        if self._knocking:
            self.root.after(0, self._ask_in)

    def _let_in(self, member: int, name: str) -> None:
        link, tab = self.link, self.session_tab
        if link is None or tab is None or tab not in self.tabs:
            return
        peers = [{"id": link.id, "name": link.name}]
        peers += [{"id": m, "name": n} for m, n in self.members.items()]
        self.members[member] = name
        link.welcome(member, peers, self.shared.state(), tab.authors.runs())
        link.relay({"t": "aware", "id": member, "name": name, "cursor": 0}, member)
        self._sent_cursor = None  # the new member wants to know where we are
        link.send(self.players_message(), to=member)
        self.send_run_marks(to=member)
        if self._mixer_heard is not None:
            link.send({"t": "mixer", **self._mixer_heard}, to=member)
        self._show_peers()
        self.say(f"{name} joined")

    def remove_guest(self) -> None:
        """Send someone out of the session this IDE hosts."""
        link = self.link
        if link is None or not link.is_host or not self.members:
            self.say("nobody to remove")
            return
        names = {name: member for member, name in self.members.items()}
        chosen = prompts.choose(self.root, "Remove guest", "Who leaves?", list(names), self.theme)
        if chosen in names and self.link is link:
            link.refuse(names[chosen], "removed by the host")
            self._collab("bye", {"t": "bye", "id": names[chosen]})

    def _exec_for(self, sender: int, message: dict) -> None:
        """A member ran a block: it plays here, and everyone sees it flash,
        wait for the bar, light up and fail, as a block of the host's own."""
        link, tab = self.link, self.session_tab
        code = str(message.get("code") or "")
        first = int(message.get("first_line") or 1)
        last = int(message.get("last_line") or first)
        name = self.members.get(sender, "?")
        private = bool(message.get("private"))
        if not private:  # a block of the shared text: all see it flash
            self._collab("flash", {"id": sender, "first_line": first, "last_line": last})

        def done(result: ExecResult) -> None:
            text = "ok" if result.ok else f"{result.error_type}: {result.message}"
            cancelled = result.error_type == "Cancelled"
            if cancelled:
                text = "cancelled"
            elif not result.ok:
                self.log(f"{name}: {result.traceback or text}")
            if self.link is link:
                answer = {"t": "result", "text": text, "error": not result.ok and not cancelled}
                if private:
                    answer |= {"ref": message.get("ref"), "line": result.line}
                    answer["error_type"] = None if result.ok else result.error_type or "Error"
                link.send(answer, to=sender)

        def shared_done(mark: str, result: ExecResult) -> None:
            self._block_done(tab, block, mark, quantize, result, see=False)
            done(result)

        quantize = "bar" if message.get("quantize") == "bar" else "now"
        blocked = guest_guard.problem(code)
        if blocked is not None:  # a hurdle, not a sandbox: see guest_guard
            word, line = blocked
            self.log(f"session: {name}'s line {first + line - 1} not run: it uses {word}")
            if not private:
                tab.clear_errors(first, last)
                tab.mark_error(first + line - 1, see=False)
            done(ExecResult(False, "Blocked", f"{word}: not for guests", line))
            return
        if private:
            self.piece.change()
            self.backend.execute(code, first, quantize=quantize, on_done=done)
        else:
            block = Block(first, last, code)
            self._play_block(tab, block, code, quantize, shared_done)
        self.say(f"{name} ran line {first}")

    def _do_for(self, sender: int, message: dict) -> None:
        """A member pressed mute, moved a number or a slider, or hit stop: do it here."""
        action = str(message.get("action"))
        args = message.get("args") if isinstance(message.get("args"), dict) else {}
        name = self.members.get(sender, "?")
        try:
            if action == "player_action":
                self.backend.player_action(str(args["player"]), str(args["action"]))
                self.say(f"{name}: {args['player']} {str(args['action']).replace('_', ' ')}")
            elif action == "set_attr":
                self.backend.set_attr(str(args["player"]), str(args["attr"]), float(args["value"]))
            elif action == "set_value":
                self.backend.set_value(str(args["target"]), float(args["value"]))
            elif action == "mixer":
                self._mixer_for(str(args.get("name") or ""), str(args["kind"]), args.get("value"))
            elif action == "cancel":
                players = [str(n) for n in args["players"]]
                if self.cancel_waiting(self.session_tab, players):
                    self.say(f"{name}: {' '.join(players)} start cancelled")
            elif action in ("stop_all", "panic"):
                getattr(self.backend, action)()
                self.say(f"{name}: {action.replace('_', ' ')}")
            elif action == "restart_players":
                self.backend.restart_players(lambda names: None)
                self.say(f"{name}: restart players")
        except (KeyError, TypeError, ValueError):
            self.log(f"session: bad request from {name}: {action}")

    def _mixer_for(self, name: str, kind: str, value) -> None:
        """A member moved the mixer: the strip called `name`, or the master."""
        value = None if value is None else float(value)
        if kind in ("master", "master_pan"):
            self.backend.mixer_input(0, kind, value)
            return
        column = next((c for c in self._mix_columns or [] if c.get("name") == name), None)
        if column is not None and kind in ("vol", "pan", "S", "R"):
            self.backend.mixer_input(int(column["strip"]), kind, value)
