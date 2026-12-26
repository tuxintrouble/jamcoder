# 14 · Jamming together
#
# Several people write in one text and hear one sound: it comes from the
# host's computer. The guests need JamCoder, but no SuperCollider.
#
# Host: Session > Host session. The status line and the console show one
# line with address, port and token. Pass it on.
# Guest: Session > Join session…, enter that line; the host lets you in.
# All computers are in the same network, the same Wi-Fi for example.

# Everyone sees the others' cursors, and everyone can run every block. The
# set's frame stands at the top; change it only by agreement.
Clock.bpm = 120
Scale.default = Scale.minor
chords = var([0, 5, 2, 6], 4)

# Share out the names: two people who change the same player overwrite each
# other. One has the drums ...
d1 >> play("x-o-")

# ... one the bass; it follows the chords, so it fits whatever they are ...
b1 >> bass(chords, dur=PDur(3, 8), amp=0.2)

# ... one the room behind ...
p1 >> pads(chords + (0, 2, 4), dur=4, amp=0.4)

# ... and one the front.
l1 >> pluck(chords + [0, 2, 4, 7], dur=1/2, amp=0.5)

# Now one line changes the harmony for everyone.
chords = var([0, 3, 4, 4], 4)

# Run a card at the next bar (Ctrl+Alt+Enter): nobody is surprised between
# the beats. Talk in comments, everyone reads them at once:
# drop in 8 bars? I take the kick out

# A game to start with: in turns, everyone changes or adds one line.

# The mixer (F6) is the host's, a fader moved by anyone moves for all. A
# guest's keyboard, looper and samples stay at home: the host's play.

# A guest runs code on the host's computer: play only with people you
# trust. Session > Leave session ends it.

Scale.default = Scale.major
Clock.clear()
