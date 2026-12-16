"""The part of the main window that plays together: one IDE hosts and has
the sound, the others join (see `session` for the network side)."""

from __future__ import annotations

import getpass
import sys
import tkinter as tk

from . import (
    collab,
    documents,
    prompts,
    session,
    shared,
    stage,
)
from .backends.base import ExecResult
from .editor import EditorTab
from .tkindex import offset, position

SESSION_TICK_MS = 150


class SessionPart:
    """Mixed into `App`; uses its tabs, backend, status line and settings."""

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

    def _states(self, tab: EditorTab | None) -> dict[str, dict]:
        return self.host_players if self._guest(tab) else self.player_states

    def _slider_id(self, tab: EditorTab, slider_id: str) -> str:
        """At the host a member's sliders get a prefix, so they cannot collide."""
        return f"m{self.link.id}_{slider_id}" if self._guest(tab) else slider_id

    def _sound(self, tab: EditorTab | None, method: str, /, **args) -> None:
        """A sound action for a tab: at the host if the tab is a guest's session tab."""
        if self._guest(tab):
            self.link.send({"t": "do", "action": method, "args": args})
        else:
            getattr(self.backend, method)(**args)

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
        token = None if self.settings.get("session_token", True) else ""
        link = session.Host(None, name or self.user_name, token)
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
        link.close()
        self._show_role()
        self._players_changed()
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
            self.say(f"joined: {', '.join(self.members.values())}")
            return
        if kind == "closed":
            self.leave_session()
            self.say(str(message.get("text") or "session ended"), error=True)
            return
        if tab is None or tab not in self.tabs:
            return
        if kind == "hello":  # only the host gets this
            peers = [{"id": link.id, "name": link.name}]
            peers += [{"id": m, "name": name} for m, name in self.members.items()]
            self.members[sender] = str(message.get("name"))
            link.welcome(sender, peers, self.shared.state(), tab.authors.runs())
            link.relay(
                {"t": "aware", "id": sender, "name": self.members[sender], "cursor": 0}, sender
            )
            self._sent_cursor = None  # the new member wants to know where we are
            players = {"t": "players", "players": list(self.player_states.values())}
            link.send(players, to=sender)
            self._show_peers()
            self.say(f"{self.members[sender]} joined")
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
        elif kind == "clock" and not link.is_host:
            self.status_clock.set(documents.clock_text(message.get("clock") or {}))
        elif kind == "players" and not link.is_host:
            self.host_players = {str(p["name"]): p for p in message.get("players") or []}
            self._players_changed()
        elif kind == "result":
            self.say(str(message.get("text") or ""), error=bool(message.get("error")))
        elif kind == "bye":
            name = self.members.pop(sender, None)
            self.cursors.pop(sender, None)
            self.selections.pop(sender, None)
            self._show_peers()
            if name:
                self.say(f"{name} left")

    def _exec_for(self, sender: int, message: dict) -> None:
        """A member ran a block: it plays here, and everyone sees it flash."""
        link = self.link
        code = str(message.get("code") or "")
        first = int(message.get("first_line") or 1)
        last = int(message.get("last_line") or first)
        name = self.members.get(sender, "?")
        if not message.get("private"):  # a block of the shared text: all see it flash
            self._collab("flash", {"id": sender, "first_line": first, "last_line": last})

        def done(result: ExecResult) -> None:
            text = "ok" if result.ok else f"{result.error_type}: {result.message}"
            if not result.ok:
                self.log(f"{name}: {result.traceback or text}")
            if self.link is link:
                link.send({"t": "result", "text": text, "error": not result.ok}, to=sender)

        quantize = "bar" if message.get("quantize") == "bar" else "now"
        self.backend.execute(code, first, quantize=quantize, on_done=done)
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
            elif action in ("stop_all", "panic"):
                getattr(self.backend, action)()
                self.say(f"{name}: {action.replace('_', ' ')}")
            elif action == "restart_players":
                self.backend.restart_players(lambda names: None)
                self.say(f"{name}: restart players")
        except (KeyError, TypeError, ValueError):
            self.log(f"session: bad request from {name}: {action}")
