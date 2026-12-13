"""The views as names in live code (jamcoder_agent/controllers/views.py)."""

import pytest

from jamcoder_agent import controllers
from jamcoder_agent.controllers import launch_grid, views


class Player:
    def __init__(self, name):
        self.id = name


@pytest.fixture
def sent():
    got = []
    views.set_hook(got.append)
    yield got
    views.set_hook(None)


def test_jcmix_binds_strips_for_every_device():
    mix = views.JcMix()
    mix.strips(Player("d1"), None, Player("b1"))
    mix[5].bind(Player("p1"))
    assert mix.names() == {"1": "d1", "3": "b1", "5": "p1"}
    mix[3].unbind()
    assert mix.names() == {"1": "d1", "5": "p1"}
    assert "5: p1" in repr(mix)
    mix.clear()
    assert mix.names() == {}
    with pytest.raises(IndexError):
        mix[0]


def test_jcpar_focus_and_page_go_to_the_ide_as_nav(sent):
    views.jcpar.focus(Player("b1")).page(2)
    views.jcpar.focus("p1")
    assert [(e["action"], e["column"]) for e in sent] == [
        ("focus", "b1"), ("page_to", "2"), ("focus", "p1"),
    ]  # fmt: skip
    assert {e["event"] for e in sent} == {"nav"} and sent[0]["device"] == "code"


def test_jclaunch_presses_like_the_launcher_view(monkeypatch):
    got = []
    monkeypatch.setattr(launch_grid, "_launch_hook", got.append)
    views.jclaunch.launch(2, 3).scene(1).stop(4).stop_all()
    assert [{k: v for k, v in e.items() if k not in ("other", "device")} for e in got] == [
        {"pad": [2, 3]}, {"scene": 1}, {"track": 4}, {"stop_all": True},
    ]  # fmt: skip


def test_jckey_is_the_keyboard_code_made(monkeypatch):
    class Keys:
        volume = "cc7"

    keys = Keys()
    monkeypatch.setattr(controllers, "active_keyboard", lambda: keys)
    monkeypatch.setattr(views, "active_keyboard", lambda: keys)
    assert views.jckey.volume == "cc7"
    views.jckey.own_volume = False
    assert keys.own_volume is False


def test_jcfix_takes_pages_of_player_parameters():
    fix = views.JcFix()
    assert "page(n" in repr(fix)
    fix.page(1, knobs=["b1.lpf", None], faders=["p1.atk"])
    assert repr(fix) == "jcfix(1: b1.lpf, p1.atk)"
    with pytest.raises(ValueError):
        fix.page(2, knobs=["lpf"])
    with pytest.raises(IndexError):
        fix.page(0)
