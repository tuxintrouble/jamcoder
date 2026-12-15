"""Finding and loading again the SynthDefs the server missed (a fake scsynth on UDP)."""

import socket
import threading
import time
from pathlib import Path

from jamcoder_agent import synthcheck
from jamcoder_agent.oscmsg import message, parse


class FakeScsynth:
    """Answers /sync, and /fail for /s_new of a def it does not know."""

    def __init__(self, known):
        self.known = set(known)
        self.created = []
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.sock.settimeout(0.1)
        self.running = True
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        while self.running:
            try:
                data, sender = self.sock.recvfrom(65536)
            except OSError:
                continue
            for packet in self._packets(data):
                self._answer(packet, sender)

    @staticmethod
    def _packets(data):
        """A message, or the messages of a bundle (`#bundle`, time tag, sized parts)."""
        if not data.startswith(b"#bundle"):
            return [data]
        out, at = [], 16
        while at + 4 <= len(data):
            size = int.from_bytes(data[at : at + 4], "big")
            out.append(data[at + 4 : at + 4 + size])
            at += 4 + size
        return out

    def _answer(self, data, sender):
        address, args = parse(data)
        if address == "/s_new":
            if args[0] in self.known:
                self.created.append(args)
            else:
                self.sock.sendto(message("/fail", "/s_new", "SynthDef not found"), sender)
        elif address == "/n_free":
            pass
        elif address == "/sync":
            self.sock.sendto(message("/synced", args[0]), sender)

    def close(self):
        self.running = False
        self.thread.join()
        self.sock.close()


CONFLICT = """<<<<<<< HEAD:renardo_lib/osc/scsyndef/tb303.scd
(
SynthDef(\\tb303, { old }).add;
)
=======
SynthDef(\\tb303, { new }).add;
>>>>>>> badc8940 (fix old synths):FoxDot/osc/scsyndef/tb303.scd
"""


def test_a_merge_conflict_keeps_the_later_side():
    assert synthcheck.resolve_conflicts(CONFLICT) == "SynthDef(\\tb303, { new }).add;\n"
    assert synthcheck.resolve_conflicts("SynthDef(\\pluck, {}).add;") is None


def test_missing_synths_are_loaded_again_and_the_rest_named(tmp_path):
    server = FakeScsynth({"pluck", "pads"})
    probe = synthcheck.Probe("127.0.0.1", server.port)
    loaded, said, files = [], [], []
    (tmp_path / "renardo").mkdir()

    def synth(name, text="SynthDef(...).add;"):
        path = tmp_path / "renardo" / f"{name}.scd"
        path.write_text(text)

        def add():
            loaded.append(name)
            if name not in ("radio", "tb303"):  # radio needs a UGen; tb303 cannot be read
                server.known.add(name)

        return add, str(path)

    def load_file(path):
        files.append(path)
        if "<<<<<<<" not in Path(path).read_text():
            server.known.add(path.rsplit("/", 1)[-1][:-4])

    names = ("pluck", "pads", "ppad", "prayerbell", "radio")
    synths = {name: synth(name) for name in names}
    synths["tb303"] = synth("tb303", CONFLICT)
    now = [0.0]  # the clock moves only by sleeping

    def sleep(seconds):
        now[0] += seconds

    try:
        still = synthcheck.repair(
            probe,
            synths,
            lambda text, level: said.append(text),
            sleep=sleep,
            load_file=load_file,
            folder=tmp_path / "cache",
            clock=lambda: now[0],
        )
    finally:
        probe.close()
        server.close()
    assert sorted(loaded) == ["ppad", "prayerbell", "radio"]  # tb303: straight to the copy
    assert files == [str(tmp_path / "cache" / "tb303.scd")]  # only a file with a conflict
    assert still == ["radio"]
    assert said[0].startswith("synthdefs: loaded 3 synths again")
    assert "mended a merge conflict in Renardo's tb303" in said[1]
    assert "radio" in said[2] and "sc3-plugins" in said[2]
    # asking makes no sound: amp 0 on a private bus
    assert all(args[args.index("amp") + 1] == 0.0 for args in server.created)
    assert all(args[args.index("bus") + 1] == synthcheck.PRIVATE_BUS for args in server.created)


def test_no_server_no_waiting_forever():
    free = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    free.bind(("127.0.0.1", 0))
    port = free.getsockname()[1]
    free.close()  # nobody listens there
    probe = synthcheck.Probe("127.0.0.1", port)
    slept = []
    try:
        result = synthcheck.repair(
            probe, {"pluck": (lambda: None, "")}, lambda *a: None, sleep=slept.append
        )
    finally:
        probe.close()
    assert result is None and sum(slept) >= synthcheck.READY_SECONDS


def test_the_probes_stay_out_of_the_log_while_it_asks(monkeypatch):
    from jamcoder_agent import sclang_pipe

    monkeypatch.setattr(synthcheck, "QUIET_AFTER_SECONDS", 0.05)
    seen = []

    class Silent:
        def ready(self):
            seen.append(set(sclang_pipe.QUIET_NAMES))
            return False

    synthcheck.repair(
        Silent(), {"brass": (None, "")}, lambda text, level: None, running=lambda: False
    )
    assert "brass" in seen[0]
    deadline = time.monotonic() + 2
    while "brass" in sclang_pipe.QUIET_NAMES and time.monotonic() < deadline:
        time.sleep(0.01)
    assert "brass" not in sclang_pipe.QUIET_NAMES  # afterwards real errors show again


def test_it_waits_while_renardo_still_loads():
    class Loading:
        """Renardo's own loading: two synths more arrive with each look."""

        def __init__(self):
            self.missing = ["a", "b", "c", "d", "e"]

        def has(self, name):
            return name not in self.missing

        def look(self):
            del self.missing[:2]

    probe = Loading()
    looks = []

    def sleep(seconds):
        looks.append(seconds)
        probe.look()

    assert synthcheck._settled(probe, list("abcdef"), lambda: True, sleep) == []
    assert looks == [synthcheck.SETTLE_SECONDS] * 3


def test_load_until_loads_again_while_the_server_does_not_have_them():
    from jamcoder_agent import synthcheck

    class Probe:
        def __init__(self):
            self.defs = set()

        def has(self, name):
            return name in self.defs

    probe, loads, now = Probe(), [], [0.0]

    def load():
        loads.append(now[0])
        if len(loads) == 3:  # the first two requests were lost
            probe.defs.update({"a", "b"})

    def sleep(seconds):
        now[0] += seconds

    have = synthcheck.load_until(probe, ["a", "b"], load, seconds=60, again=3,
                                 sleep=sleep, clock=lambda: now[0])  # fmt: skip
    assert have == {"a", "b"} and len(loads) == 3 and now[0] < 10
    probe.defs.clear()
    loads.clear()
    assert synthcheck.load_until(probe, ["a"], lambda: None, seconds=5, again=3,
                                 sleep=sleep, clock=lambda: now[0]) == set()  # fmt: skip
