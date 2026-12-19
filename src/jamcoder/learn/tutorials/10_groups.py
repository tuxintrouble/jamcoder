# 10 · Groups: several players as one
#
# The drums quieter, all the voices through one filter: a Group takes
# one line for several players.
# Run the cards one by one (Ctrl+Enter).

Clock.bpm = 120

# Four players ...
d1 >> play("x-o-")
d2 >> play("-", dur=1/4, amp=0.4)
b1 >> bass([0, 0, 3, 4], dur=1/2, amp=0.2)
p1 >> pluck([0, 2, 4, 7], dur=1/4, amp=0.5)

# ... and two groups. The name is yours.
drums = Group(d1, d2)
voices = Group(b1, p1)

# One effect, several players: the drums get thinner over eight
# beats, then from the start.
drums.hpf = linvar([0, 2000], [8, 0])

# 0 takes the filter off again.
drums.hpf = 0

voices.lpf = 600

voices.lpf = 0

# It stays when you run a player's line again, unless the line names that
# effect itself. After a stop it is gone: run the group's line once more.

# Quieter together: amplify multiplies each player's own amp, so the
# balance between them stays. (drums.amp = 0.5 would make both equally loud.)
drums.amplify = 0.5

# 0 is silence while they run on, 1 is as written.
drums.amplify = 0

drums.amplify = 1

# Methods work too: only the voices for a while, then everything again.
voices.solo()

voices.solo(0)

# only() keeps the group and stops everything else; iterate() lets its
# players take turns, a beat each.
drums.only()

drums.iterate(2)

drums.iterate(0)

# The voices again.
b1 >> bass([0, 0, 3, 4], dur=1/2, amp=0.2)
p1 >> pluck([0, 2, 4, 7], dur=1/4, amp=0.5)

# See the group: the drums' sound added up, as you hear it. The comment
# finds the line where the group is made (lesson "Visuals").
# [level spectrum drums]

# Marked # [strip], the group is one strip in the mixer (F6) and one column
# in the launcher (F8): one fader, one meter for the sum, and below each
# scene one pad that starts its players together. Leave the mark out and
# every player keeps its own.
drums = Group(d1, d2)  # [strip]

# All of them stop.
drums.stop()

Clock.clear()
