# Demo set
#
# A small set to try JamCoder with: drums, bass, chords and a lead.
# F6 shows the mixer, a strip per player; F7 the player, a knob per
# parameter of the player at the cursor: turning one writes the number into
# the line. A controller (a fader box, say, a "device" with the modes
# mixer and player ticked in Tools > Settings, page Devices) moves the same
# faders and knobs.

from renardo_lib.runtime import SynthDefs

# ---- settings ---------------------------------------------------------------
Clock.bpm = 122
Scale.default = Scale.minor

# ---- material ---------------------------------------------------------------
melodies = [
    P[0, 2, 4, 7, 4, 2],
    P[0, 3, 4, 6, 4, 3, 0, -1],
    P[7, 6, 4, 2, 4, 0],
]

chords = [
    P[(0, 2, 4), (3, 5, 7), (4, 6, 8), (0, 2, 4)],
    P[(0, 2, 4, 6), (-2, 0, 2, 4), (3, 5, 7, 9), (4, 6, 8, 10)],
]

melody_index = 0


def next_melody(step: int = 1):
    """Switch the lead to the next melody of `melodies`."""
    global melody_index
    melody_index = (melody_index + step) % len(melodies)
    l1.degree = melodies[melody_index]
    print(f"melody {melody_index + 1}")


# ---- drums: strips 1 to 3 ---------------------------------------------------
d1 >> play("x ", room=0.25)

d2 >> play("  o ", room=0.25, sample=2)

d3 >> play("--[--]-", room=0.25, phaser=0)

# ---- bass, chords and lead: strips 4 to 6 -----------------------------------
b1 >> bass(P[0, 0, 3, 4], dur=1/2, oct=5, amp=0.2, lpf=900)

p1 >> pads(chords[0], dur=4, sus=4, room=0.25)


def play_lead(name="pluck"):
    """The lead with another synth: play_lead("saw"), "bell", "sine" …"""
    synth = SynthDefs[name]
    l1 >> synth(melodies[melody_index], dur=1/4, lpf=3500, lpr=1, echo=0, room=0.25)


play_lead()

# The mixer's strips in this order, whatever the text does later.
jcmix.strips(d1, d2, d3, b1, p1, l1)

# ---- lines to run one at a time ---------------------------------------------
# next_melody()
# play_lead("saw")
# p1.degree = chords[1]
# b1.lpf = linvar([400, 3000], 16)
# d1.stop()
# Clock.clear()                           # stop everything
