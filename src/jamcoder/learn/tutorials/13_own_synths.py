# 13 · Synths of your own
#
# Every synth you have played so far, pluck, saw, pads, is a small
# SuperCollider program, a SynthDef. You can write your own, in JamCoder,
# and play it like Renardo's: same notes, same effects, same clock.
#
# Make one: File > New synth…, call it  buzz , and a tab buzz.scd
# opens with a working synth in it. Press Ctrl+Enter there: it loads,
# the status line says "buzz: loaded". Then come back to this tab.
# (It loads by itself each time the engine starts.)

# Your synth plays notes like any other.
p1 >> buzz([0, 2, 4, 7], dur=1/2)

# Renardo's parameters work: octave, length, chords, patterns.
p1 >> buzz([0, 2, 4, (0, 4)], dur=[1/2, 1/4], oct=4, sus=2)

# And so do Renardo's effects: they come after your synth.
p1 >> buzz([0, 2, 4, 7], dur=1/2, room=0.6, mix=0.3, lpf=1500)

# Now change the sound while it plays. In buzz.scd, find the line
#     osc = Saw.ar(freq) + SinOsc.ar(freq / 2, mul: 0.5);
# and make it a square wave:
#     osc = Pulse.ar(freq, 0.5) + SinOsc.ar(freq / 2, mul: 0.5);
# Ctrl+Enter there: the next notes have the new sound.
# Type  Pul  and completion offers Pulse; inside its brackets the status
# line shows what it takes (freq, width, mul, add) and F1 tells more.

# A parameter of your own. In buzz.scd, add  cutoff=4  to the list
# between the | |, then use it in the filter line:
#     osc = RLPF.ar(osc, freq * cutoff, 0.3);
# Ctrl+Enter, and every player can set it, also as a pattern or a var.
p1 >> buzz([0, 2, 4, 7], dur=1/4, cutoff=[2, 4, 8, 16])

p1 >> buzz([0, 2, 4, 7], dur=1/4, cutoff=linvar([1, 12], 8))

# A mistake shows where it is: delete a ")" in buzz.scd and press
# Ctrl+Enter. The line is marked before anything is sent; an error that
# only SuperCollider sees comes back with its line too.

# The Player view (Ctrl+Alt+P) gives your synth's parameters controls,
# cutoff among them, as it does for Renardo's.
p1 >> buzz([0, 3, 7], dur=1/2, cutoff=6)

# Ideas: Renardo's own synths are .scd files too. In the browser (F2),
# right click a synth > open file shows how it is built; Tools > Settings,
# page Engine, synths to read opens the folders: Renardo's synths, its effects, yours.
p1.stop()
