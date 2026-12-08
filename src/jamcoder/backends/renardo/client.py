"""Socket client for the Renardo agent (no Tk, no subprocess handling).

Callbacks run in the reader thread, or in the caller's when there is no
connection; the backend forwards them to the GUI thread through `post`.
"""

from __future__ import annotations

import socket
import threading
from collections.abc import Callable
from typing import Any

from jamcoder_agent import protocol

Reply = dict[str, Any]


def _lost(msg_id: int) -> Reply:
    return protocol.result_error(msg_id, "Disconnected", "connection lost")


class AgentClient:
    def __init__(
        self,
        on_event: Callable[[str, dict[str, Any]], None],
        on_close: Callable[[], None] | None = None,
    ) -> None:
        self.on_event = on_event
        self.on_close = on_close
        self._sock: socket.socket | None = None
        self._lock = threading.Lock()
        self._pending: dict[int, Callable[[Reply], None]] = {}
        self._next_id = 1
        self._closing = False

    @property
    def connected(self) -> bool:
        return self._sock is not None

    def connect(self, host: str, port: int, token: str, timeout: float = 2.0) -> Reply:
        """One connection attempt. Returns the `hello` reply or raises OSError."""
        sock = socket.create_connection((host, port), timeout=timeout)
        try:
            sock.sendall(
                protocol.encode(
                    protocol.request(
                        0,
                        "hello",
                        token=token,
                        protocol_version=protocol.PROTOCOL_VERSION,
                        client="jamcoder",
                    )
                )
            )
            buffer = protocol.LineBuffer()
            hello, rest = None, []
            while hello is None:
                data = sock.recv(65536)
                if not data:
                    raise ConnectionRefusedError("agent closed the connection (wrong token?)")
                messages = buffer.feed(data)
                for i, message in enumerate(messages):
                    if message.get("id") == 0 and message.get("type") == "result":
                        hello, rest = message, messages[:i] + messages[i + 1 :]
                        break
            if not hello.get("ok"):
                raise ConnectionRefusedError(str(hello.get("error")))
            sock.settimeout(None)
        except (OSError, protocol.ProtocolError) as exc:
            sock.close()
            raise exc if isinstance(exc, OSError) else ConnectionError(str(exc)) from exc
        self._closing = False
        self._sock = sock
        threading.Thread(
            target=self._read, args=(sock, buffer, rest), name="agent-client", daemon=True
        ).start()
        return hello

    def request(self, type_: str, callback: Callable[[Reply], None] | None = None, **fields) -> int:
        """Send a request. `callback(reply)` fires on failure too: with an
        error reply, when there is no connection or it breaks."""
        with self._lock:
            msg_id, self._next_id = self._next_id, self._next_id + 1
            sock = self._sock
            if sock is not None and callback is not None:
                self._pending[msg_id] = callback
        try:
            if sock is None:
                raise OSError("not connected")
            data = protocol.encode(protocol.request(msg_id, type_, **fields))
            with self._lock:
                sock.sendall(data)
        except OSError:
            with self._lock:
                self._pending.pop(msg_id, None)
            if callback is not None:
                callback(_lost(msg_id))
        return msg_id

    def call(self, type_: str, timeout: float = 2.0, **fields) -> Reply | None:
        """Blocking request. Returns None on timeout. Not for the GUI thread's hot path."""
        done = threading.Event()
        box: list[Reply] = []

        def callback(reply: Reply) -> None:
            box.append(reply)
            done.set()

        self.request(type_, callback, **fields)
        done.wait(timeout)
        return box[0] if box else None

    def close(self) -> None:
        self._closing = True
        sock = self._sock
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    # --- reader thread ------------------------------------------------------------

    def _read(self, sock: socket.socket, buffer: protocol.LineBuffer, first: list[Reply]) -> None:
        try:
            for message in first:
                self._dispatch(message)
            while True:
                data = sock.recv(65536)
                if not data:
                    break
                for message in buffer.feed(data):
                    self._dispatch(message)
        except (OSError, protocol.ProtocolError):
            pass
        finally:
            with self._lock:
                if self._sock is sock:
                    self._sock = None
                pending, self._pending = self._pending, {}
            try:
                sock.close()
            except OSError:
                pass
            for msg_id, callback in pending.items():
                _safely(callback, _lost(msg_id))
            if not self._closing and self.on_close is not None:
                _safely(self.on_close)

    def _dispatch(self, message: Reply) -> None:
        kind = message.get("type")
        if kind == "result":
            with self._lock:
                callback = self._pending.pop(message.get("id"), None)
            if callback is not None:
                _safely(callback, message)
        elif kind == "event" and isinstance(message.get("event"), str):
            _safely(self.on_event, message["event"], message)


def _safely(fn: Callable[..., Any], *args: Any) -> None:
    try:
        fn(*args)
    except Exception as exc:  # a GUI callback must not kill the reader
        print(f"agent client callback failed: {exc!r}", flush=True)
