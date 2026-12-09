"""Starting, finding and ending the Renardo process (no Tk).

Renardo must survive an IDE crash, so nothing ties it to the IDE's lifetime:
- its stdin is a pipe of which Renardo itself holds a write end (no EOF when
  the IDE dies; the agent's `shutdown` closes that end);
- its output goes to a log file, not to a pipe that would break;
- it runs in its own session, so Ctrl+C in the IDE's terminal does not reach it.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import signal
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import psutil

from ... import paths

try:
    import fcntl
except ImportError:  # not on Windows
    fcntl = None

SRC_DIR = Path(__file__).resolve().parents[3]  # .../src
POSIX = os.name == "posix"


def default_state_dir() -> Path:
    return paths.user_dir("cache")


def renardo_places(home: Path, windows: bool, environ=None) -> list[Path]:
    """Where Renardo's starter usually is, when it is not on the PATH (pipx
    puts its folder there only for shells started after the installation)."""
    environ = os.environ if environ is None else environ
    if not windows:
        return [home / ".local" / "bin" / "renardo"]
    places = [home / ".local" / "bin" / "renardo.exe"]  # pipx
    places.append(home / "pipx" / "venvs" / "renardo" / "Scripts" / "renardo.exe")  # older pipx
    roaming = environ.get("APPDATA")
    if roaming:  # pip install --user renardo
        python = Path(roaming) / "Python"
        if python.is_dir():
            versions = sorted(python.glob("Python3*"), reverse=True)
            places += [version / "Scripts" / "renardo.exe" for version in versions]
    return places


def find_renardo() -> str | None:
    found = shutil.which("renardo")
    if found:
        return found
    for candidate in renardo_places(Path.home(), os.name == "nt"):
        if candidate.exists():
            return str(candidate)
    return None


def agent_path(src_dir: Path = SRC_DIR, cache: Path | None = None) -> Path:
    """The folder Renardo gets at the front of its `sys.path` to find the agent.

    From a checkout that is `src`: only our two packages are there. Installed
    with pip it would be the IDE's site-packages, with packages built for
    another Python that Renardo must never import instead of its own. Then
    the agent (standard library only) is copied to a folder of its own."""
    try:
        foreign = [
            entry.name
            for entry in src_dir.iterdir()
            if not entry.name.startswith(("jamcoder", "__pycache__", "."))
        ]
        if not foreign:
            return src_dir
        target = (default_state_dir() if cache is None else cache) / "agent"
        package = target / "jamcoder_agent"
        shutil.rmtree(package, ignore_errors=True)  # no file of an older version stays
        shutil.copytree(
            src_dir / "jamcoder_agent", package, ignore=shutil.ignore_patterns("__pycache__")
        )
        return target
    except OSError:
        return src_dir


def bootstrap_line(
    port: int, token: str, src_dir: Path = SRC_DIR, keepalive_fd: int | None = None
) -> str:
    """The single line sent to Renardo's stdin (must contain no blank line)."""
    extra = "" if keepalive_fd is None else f", keepalive_fd={keepalive_fd}"
    return (
        f"import sys; sys.path.insert(0, {str(src_dir)!r}); import jamcoder_agent; "
        f"jamcoder_agent.start(port={port}, token={token!r}{extra})"
    )


def sclang_running() -> bool:
    """True if a SuperCollider language process exists (ours or someone else's).

    Renardo's `--boot` crashes in that case: it starts no sclang of its own
    and then reads from one it does not have.
    """
    try:
        return any("sclang" in (p.info["name"] or "") for p in psutil.process_iter(["name"]))
    except psutil.Error:
        return False


def split_arguments(text: str) -> list[str]:
    """'--pipe', '-m renardo --pipe' or Pulsardo's '-m,renardo,--pipe' as a list."""
    try:
        parts = shlex.split(text.replace(",", " "))
    except ValueError:  # an open quote
        parts = text.replace(",", " ").split()
    return parts or ["--pipe"]


def build_command(executable: str, boot: bool, arguments: list[str] | None = None) -> list[str]:
    """The program with its arguments. Pipe mode is always on, because the
    agent arrives over stdin; `boot` alone decides about --boot."""
    arguments = [a for a in (arguments or ["--pipe"]) if a not in ("--boot", "-b")]
    if "--pipe" not in arguments and "-p" not in arguments:
        arguments.append("--pipe")
    return [executable, *arguments] + (["--boot"] if boot else [])


def sample_path_code(folders: list[str]) -> str:
    """One line that adds folders to where Renardo looks for sample files
    (`Samples.addAPath`), each only once."""
    paths = [os.path.abspath(os.path.expanduser(folder)) for folder in folders if folder]
    if not paths:
        return ""
    return f"[Samples.addAPath(_p) for _p in {paths!r} if _p not in Samples._paths]"


def build_env(sc3_plugins: bool, base: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ if base is None else base)
    env["PYTHONUNBUFFERED"] = "1"  # output goes to a file and would be block-buffered
    if sc3_plugins:
        env["SC3_PLUGINS"] = "1"  # read by renardo_lib/Settings/conf.py, like Pulsardo
    else:
        env.pop("SC3_PLUGINS", None)
    return env


# --- session file -------------------------------------------------------------


@dataclass
class Session:
    pid: int
    port: int
    token: str
    log: str

    @staticmethod
    def path(state_dir: Path) -> Path:
        return state_dir / "session.json"

    def save(self, state_dir: Path) -> None:
        state_dir.mkdir(parents=True, exist_ok=True)
        path = self.path(state_dir)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # holds the token
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f)

    @classmethod
    def load(cls, state_dir: Path) -> Session | None:
        try:
            data = json.loads(cls.path(state_dir).read_text(encoding="utf-8"))
            return cls(int(data["pid"]), int(data["port"]), str(data["token"]), str(data["log"]))
        except (OSError, ValueError, KeyError, TypeError):
            return None

    @classmethod
    def remove(cls, state_dir: Path) -> None:
        try:
            cls.path(state_dir).unlink()
        except OSError:
            pass


# --- process ----------------------------------------------------------------------


def launch(
    command: list[str], env: dict[str, str], log_path: Path, port: int, token: str
) -> subprocess.Popen:
    """Start Renardo and queue the bootstrap line on its stdin.

    The line can be written right away: it waits in the pipe until Renardo
    reads stdin. Raises OSError if the executable cannot be started.
    """
    log_path.parent.mkdir(parents=True, exist_ok=True)
    # Append mode: when the IDE cuts the log (cut_log), Renardo writes on at
    # the new end instead of at its old offset behind a gap of zero bytes.
    with open(log_path, "ab") as log:
        if not POSIX:  # no fd passing: Renardo ends when the IDE's pipe closes
            proc = subprocess.Popen(
                command, env=env, stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT
            )
            proc.stdin.write((bootstrap_line(port, token, agent_path()) + "\n\n").encode())
            proc.stdin.flush()
            return proc
        read_fd, write_fd = os.pipe()
        try:
            proc = subprocess.Popen(
                command,
                env=env,
                stdin=read_fd,
                stdout=log,
                stderr=subprocess.STDOUT,
                pass_fds=(write_fd,),
                start_new_session=True,
            )
            line = bootstrap_line(port, token, agent_path(), keepalive_fd=write_fd) + "\n\n"
            os.write(write_fd, line.encode())
        finally:
            os.close(read_fd)
            os.close(write_fd)
        return proc


def keep_previous_log(log_path: Path) -> None:
    """Before a start truncates the log: the last run's stays as renardo.log.1."""
    try:
        os.replace(log_path, log_path.with_name(log_path.name + ".1"))
    except OSError:
        pass


def cut_log(log_path: Path, limit: int) -> bool:
    """Cut a log that grew past `limit` bytes; its text stays as renardo.log.1.

    Lines Renardo writes between the copy and the cut are lost; at the
    limit's size that is rare and only console text."""
    try:
        if log_path.stat().st_size <= limit:
            return False
        shutil.copyfile(log_path, log_path.with_name(log_path.name + ".1"))
        os.truncate(log_path, 0)
        return True
    except OSError:
        return False


def lock_file(path: Path):
    """An exclusive lock, held as long as the returned file is open. OSError
    if another process holds it."""
    handle = open(path, "a+")  # noqa: SIM115 - kept open on purpose
    if fcntl is None:
        return handle
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        raise
    return handle


def is_renardo(pid: int) -> bool:
    """Is this process a Renardo? A pid from an old session file may belong
    to something else by now."""
    try:
        return any("renardo" in part.lower() for part in psutil.Process(pid).cmdline())
    except psutil.Error:
        return False


def is_alive(pid: int) -> bool:
    try:
        return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except psutil.Error:
        return False


def _wait_gone(pid: int, proc: subprocess.Popen | None, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while True:
        if proc is not None:
            if proc.poll() is not None:
                return True
        elif not is_alive(pid):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)


def _signal(pid: int, sig: int) -> None:
    """Signal Renardo's whole session (it may have booted sclang/scsynth)."""
    try:
        if POSIX:
            os.killpg(pid, sig)
        else:
            os.kill(pid, sig)
    except OSError:
        pass


def end_process(pid: int, proc: subprocess.Popen | None = None, grace: float = 3.0) -> str:
    """Make sure Renardo is gone. Returns how it ended: exited, terminated or killed.

    Waits `grace` seconds for a clean exit first (the caller has asked the
    agent to shut down), then escalates. Leftover children are ended too.
    """
    how = "exited"
    if not _wait_gone(pid, proc, grace):
        how = "terminated"
        _signal(pid, signal.SIGTERM)
        if not _wait_gone(pid, proc, 2.0):
            how = "killed"
            _signal(pid, signal.SIGKILL if POSIX else signal.SIGTERM)
            _wait_gone(pid, proc, 2.0)
    elif POSIX:
        _signal(pid, signal.SIGTERM)  # Renardo does not stop the sclang it booted
    return how
