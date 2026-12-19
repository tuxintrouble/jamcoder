# Style: Techno
#
# Dark and hypnotic: one note, one rumble, one acid line, and a filter that
# takes its time. Little changes, so every change counts.
#
# Run the card below with Ctrl+Enter: tempo and key. F8 shows the
# launcher: start the scenes from the top with the ▶ at the right of a row.

Clock.bpm = 132
Scale.default = Scale.phrygian
Root.default = "F"


# [scene intro]
d1 >> play("V ", amp=0.5, sample=1)  # [kick]

d3 >> play("-", dur=1/4, amp=[0.5, 0.2, 0.4, 0.2], sample=2)  # [ticks]

b1 >> jbass([0], dur=1/4, sus=1/5, oct=4, amp=[0, 0.5, 0.6, 0.5], lpf=200)  # [rumble]


# [scene groove]
d1 >> play("V ", amp=0.5, sample=1)  # [kick]

d3 >> play(" =", amp=0.5, sample=1)  # [open hat]

d4 >> play("t", dur=PDur(5, 16), amp=1, sample=1, pan=[-0.5, 0.5], room=0.5, mix=0.3)  # [rim]

b1 >> jbass([0], dur=1/4, sus=1/5, oct=4, amp=[0, 0.5, 0.6, 0.5], lpf=200)  # [rumble]

p1 >> saw([(0, 2, 4)], dur=[3/4, 13/4], sus=1/4, amp=1.5, lpf=1200, echo=0.75, room=0.6,
          mix=0.4)  # [dub chord]


# [scene acid]
d1 >> play("V ", amp=0.5, sample=1)  # [kick]

d2 >> play("  * ", amp=0.8, room=0.4, mix=0.2)  # [clap]

d3 >> play(" =", amp=0.5, sample=1)  # [open hat]

d4 >> play("t", dur=PDur(5, 16), amp=1, sample=1, pan=[-0.5, 0.5], room=0.5, mix=0.3)  # [rim]

b1 >> jbass([0], dur=1/4, sus=1/5, oct=4, amp=[0, 0.5, 0.6, 0.5], lpf=200)  # [rumble]

l1 >> saw([0, 0, 7, 0, 1, 0, 0, 10, 0, 7, 3, 0, 0, 1, 0, 7], dur=1/4, sus=1/5, oct=4, amp=0.6,
          lpf=linvar([300, 4000], 32), lpr=0.2, drive=0.1, echo=0.5)  # [acid]


# [scene break keep l1]
d3 >> play("-", dur=1/4, amp=[0.5, 0.2, 0.4, 0.2], sample=2)  # [ticks]

p1 >> space([(0, 2, 4), (1, 3, 5)], pan=(-0.5, 0, 0.5), dur=16, oct=4, amp=0.5, lpf=1500, room=0.8,
            mix=0.5)  # [dark pad]


# A sound for a moment: its pad plays it once, at once.
fx >> play("#", amp=0.5, room=0.8, mix=0.3)  # [crash @6]
once(fx, now=True)

# Everything off.
Clock.clear()
