"""The agent fills a buffer of the server in parts, in order (a fake scsynth)."""

import socket
import threading

from jamcoder_agent import tables
from jamcoder_agent.oscmsg import message, parse


class FakeServer:
    def __init__(self) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.addr, self.port = "127.0.0.1", self.sock.getsockname()[1]
        self.got: list = []
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while True:
            data, sender = self.sock.recvfrom(65536)
            address, args = parse(data)
            self.got.append((address, args))
            if address == "/b_alloc":
                self.sock.sendto(message("/done", "/b_alloc", args[0]), sender)
            elif address == "/sync":
                self.sock.sendto(message("/synced", args[0]), sender)


def test_a_table_in_parts_is_made_then_filled():
    server = FakeServer()

    class Samples:
        _buffers = [None] * 1024

    said, finished = [], threading.Event()

    def done(ok, text):
        said.append((ok, text))
        if len(said) == 2:
            finished.set()

    values = [float(i) for i in range(2500)]
    tables.load(server, Samples, 1023, values[:1500], done, 0, 2500)
    tables.load(server, Samples, 1023, values[1500:], done, 1500, 2500)
    assert finished.wait(5)
    assert said == [(True, "1500 numbers in buffer 1023"), (True, "2500 numbers in buffer 1023")]
    allocs = [a for a in server.got if a[0] == "/b_alloc"]
    assert allocs == [("/b_alloc", [1023, 2500, 1])]  # made once, for all of it
    sets = [(a[1][1], a[1][2]) for a in server.got if a[0] == "/b_setn"]
    assert sets == [(0, 1000), (1000, 500), (1500, 1000)]  # in order, after the alloc
    assert Samples._buffers[1023] is not None  # Renardo puts no sample there


def test_a_buffer_holding_a_sample_is_left_alone():
    server = FakeServer()

    class Samples:
        _buffers = [None] * 1023 + [object()]

    said, finished = [], threading.Event()
    tables.load(server, Samples, 1023, [1.0], lambda ok, t: (said.append(ok), finished.set()))
    assert finished.wait(5) and said == [False]
    assert not any(a[0] == "/b_alloc" for a in server.got)
