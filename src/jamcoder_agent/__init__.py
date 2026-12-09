"""JamCoder agent – runs inside the Renardo process.

Started by the IDE through a single bootstrap line on Renardo's stdin:

    import sys; sys.path.insert(0, "<src>"); import jamcoder_agent; \
jamcoder_agent.start(port=..., token="...", keepalive_fd=...)

Rules:
- standard library + renardo_lib only, no tkinter, no IDE-venv packages;
- never let an exception escape into Renardo; the music must keep playing;
- print with flush=True (stdout is buffered in pipe mode).
"""

from __future__ import annotations

__version__ = "0.0.3"

_server = None


def start(port: int, token: str, host: str = "127.0.0.1", keepalive_fd: int | None = None) -> None:
    """Start the agent's TCP server in daemon threads and return immediately.

    Calling it again replaces the running server. The IDE never does: a
    restarted IDE connects to the server that is already there.

    `keepalive_fd` is a write end of Renardo's own stdin pipe, inherited from
    the IDE. While it is open stdin never reaches EOF, so Renardo survives an
    IDE crash. The `shutdown` request closes it.
    """
    global _server
    try:
        from . import controllers
        from .server import AgentServer

        controllers.hosted = True
        controllers.install_aliases()

        if _server is not None:
            _server.stop()
        _server = AgentServer(host=host, port=port, token=token, keepalive_fd=keepalive_fd)
        _server.start()
        print(f"[ide-agent] listening on {host}:{port}", flush=True)
    except Exception as exc:  # never break Renardo
        print(f"[ide-agent] failed to start: {exc!r}", flush=True)
