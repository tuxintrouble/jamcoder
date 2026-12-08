import time

from jamcoder.osc_window import format_item, format_payload


def test_lines_have_time_lead_and_message():
    sent = time.mktime((2026, 12, 7, 21, 5, 9, 0, 0, -1)) + 0.25
    item = {"t": sent, "ahead": 0.25, "lines": ["/g_new 1001 1 1", "/s_new pluck 1001"]}
    assert format_item(item) == [
        "21:05:09.250  +0.250  /g_new 1001 1 1",
        "21:05:09.250  +0.250  /s_new pluck 1001",
    ]
    assert format_item({"t": sent, "ahead": None, "lines": ["/n_free 7"]}) == [
        "21:05:09.250          /n_free 7"
    ]
    assert format_item(item, "PLUCK") == ["21:05:09.250  +0.250  /s_new pluck 1001"]


def test_dropped_messages_are_said():
    payload = {"items": [{"t": 0, "lines": ["/n_free 1"]}], "dropped": 12}
    assert format_payload(payload)[-1] == "… 12 more not shown (too many at once)"
    assert format_payload({"items": []}) == []
