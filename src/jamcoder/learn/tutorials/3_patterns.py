# 3 · Patterns
#
# Lists are patterns. Renardo repeats them, each keyword on its own.
# Alt+I on a pattern shows its first values.

# Three notes against two durations: the combination shifts.
p1 >> pluck([0, 2, 4], dur=[1/2, 1/4])

# A list inside a list alternates; a tuple is a chord.
p1 >> pluck([0, [2, 3], (4, 6)], dur=1/2)

# P[...] is a pattern you can calculate with.
p1 >> pluck(P[0, 2, 4] + [0, 1], dur=1/2)

# Ready-made patterns: PDur spreads 3 hits over 8 steps.
b1 >> bass([0, 3, 4], dur=PDur(3, 8))

# PRand picks at random, PRange counts.
p1 >> pluck(PRand([0, 2, 4, 7]), dur=1/4, amp=0.6)

# every(n, method) changes the pattern every n beats.
p1 >> pluck([0, 1, 2, 3], dur=1/2).every(4, "reverse")

Clock.clear()
