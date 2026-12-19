# 7 · Samples, loops and your own sounds
#
# play() plays characters, loop() whole files. F2 opens the browser: its
# tab Samples lists both, with your own sounds in the accent colour; Enter
# plays one, "insert" writes it into the code.
# Run the cards one by one (Ctrl+Enter).

Clock.bpm = 120

# A file as a loop: its name (folder/name), dur how many beats it lasts.
l1 >> loop("foxdot", dur=8, amp=0.6)

# The second argument is the beat it starts from; a list plays slices.
l1 >> loop("foxdot", P[0, 2, 4, 6], dur=2, sus=1, amp=0.6)

# Shift+F8 on a loop line (Tools > Sample editor) shows the file with its
# beats: drag the cut, slice it, and "apply" writes it into the line.

# Sample packs: Renardo's are pack 0, JamCoder's own pack 1. spack picks
# the pack, sample the file in it.
d1 >> play("x-o-", spack=1, sample=0)

d1 >> play("x-o-", spack=[0, 1])

# Your players as a sample: bounce records what they play, exactly dur
# beats from a bar on, inaudibly beside the music. path="x" puts the file
# into the JamCoder pack as character x; the console (F4) says when it is
# written.
b1 >> bass([0, 0, 3, 4], dur=1/2, amp=0.2)
p1 >> pluck([0, 2, 4, 7], dur=1/4, amp=0.6)

bounce(b1, p1, dur=4, filename="riff.wav", path="loops")

# Then it plays like any file (the name without .wav):
l2 >> loop("loops/riff", dur=4)

# Your own sound, live: Shift+F11 (Tools > Looper) records the audio input
# in step, from the next bar, and plays the take back as a loop.

# Done.
Clock.clear()
