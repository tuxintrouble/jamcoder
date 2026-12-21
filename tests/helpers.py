"""Stand-ins the agent-side tests share (without Renardo): a value holder
for a TimeVar and players that keep what is set on them."""


class Var:
    """A TimeVar as the controllers use it: only `.value`."""

    def __init__(self, value):
        self.value = value


class Player:
    """Keeps every attribute set on it in `attr` (amplify, pan …)."""

    def __init__(self):
        self.attr = {}

    def __setattr__(self, name, value):
        if name == "attr":
            object.__setattr__(self, name, value)
        else:
            self.attr[name] = value


class MixPlayer(Player):
    """A player the mixer can ask whether it plays."""

    isplaying = stopping = False


def fake_mido(monkeypatch) -> None:
    """`mido` as far as sending goes: it is in Renardo's venv, not in ours."""
    import sys
    import types

    def message(type, **fields):
        return types.SimpleNamespace(type=type, **fields)

    monkeypatch.setitem(sys.modules, "mido", types.SimpleNamespace(Message=message))
