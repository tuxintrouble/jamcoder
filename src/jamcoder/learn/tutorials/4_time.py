# 4 · Values that change in time
#
# var() steps through values, linvar() glides between them.

# A chord progression: the root changes every 4 beats.
chords = var([0, 3, 4, 2], 4)

# Several players can follow the same var.
b1 >> bass(chords, dur=PDur(3, 8), amp=0.2)
p1 >> pluck(chords + [0, 2, 4], dur=1/2, amp=0.6)

# A filter that opens and closes over 16 beats.
p1 >> pluck(chords + [0, 2, 4], dur=1/4, amp=0.6, lpf=linvar([400, 4000], 16))

# The scale and the root note for all players.
Scale.default = Scale.minor
Root.default = 2

# Back to the defaults.
Scale.default = Scale.major
Root.default = 0
Clock.clear()
