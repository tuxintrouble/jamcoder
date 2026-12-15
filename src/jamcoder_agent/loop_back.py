"""`loop(…, tempo=…, rate=-1)` backwards from the right place.

Renardo plays a `loop` with a negative rate from `pos` moved on by `sus`,
so it ends where it would have begun (`Player.new_message_header`,
renardo-internals.md). It moves it by `sus` beats of the clock, though,
while the file runs at `bpm / tempo` of its speed: with the clock at 140
and `tempo=120` a reversed slice began 1/7 too early in the file and ran
into the one before it. This moves it the rest of the way, to `sus` beats
of the file. Without `tempo=` (or at the file's own tempo) nothing changes."""

from __future__ import annotations

from typing import Any


def install() -> bool:
    """Wraps `Player.new_message_header` once; False without Renardo."""
    try:
        from renardo_lib.Players import Player
    except Exception:  # not in Renardo (tests)
        return False
    if getattr(Player, "_jc_loop_back", False):
        return True
    original = Player.new_message_header

    def hooked(self, event, **kwargs):
        try:  # read first: Renardo writes `sus` in seconds into the event
            sus = kwargs.get("sus", event.get("sus"))
            tempo = kwargs.get("tempo", self.event.get("tempo"))
        except Exception:
            sus = tempo = None
        message = original(self, event, **kwargs)
        try:
            if self.synthdef == "loop":
                fix(message, sus, tempo, self.metro)
        except Exception as exc:  # the note goes out as Renardo made it
            print(f"[jamcoder] loop backwards: {exc!r}", flush=True)
        return message

    Player.new_message_header = hooked
    Player._jc_loop_back = True
    return True


def fix(message: dict, sus: Any, tempo: Any, metro: Any) -> None:
    """The message's `pos` moved on by `sus` beats of the file, not of the
    clock; `sus` in beats, `tempo` the file's (`tempo=`), as the player has them."""
    if not message.get("rate", 0) < 0 or tempo in (None, 0) or sus is None:
        return
    factor = metro.bpm / tempo  # what Renardo multiplied `rate` by
    message["pos"] = message["pos"] + metro.beat_dur(sus) * (factor - 1)
