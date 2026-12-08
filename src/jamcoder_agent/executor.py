"""Run a code block and turn a failure into a structured error (stdlib only).

Kept free of renardo_lib so it can be unit-tested in the IDE venv. The
Renardo-specific pieces (namespace, compile function) are passed in by
`runtime.RenardoRuntime`.
"""

from __future__ import annotations

import traceback
from collections.abc import Callable
from typing import Any

FILENAME = "FoxDot"  # the name Renardo compiles live code under


def _compile(code: str) -> Any:
    return compile(code, FILENAME, "exec")


def _format_traceback(exc: BaseException, tb: Any, code: str, filename: str) -> str:
    """Format like Python does, but with correct source lines for the block.

    Python would look up "FoxDot" lines through the namespace's module loader
    and print unrelated lines of renardo_lib/runtime/__init__.py. Only the
    outermost frame is known to be the block; deeper "FoxDot" frames come from
    earlier blocks, so they get no source line.
    """
    lines = code.split("\n")
    frames = []
    for i, frame in enumerate(traceback.extract_tb(tb, limit=None) if tb is not None else []):
        if frame.filename == filename:
            text = ""
            if i == 0 and frame.lineno is not None and 0 < frame.lineno <= len(lines):
                text = lines[frame.lineno - 1]
            frame = traceback.FrameSummary(
                filename, frame.lineno, frame.name, lookup_line=False, line=text
            )
        frames.append(frame)
    head = "Traceback (most recent call last):\n" if frames else ""
    body = "".join(traceback.StackSummary.from_list(frames).format())
    return head + body + "".join(traceback.format_exception_only(type(exc), exc))


def error_info(exc: BaseException, code: str = "", filename: str = FILENAME) -> dict[str, Any]:
    """Describe `exc` as {type, message, line, traceback}.

    `line` is 1-based within the executed block, or None if unknown. For a
    runtime error it is taken from the outermost frame compiled as `filename`:
    that frame is always the block itself, while deeper frames may belong to
    functions defined by earlier blocks (with their own line numbering).
    """
    line = None
    tb = exc.__traceback__
    if isinstance(exc, SyntaxError) and exc.filename == filename:
        line = exc.lineno
        message = exc.msg or str(exc)
        text = "".join(traceback.format_exception_only(type(exc), exc))
    else:
        message = str(exc)
        # Drop the agent's own frames above the block.
        start = tb
        while start is not None and start.tb_frame.f_code.co_filename != filename:
            start = start.tb_next
        if start is not None:
            line = start.tb_lineno
            tb = start
        text = _format_traceback(exc, tb, code, filename)
    return {
        "type": type(exc).__name__,
        "message": message,
        "line": line,
        "traceback": text.rstrip("\n"),
    }


def check_code(code: str, compile_fn: Callable[[str], Any] = _compile) -> dict[str, Any] | None:
    """Compile only. Returns an error dict for a syntax error, else None."""
    try:
        compile_fn(code)
    except BaseException as exc:
        return error_info(exc, code)
    return None


def run_code(
    code: str,
    namespace: dict[str, Any],
    compile_fn: Callable[[str], Any] = _compile,
) -> dict[str, Any] | None:
    """Execute `code` in `namespace`. Returns None on success, else an error dict.

    Catches BaseException on purpose: `exit()` in live code must not take the
    calling thread (and with it the agent) down.
    """
    try:
        exec(compile_fn(code), namespace)
    except BaseException as exc:
        return error_info(exc, code)
    return None
