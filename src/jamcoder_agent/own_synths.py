"""Synths of one's own: .scd files written in the IDE, played as Renardo's.

A synth is registered as Renardo's `LiveSynthDef` (its entry in `SynthDefs`
and a name in the namespace: `p1 >> name()`), its code goes to a file of
ours and sclang loads it (`Server.loadSynthDef`, Renardo's /foxdot). Then
the server is asked until it has the def: sclang says nothing back, so a
def not there in time did not compile (its error is in sclang's log).

Renardo's own synths keep their names: one of ours may not replace them.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Callable
from pathlib import Path

PROBE_NODE = 1_999_989  # next to cue's own
LOAD_SECONDS = 8.0
_NAME = re.compile(r"[a-z_]\w*\Z")
_DEF_NAME = re.compile(r"SynthDef(?:\.new)?\s*\(\s*(?:\\(\w+)|['\"](\w+)['\"])")


def def_name(code: str) -> str | None:
    r"""The name in `SynthDef(\name, …)`, or None."""
    found = _DEF_NAME.search(code)
    return (found.group(1) or found.group(2)) if found else None


class OwnSynths:
    def __init__(self, namespace: dict, folder: Path, report: Callable[[BaseException], None]):
        """`folder`: where the code goes for sclang (the agent's cache)."""
        self.namespace, self.folder, self.report = namespace, Path(folder), report
        self.names: set[str] = set()  # ours, loaded or being loaded
        self._lock = threading.Lock()
        self._quiet: dict[str, int] = {}  # loads asking the server, by name
        self._lock_quiet = threading.Lock()

    def check(self, name: str, code: str) -> str:
        """Why `code` cannot be the synth `name`, or ""."""
        if not _NAME.match(name):
            return f"{name!r}: a synth's name is lower case letters, digits and _"
        found = def_name(code)
        if found is not None and found != name:
            return f"the SynthDef is called {found!r}, the file {name!r}"
        defs = self.namespace.get("SynthDefs") or {}
        if name in defs and name not in self.names:
            return f"{name!r} is Renardo's own synth: choose another name"
        return ""

    def load(self, name: str, code: str, done: Callable[[bool, str], None]) -> None:
        """Load in the background; `done(ok, message)` when the server has it
        or after LOAD_SECONDS."""
        why = self.check(name, code)
        if why:
            done(False, why)
            return
        threading.Thread(
            target=self._load, args=(name, code, done), name=f"synth-{name}", daemon=True
        ).start()

    def _load(self, name: str, code: str, done: Callable[[bool, str], None]) -> None:
        from . import sclang_pipe
        from .synthcheck import QUIET_AFTER_SECONDS, Probe, load_until

        with self._lock_quiet:
            self._quiet[name] = self._quiet.get(name, 0) + 1
            sclang_pipe.QUIET_NAMES.add(name)  # the questions stay out of the log
        try:
            with self._lock:
                path = self._write(name, code)
                self._register(name, path)
                server = self.namespace["Clock"].server
                probe = Probe(str(server.addr), int(server.port), node=PROBE_NODE)
                try:
                    from .oscmsg import bundle, message

                    # the old one would answer at once; quiet if there is none
                    probe.sock.send(bundle(message("/error", -1), message("/d_free", name)))
                    have = load_until(
                        probe, [name], lambda: server.loadSynthDef(str(path)), seconds=LOAD_SECONDS
                    )
                finally:
                    probe.close()
            if name in have:
                done(True, f"{name}: loaded")
            else:
                done(False, f"{name}: not loaded (an error in the code? see the log)")
        except Exception as exc:
            self.report(exc)
            done(False, f"{name}: {exc}")
        finally:  # later on, a "not found" is news again (sclang's lines come late)
            timer = threading.Timer(QUIET_AFTER_SECONDS, self._loud, (name,))
            timer.daemon = True
            timer.start()

    def _loud(self, name: str) -> None:
        """Its "not found" in the log again, once no load of it is asking."""
        from . import sclang_pipe

        with self._lock_quiet:
            self._quiet[name] -= 1
            if not self._quiet[name]:
                del self._quiet[name]
                sclang_pipe.QUIET_NAMES.discard(name)

    def _write(self, name: str, code: str) -> Path:
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / f"{name}.scd"
        path.write_text(code, encoding="utf-8")
        return path

    def _register(self, name: str, path: Path) -> None:
        """In SynthDefs and the namespace, as Renardo's LiveSynthDef."""
        if name not in self.names:
            from renardo_lib.SynthDefManagement.SimpleSynthDefs import LiveSynthDef

            synth = LiveSynthDef(name)  # no code: it loads nothing itself
            self.namespace[name] = synth
            self.names.add(name)
        synth = self.namespace[name]
        synth.filename = str(path)
        synth.synth_added = True

    def load_folder(self, folder: Path, done: Callable[[bool, str], None]) -> list[str]:
        """Every .scd of `folder` (the IDE's synth folder), one by one."""
        names = []
        for path in sorted(Path(folder).glob("*.scd")):
            try:
                code = path.read_text(encoding="utf-8")
            except OSError as exc:
                done(False, f"{path.name}: {exc}")
                continue
            names.append(path.stem)
            self.load(path.stem, code, done)
        return names

    def state(self) -> list[str]:
        return sorted(self.names)
