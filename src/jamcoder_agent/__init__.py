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

__version__ = "0.5.5"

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
    _stacks_on_signal()
    try:
        from . import controllers
        from .server import AgentServer

        controllers.install_aliases()

        if _server is not None:
            _server.stop()
        _server = AgentServer(host=host, port=port, token=token, keepalive_fd=keepalive_fd)
        _server.start()
        print(f"[caw-agent] listening on {host}:{port}", flush=True)
    except Exception as exc:  # never break Renardo
        print(f"[caw-agent] failed to start: {exc!r}", flush=True)


def _stacks_on_signal() -> None:
    """`kill -USR1 <renardo pid>` writes every thread's stack to Renardo's
    log (stderr): a hang can be looked into without a debugger."""
    try:
        import faulthandler
        import signal
        import sys

        faulthandler.register(signal.SIGUSR1, file=sys.stderr, all_threads=True)
    except Exception as exc:  # not on every platform (Windows: no SIGUSR1)
        print(f"[caw-agent] no stacks on SIGUSR1: {exc!r}", flush=True)
