import socket
import struct
import threading
import types

from jamcoder.monitor import Monitor, monitor_text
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


def test_monitor_sample_finds_the_server_process():
    class Process:
        info = {"name": "scsynth"}
        calls = 0

        def is_running(self):
            return True

        def cpu_percent(self, interval=None):
            Process.calls += 1
            return 4.5

    fake = types.SimpleNamespace(
        cpu_percent=lambda interval=None: 20.0,
        virtual_memory=lambda: types.SimpleNamespace(percent=33.0),
        process_iter=lambda attrs: [types.SimpleNamespace(info={"name": "bash"}), Process()],
        Error=RuntimeError,
    )
    monitor = Monitor(lambda name, payload: None)
    assert monitor.sample(fake) == {"cpu": 20.0, "ram": 33.0, "sc_cpu": None}  # primes first
    assert monitor.sample(fake) == {"cpu": 20.0, "ram": 33.0, "sc_cpu": 4.5}


def test_meters_for_the_toolbar():
    from jamcoder.monitor import meters

    assert meters(None, None) == [("CPU", None, False), ("RAM", None, False), ("SC", None, False)]
    found = meters({"cpu": 90.0, "ram": 41.0}, {"avg_cpu": 3.0, "peak_cpu": 85.0})
    assert found == [("CPU", 90.0, True), ("RAM", 41.0, False), ("SC", 3.0, True)]
    assert meters({"cpu": 1.0, "ram": 2.0, "sc_cpu": 9.0}, None)[2] == ("SC", 9.0, False)
