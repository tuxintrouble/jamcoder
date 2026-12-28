# 12 · Arranging with after
#
# A set that goes on by itself: after() in a block says how often the block
# plays and what comes then. The block's longest player counts: when its
# pattern has come round `times` times, the next scene starts on the bar, as
# if you pressed its ▶. Run the card below once (Ctrl+Enter), show the
# sequence (Ctrl+F8): the plan of the whole set. Press "▶ play" there (or
# Ctrl+Shift+F8): the intro starts on the bar. Then just listen.
#
# "‖ pause" stops everything; "▶ play" then goes on from that bar, with all
# its clips. Only while the arrangement plays does after() hand over. At its
# end (a last step without after, or the stop in "end") and with stop all it
# goes back to playing by hand: Ctrl+Enter and the launcher then start
# blocks without their after. A click on the bar numbers above the sequence
# plays on from that bar.
#
# While a block counts, its pads say so ("2/4 → verse"), and so does the
# status line at the bottom, beside the clock. In the last run the pads of
# what comes next blink.
#
# The forms:
#   after(times=4, scene="verse")            4 runs, then the scene "verse"
#   after(times=2, player=d1)                then d1's first block in the text
#   after(times=2, scene="drop", player=b1)  then b1's block in "drop"
#   after(times=4)                           then the block's players stop
#   after(bars=8, scene="drop")              after 8 bars, whatever plays
#
# An after in a block of its own (an empty line before it) under a scene
# heading belongs to the whole scene: it runs with the scene, gets no pad,
# and counts (or stops) all the scene's players.
#
# You can always step in: running the block again counts anew; another
# block for one of its players (a pad, Ctrl+Enter) ends the count, and so
# does stop all. A pattern that never comes round the same way (PRand, a
# var) counts in bars.

Clock.bpm = 124
Scale.default = Scale.minor


# [scene intro]
# Four steps of 1/2: a run is 2 beats, four runs are 2 bars.
d1 >> play("x   ", dur=1/2, sample=1)
after(times=4, scene="verse")

p1 >> pads([(0, 2, 4)], dur=8, amp=0.3)


# [scene verse]
# Three players, one block: b1 is the longest (8 × 1/2 = 4 beats), so it
# counts. 4 runs of it are 4 bars. p1 has no block here: it stops.
d1 >> play("x-o-", dur=1/2, sample=1)
h1 >> play("-[--]", dur=1/2, amp=0.4)
b1 >> bass([0, 0, 3, 4, 0, 0, 5, 4], dur=1/2, amp=0.2)
after(times=4, scene="drop")


# [scene drop]
# d1 is the longest here: 8 steps of 1/2 are 4 beats, 8 runs are 8 bars.
d1 >> play("x-o-[xx]-o-", dur=1/2, sample=1)
b1 >> bass([0, 2, 3, 5, 7, 5, 3, 2], dur=1/4, amp=0.25)
after(times=8, scene="break")

h1 >> play("[--]", dur=1/2, amp=0.5, pan=[-0.4, 0.4])


# [scene break]
# Two chords of 4 beats: a run is 2 bars. Then the end. (scene="intro"
# instead would start the set over: a loop.)
p1 >> pads([(0, 2, 4), (3, 5, 7)], dur=4, amp=0.3)
after(times=2, scene="end")


# [scene end]
# No target: after one run p1 stops, and the set is over.
p1 >> pads([(0, 2, 4)], dur=8, amp=0.3)
after(times=1)
