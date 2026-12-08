"""The analysis tap against a pretend scsynth on a local UDP socket."""

import socket
import threading

from jamcoder_agent import audio


class FakeScsynth:
    """Answers /n_query, /s_new and /c_getn like scsynth."""

    def __init__(self, has_def: bool = True, running: bool = False) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.settimeout(0.05)
        self.port = self.sock.getsockname()[1]
        self.has_def, self.running, self.seen = has_def, running, []
        self.stale = False  # the buses still hold what a freed synth wrote
        self.stop = False
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while not self.stop:
            try:
                data, sender = self.sock.recvfrom(65536)
            except OSError:
                continue
            address, args = audio.parse(data)
            self.seen.append(address)
            reply = None
            if address == "/n_query":
                reply = (
                    audio.message("/n_info", audio.NODE, 0, -1, -1, 0)
                    if self.running
                    else audio.message("/fail", "/n_query", f"Node {audio.NODE} not found")
                )
            elif address == "/s_new":
                if self.has_def:
                    self.running = True
                else:
                    reply = audio.message("/fail", "/s_new", "SynthDef not found")
            elif address == "/n_free":
                self.running = False
            elif address == "/c_getn" and (self.running or self.stale):
                values = [0.5, 0.25, 0.75, 0.0] + [i / 16 for i in range(16)] + [0.1] * 64
                reply = audio.message("/c_setn", audio.BUS, audio.COUNT, *map(float, values))
            if reply is not None:
                self.sock.sendto(reply, sender)


def test_osc_messages_go_there_and_back():
    data = audio.message("/s_new", "x", 7, 1.5, "out")
    assert len(data) % 4 == 0
    address, args = audio.parse(data)
    assert address == "/s_new" and args[0] == "x" and args[1] == 7 and args[3] == "out"
    assert abs(args[2] - 1.5) < 1e-6
    assert audio.parse(b"nonsense") is None
    assert "SynthDef(\\jamcoder_analysis" in audio.SCD and str(audio.BUS) in audio.SCD


def test_tap_loads_the_def_starts_the_synth_and_reads_frames(tmp_path):
    server = FakeScsynth()
    loaded = []
    now = [0.0]
    tap = audio.AudioTap("127.0.0.1", server.port, loaded.append, tmp_path, lambda: now[0])
    assert tap.poll() is None  # the def is being loaded
    assert loaded == [str(tmp_path / "jamcoder_analysis.scd")]
    assert (tmp_path / "jamcoder_analysis.scd").read_text().startswith("(")
    now[0] = 1.5  # the def is there: the synth starts
    tap.poll()
    frame = None
    for _ in range(20):
        frame = tap.poll() or frame
    assert server.running and frame is not None
    assert frame["level"] == [0.5, 0.25] and frame["peak"] == 0.75
    assert len(frame["bands"]) == 16 and len(frame["wave"]) == 64
    assert server.seen.count("/s_new") == 1
    now[0] = 4.0  # checked again: it runs, nothing new is started
    for _ in range(5):
        tap.poll()
    assert server.seen.count("/s_new") == 1 and tap.alive is True
    server.running = False  # freed (e.g. the server was restarted)
    now[0] = 6.5
    for _ in range(3):
        tap.poll()
    now[0] = 9.0
    tap.poll()
    assert server.seen.count("/s_new") == 2 and len(loaded) == 1
    tap.close()
    for _ in range(20):
        if not server.running:
            break
        threading.Event().wait(0.02)
    assert not server.running  # freed when nobody watches
    server.stop = True


def test_tap_loads_again_when_the_server_does_not_know_the_def(tmp_path):
    server = FakeScsynth(has_def=False)
    loaded, now = [], [0.0]
    tap = audio.AudioTap("127.0.0.1", server.port, loaded.append, tmp_path, lambda: now[0])
    tap.poll()
    now[0] = 1.5
    for _ in range(5):
        tap.poll()
    assert tap.def_missing and len(loaded) == 1
    now[0] = 5.0  # not yet: no flood of loads
    tap.poll()
    assert len(loaded) == 1
    now[0] = 12.0
    tap.poll()
    assert len(loaded) == 2
    tap.close()
    server.stop = True


def test_tap_without_a_server_returns_nothing(tmp_path):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    tap = audio.AudioTap("127.0.0.1", port, lambda path: None, tmp_path, lambda: 0.0)
    assert tap.poll() is None and tap.poll() is None
    tap.close()


def test_a_later_tap_starts_at_once_and_old_bus_values_are_no_frames(tmp_path):
    """Figures switched away and back: the synth was freed, the buses keep
    its last values. They must not go out as frames, and the def is known."""
    server = FakeScsynth()
    loaded, now = [], [0.0]
    first = audio.AudioTap("127.0.0.1", server.port, loaded.append, tmp_path, lambda: now[0])
    first.poll()
    now[0] = 1.5
    for _ in range(20):
        first.poll()
    assert server.running and len(loaded) == 1
    first.close()
    for _ in range(100):  # both arrive in their own time: wait for both
        if not server.running and "/c_fill" in server.seen:
            break
        threading.Event().wait(0.02)
    assert "/c_fill" in server.seen
    server.stale, server.has_def = True, False  # frozen values; nothing can start yet
    now[0] = 10.0
    tap = audio.AudioTap("127.0.0.1", server.port, loaded.append, tmp_path, lambda: now[0])
    assert [tap.poll() for _ in range(5)] == [None] * 5  # answered, but not ours
    server.has_def = True
    tap.def_missing = False
    tap.alive = False
    frames = []
    for step in range(30):
        now[0] = 10.3 + step * 0.1
        frames.append(tap.poll())
    assert server.running and frames[-1] is not None
    assert len(loaded) == 1  # the def was not loaded again
    tap.close()
    server.stop = True
