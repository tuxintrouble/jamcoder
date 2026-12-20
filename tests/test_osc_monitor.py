import os
import socket
import struct
import threading
import types

from jamcoder.monitor import Monitor, cpu_shares, monitor_text
from jamcoder_agent import osc


def reply_packet(avg=3.25, peak=7.5):
    return (
        b"/status.reply\0\0\0"
        + b",iiiiiffdd\0\0"
        + struct.pack(">iiiiiffdd", 1, 80, 12, 3, 150, avg, peak, 48000.0, 47999.9)
    )


def test_status_request_is_padded_osc():
    assert osc.STATUS_REQUEST == b"/status\0,\0\0\0"


def test_parse_status_reply():
    assert osc.parse_status_reply(reply_packet()) == {
        "ugens": 80,
        "synths": 12,
        "groups": 3,
        "synthdefs": 150,
        "avg_cpu": 3.2,
        "peak_cpu": 7.5,
    }
    assert osc.parse_status_reply(b"/done\0\0\0,\0\0\0") is None
    assert osc.parse_status_reply(b"garbage") is None
    assert osc.parse_status_reply(reply_packet()[:30]) is None


def test_query_status_against_a_fake_scsynth():
    server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server.bind(("127.0.0.1", 0))

    def answer():
        data, sender = server.recvfrom(1024)
        if data == osc.STATUS_REQUEST:
            server.sendto(reply_packet(), sender)

    thread = threading.Thread(target=answer, daemon=True)
    thread.start()
    port = server.getsockname()[1]
    assert osc.query_status("127.0.0.1", port, timeout=1)["synths"] == 12
    thread.join(1)
    assert osc.query_status("127.0.0.1", port, timeout=0.05) is None  # nobody answers
    server.close()


def test_monitor_text_and_overload():
    assert monitor_text(None, None) == ("", False)
    assert monitor_text({"cpu": 12.4, "ram": 41.0, "sc_cpu": None}, None) == (
        "CPU 12%  RAM 41%",
        False,
    )
    server = {"avg_cpu": 3.2, "peak_cpu": 7.5, "synths": 12}
    assert monitor_text({"cpu": 12.4, "ram": 41.0}, server) == (
        "CPU 12%  RAM 41%  sc 3% (peak 8%) 12 synths",
        False,
    )
    assert monitor_text({"cpu": 12.0, "ram": 41.0, "sc_cpu": 9.0}, None)[0].endswith("sc 9%")
    assert monitor_text({"cpu": 90.0, "ram": 41.0}, None)[1] is True
    assert monitor_text({"cpu": 10.0, "ram": 95.0}, None)[1] is True
    assert monitor_text(None, {"avg_cpu": 50.0, "peak_cpu": 85.0, "synths": 200})[1] is True


class FakeProcess:
    def __init__(self, pid, name, load):
        self.pid, self.info, self.load = pid, {"name": name}, load
        self.read = False

    def is_running(self):
        return self.load is not None

    def cpu_percent(self, interval=None):
        if self.load is None:
            raise RuntimeError("gone")
        read, self.read = self.read, True
        return self.load if read else 0.0  # the first call only primes


def test_monitor_sample_says_whose_load_it_is():
    server, language = FakeProcess(7, "scsynth", 8.0), FakeProcess(8, "sclang.exe", 2.0)
    others = {os.getpid(): FakeProcess(1, "python", 12.0), 5: FakeProcess(5, "python", 20.0)}
    found = {**others, 7: server, 8: language}
    fake = types.SimpleNamespace(
        cpu_percent=lambda interval=None: 20.0,
        cpu_count=lambda: 4,
        virtual_memory=lambda: types.SimpleNamespace(percent=33.0),
        process_iter=lambda attrs: [FakeProcess(2, "bash", 1.0), language, server],
        Process=found.__getitem__,
        Error=RuntimeError,
    )
    runtime = [5]
    monitor = Monitor(lambda name, payload: None, lambda: runtime[0])
    first = {"cpu": 20.0, "ram": 33.0, "sc_cpu": None, "shares": {}}
    assert monitor.sample(fake) == first
    second = monitor.sample(fake)
    assert second["sc_cpu"] == 8.0
    assert second["shares"] == {"JamCoder": 3.0, "Renardo": 5.0, "SuperCollider": 2.5}
    others[5].load = None  # Renardo has ended, or there is none
    assert "Renardo" not in monitor.sample(fake)["shares"]
    runtime[0] = None
    assert set(monitor.sample(fake)["shares"]) == {"JamCoder", "SuperCollider"}


def test_the_cpu_tooltip():
    assert cpu_shares(None) == "" and cpu_shares({"cpu": None}) == ""
    assert cpu_shares({"cpu": 12.0}) == "the whole computer 12%"
    shares = {"JamCoder": 3.0, "Renardo": 5.2, "SuperCollider": 2.4}
    assert cpu_shares({"cpu": 20.0, "shares": shares}).split("\n") == [
        "the whole computer 20%", "JamCoder 3%", "Renardo 5%", "SuperCollider 2%",
        "other programs 9%"]  # fmt: skip
    # measured a moment apart: never below nothing
    assert cpu_shares({"cpu": 5.0, "shares": shares}).endswith("other programs 0%")


def test_meters_for_the_toolbar():
    from jamcoder.monitor import meters

    assert meters(None, None) == [("CPU", None, False), ("RAM", None, False), ("SC", None, False)]
    found = meters({"cpu": 90.0, "ram": 41.0}, {"avg_cpu": 3.0, "peak_cpu": 85.0})
    assert found == [("CPU", 90.0, True), ("RAM", 41.0, False), ("SC", 3.0, True)]
    assert meters({"cpu": 1.0, "ram": 2.0, "sc_cpu": 9.0}, None)[2] == ("SC", 9.0, False)
