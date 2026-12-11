"""Check LivePlay's bundle path with the real renardo_lib, without sound.

Run with Renardo's own Python (no SuperCollider needed):

    ~/.local/share/pipx/venvs/renardo/bin/python scripts/live_play_check.py

It captures the OSC that would go to scsynth and prints the node chain,
key values and how long Python needs per note.
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from renardo_lib.OSC3 import decodeOSC  # noqa: E402
from renardo_lib.runtime import Clock, Player, var  # noqa: E402

from jamcoder_agent.controllers.live_play import LivePlay  # noqa: E402

sent = []
server = Player("_check").metro.server
server.sendOSC = sent.append


def nodes(message):
    decoded = decodeOSC(message.getBinary())
    if decoded[0] != "#bundle":
        return decoded[0], decoded[2:]
    return decoded[1], [s[2] if s[0] == "/s_new" else s[0] for s in decoded[2:]]


def arg(message, synth, key):
    for sub in decodeOSC(message.getBinary())[2:]:
        if sub[0] == "/s_new" and sub[2] == synth:
            args = sub[6:]
            return dict(zip(args[::2], args[1::2], strict=False)).get(key)
    return None


kb = LivePlay("pluck", connect=False, amp=0.8, sus=1, lpf=var([500, 3000], 4), room=0.3)
kb.note(60, 127)
timetag, chain = nodes(sent[-1])
print("timetag", timetag, "(0 = now)")
print("chain  ", " > ".join(chain))
print("freq   ", round(arg(sent[-1], "pluck", "freq"), 2), "Hz for MIDI 60")
time.sleep(60 / Clock.bpm * 4 + 0.2)
kb.note(60)
print("lpf    ", arg(sent[-1], "lowPassFilter", "lpf"), "after 4 beats (var is live)")
for i in range(300):
    kb.note(48 + i % 24)
kb.stats()
print("in clock queue:", [p.id for p in Clock.playing] or "nothing (bypassed)")


class Capture:  # the release packet goes out on its own socket: keep it here
    def __init__(self):
        self.packets = []

    def sendto(self, data, address):
        self.packets.append((data, address))


kb._voice._sock = capture = Capture()
kb.note(62, 100)  # hold is on: the note lasts until its key is let go
print("sus    ", arg(sent[-1], "pluck", "sus"), "s while held (pluck dies away: its own length)")
kb.note_off(62)
packet, address = capture.packets[-1]
start = packet[packet.index(b"/s_new") :]
print("release", decodeOSC(start)[2:6], "to", address, f"({len(packet)} bytes)")

kb.synth("pads", sus=2)
kb._voice.gates.add("pads")  # as if the server had answered
kb.note(64, 100)
held = decodeOSC(capture.packets[-1][0])
print("gate   ", " > ".join(s[2] if s[0] == "/s_new" else s[0] for s in held[2:]))
kb.note_off(64)
print("let go ", decodeOSC(capture.packets[-1][0]))
