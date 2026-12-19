# 1 · First sound
#
# Every run of lines between two blank lines is a card.
# Put the cursor into a card and press Ctrl+Enter to play it.
# Ctrl+. stops everything.

# The tempo in beats per minute.
Clock.bpm = 110

# A player is  name >> synth(notes).  0 is the first note of the scale.
p1 >> pluck([0, 2, 4, 7])

# Change a number and press Ctrl+Enter again: the player keeps running
# and takes the new notes. Try Alt+Up / Alt+Down on a number.
p1 >> pluck([0, 2, 4, 7], dur=1/2)

# dur is the length of a step in beats, oct the octave, amp the volume.
p1 >> pluck([0, 2, 4, 7], dur=1/2, oct=4, amp=0.8)

# The gutter at the left shows every player: S stops or starts it, B does
# so at the next bar, M mutes it.

# Stop one player ...
p1.stop()

# ... or all of them (the same as Ctrl+.).
Clock.clear()

# Typing helps: after  p2 >>  the list of synths opens, Tab after the
# synth's name writes a whole player to fill in. Ctrl+K lists snippets,
# ready-made blocks; Ctrl+P every command, with its key.
