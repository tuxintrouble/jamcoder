# 5 · Sound and effects
#
# The synth sets the sound, keywords shape it. F2 opens the browser: its
# tab Synths plays each synth for you, Effects lists what you can add.
# Run the cards one by one (Ctrl+Enter).

# The same notes on three synths. After  >>  the completion lists them all.
p1 >> pluck([0, 2, 4, 7], dur=1/2)

p1 >> keys([0, 2, 4, 7], dur=1/2)

p1 >> pads([0, 2, 4, 7], dur=1/2)

# sus is how long a note sounds, dur how long until the next one.
p1 >> pads([0, 2, 4, 7], dur=1/2, sus=2)

# pan places it between the speakers, -1 left to 1 right; a list moves it.
p1 >> pluck([0, 2, 4, 7], dur=1/2, pan=[-1, 1])

# Filters: lpf lets the low frequencies through, hpf the high ones (Hz).
p1 >> pluck([0, 2, 4, 7], dur=1/2, lpf=800)

p1 >> pluck([0, 2, 4, 7], dur=1/2, hpf=2000)

# Room: room is its size, mix how much of it you hear.
p1 >> pluck([0, 2, 4, 7], dur=1/2, room=0.8, mix=0.5)

# echo repeats each note after so many beats.
p1 >> pluck([0, 2, 4, 7], dur=1, echo=0.25)

# chop cuts a note into pieces, shape drives it into distortion.
p1 >> pads([0, 4], dur=2, chop=4)

p1 >> bass([0, 0, 3, 4], dur=1/2, amp=0.2, shape=0.5)

# Every keyword takes a pattern or a var, as the notes do.
p1 >> pluck([0, 2, 4, 7], dur=1/4, lpf=linvar([500, 5000], 8), room=[0, 0.6])

# jc_amsyn is an analogue synth with two oscillators, a filter, envelopes
# and an LFO. After  p1 >> jc_amsyn:  some 2,700 sounds open as a list.
# Here fcut and fres are the filter, fenv opens it at each note for fdec.
p1 >> jc_amsyn([0, 0, 7, 3], dur=1/4, oct=3, fcut=1, fres=0.7, fenv=8, fdec=0.2, fsus=0)

# A whole sound by name: p1 >> pluck:soft and Tab (presets,
# lesson "Writing fast").

# F7 shows a knob for each keyword of the player at the cursor
# (lesson "Mixer, Player and Controls").
Clock.clear()
