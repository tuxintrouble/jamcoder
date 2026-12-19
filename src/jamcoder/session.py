"""A session between IDEs: one hosts, the others join (stdlib only).

JSON Lines over TCP. The host is the hub: it answers `hello`, and its GUI
thread relays what one member sends to the others, so everything keeps one
order. Threads here read and write sockets and hand messages to `post`; the
GUI thread never waits for the network.

Messages (field `t`): hello {name, token} · welcome {id, peers, state,
authors} · refused {text} · update {data} · aware {name, cursor} · exec
{code, first_line, last_line, quantize, private, ref} · do {action, args} ·
players {players, muted, cued} · clock {clock} · flash {first_line, last_line} ·
notes {items, latency} · marks {clips, started, errors, pending, waiting} (what
running left in the shared text, by line) · mixer {columns, bound, master} ·
levels {levels} · picture (a guest: {kind, players}, whose spectrum or scope it
shows; the host: {kind, found}, of those) · ask {what, args, ref} (inspect, player_values: worked
out at the host) · answer {ref, result} ·
result {text, error, ref, error_type, line} · ping · bye.
The hub adds `id`, the sender's number (the host is 1).

Every connection sends a `ping` when it has nothing else to say; one that
is silent for SILENCE_SECONDS counts as gone. A connection whose other side
does not take what is sent is dropped once QUEUE_MAX messages wait.
"""

from __future__ import annotations

import base64
import json
import queue
import secrets
import socket
import threading
import time
from collections.abc import Callable
from typing import Any

HOST_ID = 1
DEFAULT_PORT = 57990
MAX_LINE = 8 * 1024 * 1024
MAX_HELLO = 4096  # before the token is checked nobody may send more
PING_SECONDS = 2.0
SILENCE_SECONDS = 6.0
QUEUE_MAX = 500  # messages waiting for one connection
WRONG_TOKEN_SECONDS = 1.0  # a wrong token is answered this late
MAX_WRONG_TOKENS = 20  # then the session takes no new members
# What a member may send, and what the host may: nothing else reaches the GUI,
# least of all the kinds this module makes up itself ("closed", "hello", "bye").
FROM_MEMBER = frozenset({"update", "aware", "exec", "do", "flash", "ask", "picture"})
FROM_HOST = frozenset(
    {
        "welcome", "update", "aware", "flash", "clock", "players", "result", "notes", "marks",
        "mixer", "levels", "picture", "answer",
    }
)  # fmt: skip

Post = Callable[[str, dict[str, Any]], None]


def encode(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def decode(text: str) -> bytes:
    return base64.b64decode(text.encode("ascii"))


def new_token() -> str:
    return secrets.token_hex(4)


def parse_address(text: str) -> tuple[str, int, str]:
    """ "host[:port] [token]" as typed into the join dialog. An IPv6 address
    with a port goes in brackets: [::1]:57990."""
    parts = text.split()
    if len(parts) not in (1, 2):
        raise ValueError("expected: host:port token")
    address, port = parts[0], ""
    if address.startswith("["):
        host, _, rest = address[1:].partition("]")
        port = rest[1:] if rest.startswith(":") else ""
    elif address.count(":") == 1:
        host, _, port = address.partition(":")
    else:
        host = address  # a name, or a bare IPv6 address
    if not host:
        raise ValueError("no host")
    if port and not (port.isdigit() and 1 <= int(port) <= 65535):
        raise ValueError("port must be 1–65535")
    return host, int(port) if port else DEFAULT_PORT, parts[1] if len(parts) == 2 else ""


def local_address() -> str:
    """This computer's address in the network, for the line the host passes
    on to the others. A number, not the name: many home networks do not know
    the computers' names."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            # UDP: nothing is sent, the system only picks the interface it would use
            sock.connect(("192.0.2.1", 9))
            found = sock.getsockname()[0]
    except OSError:  # no network
        found = ""
    return found if found and found != "0.0.0.0" else socket.gethostname() or "localhost"


def connect(host: str, port: int, timeout: float) -> socket.socket:
    """Connect to the host. A bare name the network does not know is tried as
    `name.local` too, which Linux, macOS and Windows announce by themselves."""
    try:
        return socket.create_connection((host, port), timeout=timeout)
    except socket.gaierror:
        if "." in host or ":" in host:
            raise
        return socket.create_connection((f"{host}.local", port), timeout=timeout)


class _Wire:
    """One socket. `send` only queues: a thread of the wire's own writes, so
    whoever sends (the GUI thread) never waits for a slow or dead peer."""

    def __init__(self, sock: socket.socket) -> None:
        self.sock = sock
        sock.settimeout(SILENCE_SECONDS)  # for reads and writes alike
        self._file = sock.makefile("rb")
        self._queue: queue.Queue = queue.Queue()
        self._closed = False
        threading.Thread(target=self._write, name="session-send", daemon=True).start()

    def send(self, message: dict[str, Any]) -> bool:
        """Queue a message. False if the wire is closed, or just got closed
        because its peer has not taken what was sent for too long."""
        if self._closed:
            return False
        if self._queue.qsize() >= QUEUE_MAX:
            self._closed = True
            try:  # right now: the writer is stuck in a send that will not end
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self._queue.put(None)
            return False
        self._queue.put((json.dumps(message, separators=(",", ":")) + "\n").encode("utf-8"))
        return True

    def _write(self) -> None:
        try:
            while True:
                try:
                    data = self._queue.get(timeout=PING_SECONDS)
                except queue.Empty:
                    data = b'{"t":"ping"}\n'  # nothing to say: say that we are here
                if data is None:
                    return
                self.sock.sendall(data)
        except OSError:
            self._closed = True
        finally:
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self.sock.close()

    def read(self, limit: int = MAX_LINE) -> dict[str, Any] | None:
        """The next message; None when the other side is gone, silent for
        too long, or talks nonsense. Pings are taken out here."""
        while True:
            try:
                line = self._file.readline(limit)
                message = json.loads(line) if line else None
            except (OSError, ValueError):
                return None
            if not isinstance(message, dict) or not isinstance(message.get("t"), str):
                return None
            if message["t"] != "ping":
                return message

    def close(self, farewell: dict[str, Any] | None = None) -> None:
        """Send what is still queued (and `farewell`), then close."""
        if self._closed:
            return
        if farewell is not None:
            self.send(farewell)
        self._closed = True
        self._queue.put(None)


class Host:
    """Listens for members. Every message reaches the GUI through
    `post(kind, payload)`; the GUI then calls `welcome` and `relay`."""

    is_host = True
    id = HOST_ID

    def __init__(self, post: Post, name: str, token: str | None = None) -> None:
        self.post = post
        self.name = name
        self.token = new_token() if token is None else token  # "": anyone may join
        self.port = 0
        self._server: socket.socket | None = None
        self._waiting: dict[int, _Wire] = {}  # said hello, not welcomed yet
        self._members: dict[int, _Wire] = {}
        self._next = HOST_ID + 1
        self._lock = threading.Lock()
        self._closed = False
        self._wrong = 0  # hellos with a wrong token

    def start(self, port: int = DEFAULT_PORT, bind: str = "") -> None:
        server = socket.create_server((bind, port))
        self._server, self.port = server, server.getsockname()[1]
        threading.Thread(target=self._accept, name="session-accept", daemon=True).start()

    def _accept(self) -> None:
        while not self._closed:
            try:
                sock, _ = self._server.accept()
            except OSError:
                return
            if self._closed:
                sock.close()
                return
            threading.Thread(
                target=self._serve, args=(_Wire(sock),), name="session-member", daemon=True
            ).start()

    def _serve(self, wire: _Wire) -> None:
        hello = wire.read(MAX_HELLO)
        valid = hello is not None and hello["t"] == "hello"
        token = str(hello.get("token") or "") if valid else ""
        locked = self._wrong >= MAX_WRONG_TOKENS
        if locked or not valid or (self.token and not secrets.compare_digest(token, self.token)):
            # a member may run code at the host: guessing the token must not pay
            with self._lock:
                self._wrong += 1
            if not locked:
                time.sleep(WRONG_TOKEN_SECONDS)
            wire.close({"t": "refused", "text": "locked" if locked else "wrong token"})
            return
        with self._lock:
            member, self._next = self._next, self._next + 1
            self._waiting[member] = wire
        self.post("hello", {"id": member, "name": str(hello.get("name") or f"guest {member}")})
        while True:
            message = wire.read()
            if message is None or message["t"] == "bye":
                break
            if message["t"] in FROM_MEMBER:
                self.post(message["t"], {**message, "id": member})
        with self._lock:
            self._waiting.pop(member, None)
            self._members.pop(member, None)
        wire.close()
        if not self._closed:
            self.post("bye", {"id": member})

    def welcome(self, member: int, peers: list[dict], state: bytes, authors=None) -> None:
        """Let a member in: from now on it gets what the others send."""
        with self._lock:
            wire = self._waiting.pop(member, None)
            if wire is None:
                return
            self._members[member] = wire
        welcome = {"t": "welcome", "id": member, "peers": peers, "state": encode(state)}
        wire.send({**welcome, "authors": [list(run) for run in authors or []]})

    def refuse(self, member: int, text: str = "not let in") -> None:
        """Send away one who said hello, or one who is in: the host decided."""
        with self._lock:
            wire = self._waiting.pop(member, None) or self._members.pop(member, None)
        if wire is not None:
            wire.close({"t": "refused", "text": text})

    def send(self, message: dict[str, Any], to: int | None = None) -> None:
        """From the host itself, to everyone or to one member."""
        self.relay({**message, "id": HOST_ID}, to=to)

    def relay(
        self, message: dict[str, Any], skip: int | None = None, to: int | None = None
    ) -> None:
        with self._lock:
            wires = [w for m, w in self._members.items() if m != skip and to in (None, m)]
        for wire in wires:
            wire.send(message)

    def close(self) -> None:
        self._closed = True
        if self._server is not None:
            try:  # wakes the accept thread; close alone leaves it listening
                self._server.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self._server.close()
        with self._lock:
            wires = [*self._members.values(), *self._waiting.values()]
            self._members, self._waiting = {}, {}
        for wire in wires:
            wire.close({"t": "bye", "id": HOST_ID})


class Client:
    """A member's connection to the host."""

    is_host = False

    def __init__(self, post: Post, name: str) -> None:
        self.post = post
        self.name = name
        self.id = 0  # set by the welcome
        self._wire: _Wire | None = None
        self._closed = False

    def start(self, host: str, port: int, token: str, timeout: float = 5.0) -> None:
        threading.Thread(
            target=self._run, args=(host, port, token, timeout), name="session", daemon=True
        ).start()

    def _run(self, host: str, port: int, token: str, timeout: float) -> None:
        try:
            sock = connect(host, port, timeout)
        except socket.gaierror:
            self.post("closed", {"text": f"cannot connect: {host} not found, try its IP address"})
            return
        except (OSError, ValueError, OverflowError) as exc:
            # ValueError: a host name that cannot be encoded ("192.168..1.5")
            reason = getattr(exc, "strerror", None) or exc
            self.post("closed", {"text": f"cannot connect: {reason}"})
            return
        self._wire = wire = _Wire(sock)
        if self._closed:  # left while the connection was being made
            wire.close()
            return
        wire.send({"t": "hello", "name": self.name, "token": token})
        reason = "session ended"
        while True:
            message = wire.read()
            if message is None:
                if not self._closed:
                    reason = "connection lost"
                break
            if message["t"] == "bye" and message.get("id") == HOST_ID:
                break
            if message["t"] == "refused":
                reason = str(message.get("text") or "refused")
                break
            if message["t"] == "welcome":
                self.id = int(message.get("id") or 0)
            if message["t"] in FROM_HOST or message["t"] == "bye":
                self.post(message["t"], message)
        wire.close()
        if not self._closed:
            self.post("closed", {"text": reason})

    def send(self, message: dict[str, Any], to: int | None = None) -> None:
        if self._wire is not None:
            self._wire.send(message)

    def close(self) -> None:
        self._closed = True
        if self._wire is not None:
            self._wire.close({"t": "bye"})
