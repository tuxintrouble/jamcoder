# jc_drum · Drums: kicks, snares, hi-hats, cymbals
#
# What it is: a drum synth with four parts, mixed and then distorted:
#
#   body    a sine that falls to its pitch     kicks, toms
#   metal   six square waves                   hi-hats, cymbals, cowbell
#   hiss    noise                              snares, claps, hats
#   click   a tick at the start
#
# Each part dies away by itself: sus does nothing here. Run the cards one
# by one (Ctrl+Enter). F1 on a parameter explains it, with its range.

# The presets. Type  d1 >> jc_drum:  and the list opens: kick, kick_techno,
# snare, clap, hat, hat_open, crash, tom_low, cowbell ... One chosen is
# written out as parameters, like this one, kick_house:
d1 >> jc_drum([0], dur=1, tone=54, punch=3.2, pdec=0.07, hold=0.06, bdec=0.45,
              click=0.35, hard=0.3)

# Body: punch is how many octaves above its pitch it starts, pdec how long
# the fall takes. Much and slow is a laser, little and fast a thud.
d1 >> jc_drum([0], dur=1, tone=50, punch=[1, 3, 5], pdec=[0.03, 0.06, 0.15])

# hold keeps it at full level, then it dies away in bdec: a long, deep kick.
d1 >> jc_drum([0], dur=2, tone=46, punch=2.8, hold=0.25, bdec=1.8, hard=0.3)

# hard goes from clean to hardstyle.
d1 >> jc_drum([0], dur=1, tone=52, hold=0.1, bdec=0.5, hard=linvar([0, 1], 16))

# Metal and hiss share one decay (hdec) and one filter (hcut). A hi-hat has
# no body; hdec makes it closed or open.
d2 >> jc_drum([0], dur=1/2, body=0, metal=0.5, hiss=0.6, tone=205, hcut=6000,
              hdec=[0.1, 0.8], click=0.05)

# A snare is a short body with hiss. hband=1 takes a band around hcut
# instead of everything above it: rounder.
d3 >> jc_drum([0], dur=2, delay=1, tone=190, punch=1.5, pdec=0.03, body=0.6,
              bdec=0.16, hiss=0.9, hdec=0.25, hcut=1800)

# claps puts short strokes before the sound.
d3 >> jc_drum([0], dur=2, delay=1, body=0, hiss=0.7, hcut=1300, hband=1, hdec=0.25,
              claps=3, click=0)

# fm bends the body with a second sine, fmr times as high: wood, then metal.
d4 >> jc_drum([0], dur=PDur(5, 8), tone=230, punch=0.5, pdec=0.02, bdec=0.25,
              fm=[0.4, 2, 4], fmr=2.41)

d4.stop()

# Pitch. tone is in Hertz and the same for every note. tune moves it by
# semitones: a fill on one tom.
d4 >> jc_drum([0], dur=1/2, tone=120, punch=0.8, pdec=0.1, bdec=0.5, tune=[7, 5, 0, -5])

# key=1: now the notes play it, in your scale, around tone. The kick is the bass.
d4.stop()
d1 >> jc_drum([0, 0, 3, -2], dur=1/2, key=1, tone=65, punch=2, pdec=0.04, hold=0.2,
              bdec=0.8, hard=0.35)

# tail makes the whole sound longer or shorter: good on a knob.
d1 >> jc_drum([0, 0, 3, -2], dur=1/2, key=1, tone=65, hold=0.2, bdec=0.8, hard=0.35,
              tail=linvar([0.2, 1.5], 16))

# Your own samples. bounce records one stroke into a file: give the line and
# bounce the same dur, long enough for the sound to die away. path="x" makes
# it an x of your own; the console (F4) says when it is written.
d1 >> jc_drum([0], dur=2, tone=54, punch=3.2, hold=0.06, bdec=0.45, hard=0.3)

bounce(d1, dur=2, filename="my_kick.wav", path="x")

# Then play has it, in sample pack 1 (sample=1, 2 ... if you have more). A
# sample costs the processor far less than the synth, and it goes into
# patterns with other characters.
d1 >> play("x  x  x ", dur=1/2, spack=1, sample=0)

# Where to go on: put a preset into a line, open the Player view
# (Ctrl+Alt+P) and turn its knobs. Keep what you like: right click on the
# line, Save preset...
Clock.clear()
