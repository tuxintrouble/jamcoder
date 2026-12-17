# 2 · Drums
#
# play() takes a string. Every character is a sample: x kick, o snare,
# - hi-hat, * clap. A space is a rest. F2, tab samples, lists them all.

d1 >> play("x-o-")

# Square brackets fit several hits into one step.
d1 >> play("x-o[--]")

# Round brackets alternate: first time the first, next time the second.
d1 >> play("x-o(-[--])")

# Curly brackets pick one at random, each time round.
d1 >> play("x-o{-*[--]}")

# Angle brackets lay strings over each other, each with its own rhythm.
d1 >> play("<x-o-><  * >")

# sample picks another file from the same folder ...
d1 >> play("x-o-", sample=2)

# ... or, between bars, for one character: |o2| is the snare's file 2.
d1 >> play("x-|o2|-")

# Two drum players next to each other.
d1 >> play("x x x x ")
d2 >> play("  o   o ", amp=0.8)

# Ctrl+Alt+D on a play("…") line opens the beat editor: a grid of steps,
# one row per sample. Click steps, ▶ plays it, "apply" writes the line.
#     d1 >> play:house   and Tab writes a whole pattern (lesson 14).

# Ctrl+M mutes the player of the cursor line, Ctrl+/ comments it out
# and stops it.
Clock.clear()
