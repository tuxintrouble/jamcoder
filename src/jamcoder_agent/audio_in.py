"""`audioin` without seams: notes of Renardo's live input synth that follow
each other crossfade, and come out in step with the input (audio_in.scd).

Renardo builds a note's bundle in `Server.get_bundle`; for `audioin` this
swaps the synth (`get_synth_node`) and the exit (`get_exit_node`, Renardo's
makeSound) for JamCoder's pair, once the server has both. Until then, or if
anything goes wrong here, a note is built as Renardo builds it."""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

SOURCE = "audioin"
SYNTH = "jamcoder_audioin"
EXIT = "jamcoder_makesound_live"
DEF_FILE = Path(__file__).with_name("audio_in.scd")
PROBE_NODE = 1_999_995  # next to synthcheck's, bounce's and live play's own


class AudioIn:
    def __init__(self, server: Any, report: Callable[[BaseException], None]) -> None:
        self.server, self.report = server, report
        self.ready = False  # the server has both defs
        self._local = threading.local()  # a note for `audioin` is being built
        self.message_class: Any = None  # Renardo's OSCMessage, once needed

    def install(self, load: bool = True) -> None:
        server = self.server
        make, synth_node, exit_node = server.get_bundle, server.get_synth_node, server.get_exit_node
        local = self._local

        def get_bundle(synthdef, *args, **kwargs):
            local.on = self.ready and synthdef == SOURCE
            try:
                return make(synthdef, *args, **kwargs)
            finally:
                local.on = False

        def get_synth_node(node, bus, group_id, synthdef, packet):
            if getattr(local, "on", False):
                try:
                    renamed = SimpleNamespace(name=SYNTH, bus_name=synthdef.bus_name)
                    return synth_node(node, bus, group_id, renamed, packet)
                except Exception as exc:  # the note sounds anyway
                    self._give_up(exc)
            return synth_node(node, bus, group_id, synthdef, packet)

        def get_exit_node(node, bus, group_id, packet):
            if getattr(local, "on", False):
                try:
                    if self.message_class is None:
                        from renardo_lib.OSC3 import OSCMessage

                        self.message_class = OSCMessage
                    args = exit_args(server.nextnodeID(), bus, group_id, packet)
                    msg = self.message_class("/s_new")
                    msg.append(args)
                    return msg, args[1]
                except Exception as exc:
                    self._give_up(exc)
            return exit_node(node, bus, group_id, packet)

        server.get_bundle = get_bundle
        server.get_synth_node = get_synth_node
        server.get_exit_node = get_exit_node
        if load:
            self.load()

    def _give_up(self, exc: BaseException) -> None:
        self.ready = False
        self._local.on = False
        self.report(exc)

    def load(self) -> None:
        """Let sclang compile the pair; ask the server in a thread when it has it."""
        from . import sclang_pipe

        sclang_pipe.QUIET_NAMES.update((SYNTH, EXIT))  # the questions stay out of the log
        threading.Thread(target=self._ask, daemon=True, name="audio-in").start()

    def _ask(self) -> None:
        from .synthcheck import Probe, load_until

        probe = Probe(str(self.server.addr), int(self.server.port), node=PROBE_NODE)
        try:
            names = (EXIT, SYNTH)
            have = load_until(probe, names, lambda: self.server.loadSynthDef(str(DEF_FILE)))
            self.ready = len(have) == len(names)
            if not self.ready:
                print("[ide-agent] audioin as Renardo plays it (defs not loaded)", flush=True)
        except Exception as exc:
            self.report(exc)
        finally:
            probe.close()


def exit_args(node: int, bus: int, group_id: int, packet: dict) -> list[Any]:
    """JamCoder's exit for a note, as Renardo's `get_exit_node` builds its own."""
    return [EXIT, node, 1, group_id, "bus", bus, "sus", float(packet["sus"])]
