# 6 · Visuals: see what plays
#
# A comment in brackets places a small picture of a player in the code:
# a punchcard or a keyboard with its notes, the spectrum, level or wave of its sound.
# Run the cards one by one (Ctrl+Enter).

# The notes, high ones at the top; the green line is now. The dice of PRand
# show too: the card is drawn from the notes really sent.
# [punchcard p1]
p1 >> pluck(PRand(8), dur=1/4, amp=0.6)

# Drums get a row per character. Without a name the comment means the
# player of its line.
d1 >> play("x-o[--]", amp=0.8)  # [punchcard]

# The word "names" writes the notes' names on the card. On the small
# keyboard, the keys that sound have the player's colour.
# [punchcard names keyboard c1]
c1 >> pluck([(0, 2, 4), (3, 5, 7), (4, 6, 8)], dur=2, sus=2, amp=0.6)

# A number is the length in beats, 1 to 64. Here 16: the variation that
# comes every 8 beats shows twice.
# [punchcard b1 16]
b1 >> bass([0, 0, 3, 4], dur=1/2, amp=0.2).every(8, "reverse")

# The same player in two blocks still has one strip. It shows whichever
# block plays: run this one, then the one above.
b1 >> bass([0, 7], dur=1, amp=0.2)

# The spectrum shows how loud each range is, from 40 Hz at the bottom to
# 16 kHz at the top. Both pictures at once, also for several players:
# [spectrum punchcard k1]
k1 >> pads([(0, 2, 4), (3, 5, 7)], dur=4, oct=4, amp=0.6)

# Bright at the same height: two players in each other's way. Compare
# these two, then take the lows out of the pads.
# [spectrum b1 k1]
k1.hpf = 800

# How loud it is, and its wave: two periods of the sound now. Run the bass,
# then the second line: the drive bends the wave and lifts the level.
# [scope level b1]
b1 >> bass([0, 3], dur=2, amp=0.2)

b1.drive = 0.3

# Type "# [" and the completion writes the word, then the players and
# lengths. Ctrl+K has them as snippets.

# Ctrl+Alt+U switches all pictures off and on. View > Visuals show has the
# fixed line (the notes run up to it from the right), and pictures at every
# player, without a comment. The projection (F5) shows them as well. When
# the computer is at its limit they pause: the sound comes first.

Clock.clear()
