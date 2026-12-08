# Minimal techno
#
# Start the cards one by one, change numbers while it runs.

Clock.bpm = 126
Scale.default = Scale.minor
Root.default = 0

d1 >> play("x-x-x-x-", amp=1)

d2 >> play("  o   o ", amp=0.7)

d3 >> play("[--]-", amp=0.4, pan=[-0.5, 0.5])

b1 >> bass([0, 0, 0, 3], dur=PDur(5, 8), amp=0.8)

p1 >> pluck([0, 2, 4, 7, 4, 2], dur=1/4, amp=0.4, lpf=linvar([600, 3000], 16))

# Break: only bass and lead.
d1.stop()
d2.stop()

# Everything off.
Clock.clear()
