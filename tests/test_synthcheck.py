"""Finding and loading again the SynthDefs the server missed (a fake scsynth on UDP)."""

import socket
import threading
from pathlib import Path

from jamcoder_agent import synthcheck
from jamcoder_agent.audio import message, parse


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
    assert sorted(loaded) == ["ppad", "prayerbell", "radio", "tb303"]
    assert files == [str(tmp_path / "cache" / "tb303.scd")]  # only a file with a conflict
    assert still == ["radio"]
    assert said[0].startswith("synthdefs: 3 synths were missing")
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
