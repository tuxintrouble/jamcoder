# Player groups
#
# Group(...) puts players together: one line changes, mutes or stops them all.

Clock.bpm = 118
Scale.default = Scale.minor
Root.default = 0

d1 >> play("x-x-", amp=0.9)

d2 >> play("  o ", amp=0.7)

d3 >> play("[--]", amp=0.4)

b1 >> bass([0, 0, 3, 5], dur=1, amp=0.7)

p1 >> pluck([0, 2, 4, 7], dur=1/2, amp=0.5)

drums = Group(d1, d2, d3)
tones = Group(b1, p1)

# One value for all of them.
drums.amp = 0.5

tones.lpf = 900

tones.lpf = 0

# The drums take a break and come back: amplify mutes without stopping.
drums.amplify = 0

drums.amplify = 1

# Only the group: everything else stops.
drums.only()

# Back in, then listen to the tones alone; solo(0) ends it.
b1 >> bass([0, 0, 3, 5], dur=1, amp=0.7)

p1 >> pluck([0, 2, 4, 7], dur=1/2, amp=0.5)

tones.solo()

tones.solo(0)

# Take turns: each drum plays alone for a beat, round and round.
drums.iterate(3)

drums.iterate(0)

# Methods work on the group too: stop all the drums.
drums.stop()

Clock.clear()
