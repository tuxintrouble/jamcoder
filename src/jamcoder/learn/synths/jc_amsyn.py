# jc_amsyn · Analogue synth: basses, leads, pads
#
# What it is: a classic synth, built as amsynth is:
#
#   two oscillators > filter > volume > distortion (crunch)
#                       |        |
#                 envelope    envelope        one LFO moves pitch,
#                 (fatk ...)  (aatk ...)      filter or volume
#
# Run the cards one by one (Ctrl+Enter). F1 on a parameter explains it,
# with its range.

# The presets: amsynth's own sounds, some 2,700. Type  p1 >> jc_amsyn:  and
# a letter or two, or look through them in the browser (F2, tab Synths).
# One chosen is written out as parameters. With none it is a plain saw:
p1 >> jc_amsyn([0, 2, 4, 7], dur=1/2)

# Oscillators: o1wave and o2wave are 0 sine, 1 pulse, 2 saw, 3 noise,
# 4 random. o1pw and o2pw shape the wave: here from square to thin pulse.
p1 >> jc_amsyn([0, 2, 4, 7], dur=1/2, o1wave=1, omix=-1, o1pw=linvar([0, 0.9], 8))

# The second one sits elsewhere: o2oct octaves, o2semi semitones, o2det
# cents. A few cents make the sound wide. omix blends the two.
p1 >> jc_amsyn([0, 2, 4, 7], dur=1/2, o2oct=-1, o2det=8, omix=0)

# osync=1 ties oscillator 2 to the first: move its pitch and it screams.
p1 >> jc_amsyn([0, 2, 4, 7], dur=1/2, osync=1, omix=1, o2semi=linvar([0, 12], 8))

# oring multiplies them instead: bells and metal.
p1 >> jc_amsyn([0, 2, 4, 7], dur=1/2, o1wave=0, o2wave=0, o2semi=7, oring=1)

# Filter: fcut counts in multiples of the note, so every note sounds alike
# (fkey=0: one cutoff for all). fres is the resonance.
p1 >> jc_amsyn([0, 2, 4, 7], dur=1/2, fcut=linvar([1, 16], 8), fres=0.7)

# fenv lets the envelope open it on each note: here quickly up and down
# in fdec, the bass everyone knows. fslope=0 is softer, ftype another kind.
p1 >> jc_amsyn([0, 0, 7, 3], dur=1/4, oct=3, fcut=1, fres=0.7, fenv=8, fdec=0.2, fsus=0)

# Volume: aatk, adec, asus, arel. A slow attack and a long release are a
# pad. The release comes after sus.
p1 >> jc_amsyn([(0, 2, 4), (3, 5, 7)], dur=4, aatk=1, arel=2, o2det=10, fcut=4,
               fatk=2, frel=2, fenv=3)

# LFO: lfohz is its speed, lfowave its shape. lfopitch is vibrato (a
# little!), for one oscillator with lfoosc; lfofilt a wobble, lfoamp a tremolo.
p1 >> jc_amsyn([0, 2, 4, 7], dur=1, lfohz=5.5, lfopitch=0.01)

p1 >> jc_amsyn([0, 0, 3], dur=1, oct=3, fcut=8, fres=0.5, lfohz=[2, 4, 8], lfofilt=0.9)

# crunch distorts. mvol is the preset's own volume, amp stays the line's.
p1 >> jc_amsyn([0, 0, 7, 3], dur=1/4, oct=3, fcut=6, crunch=0.5, mvol=0.3)

# Renardo's effects come after it, as with every synth.
p1 >> jc_amsyn([0, 2, 4, 7], dur=1/2, fcut=3, o2det=8, echo=0.5, room=0.6, mix=0.3)

# Where to go on: put a preset into a line, open the Player view
# (Ctrl+Alt+P) and turn its knobs. Keep what you like: right click on the
# line, Save preset...
p1.stop()
