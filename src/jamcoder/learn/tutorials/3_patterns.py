# 3 · Patterns
#
# Lists are patterns. Renardo repeats them, each keyword on its own.
# Alt+I on a pattern shows its first values.

# While you type a note list a small stroke at each number shows how
# high the note sounds; the notes of a chord stand over each other.
# Ctrl+Alt+I on a line opens the piano roll: notes on a grid, drag and
# click, "apply" writes them back.

# Three notes against two durations: the combination shifts.
p1 >> pluck([0, 2, 4], dur=[1/2, 1/4])

# A list inside a list alternates; a tuple is a chord.
p1 >> pluck([0, [2, 3], (4, 6)], dur=1/2)

# P[...] is a pattern you can calculate with. With the cursor in it the
# notes you typed are pale, what it plays lies over them: 0 3 4 1 2 5.
p1 >> pluck(P[0, 2, 4] + [0, 1], dur=1/2)

# Ready-made patterns: PDur spreads 3 hits over 8 steps.
b1 >> bass([0, 3, 4], dur=PDur(3, 8), amp=0.2)

# PRand picks at random, PRange counts: 0, 1, 2 … 7.
p1 >> pluck(PRand([0, 2, 4, 7]), dur=1/4, amp=0.6)

p1 >> pluck(PRange(8), dur=1/4, amp=0.6)

# every(n, method) changes the player every n beats: reverse its notes,
# play a note several times (stutter), shuffle them.
p1 >> pluck([0, 1, 2, 3], dur=1/2).every(4, "reverse")

p1 >> pluck([0, 1, 2, 3], dur=1/2).every(3, "stutter", 4, oct=6)

# sometimes(): now and then, every 4 to 16 beats.
p1 >> pluck([0, 1, 2, 3], dur=1/2).sometimes("shuffle")

# A second player plays the notes of the first: follow.
p2 >> pads(dur=4, amp=0.4).follow(p1)

# offbeat: between the beats, as an off-beat hi-hat would.
p2 >> pads([0, 2], amp=0.4).offbeat()

Clock.clear()
