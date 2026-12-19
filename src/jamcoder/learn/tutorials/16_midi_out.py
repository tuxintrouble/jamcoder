# 16 · Playing MIDI instruments
#
# Renardo can play a hardware synth, a drum machine, a software synth
# (amsynth, Helm, Surge XT ...) or a DAW instead of its own synths: a player
# with MidiOut sends MIDI notes. SuperCollider sends them, on the same clock
# as Renardo's sounds, so everything stays in time.
#
# Two things decide where a note goes:
#
#   1. The channel. MIDI has 16 channels, like 16 lanes in one cable.
#      Renardo counts them from 0, so 0 to 15. Each MidiOut player sends on
#      one: channel=0, channel=1 ...
#
#   2. The input. Every instrument that takes MIDI has an input with a name:
#      a hardware synth on USB, a software synth once it runs. midi_out says
#      which channel goes to which input.

# --- 1 · Find the names -----------------------------------------------------
#
# Start your synth first. Then run midi_out with a name that is surely
# wrong: the log lists every MIDI input there is, e.g.
#   JamCoder MIDI out: no "xyz" in amsynth, Midi Through, Scarlett 2i4 USB
midi_out(xyz=0)

# --- 2 · One instrument -----------------------------------------------------
#
# amsynth=0: channel 0 goes to the input whose name holds "amsynth". Part of
# the name is enough; case, spaces and signs do not count ("scarlett2i4"
# finds "Scarlett 2i4 USB"). The log answers:
#   JamCoder MIDI out: amsynth is amsynth / MIDI IN
midi_out(amsynth=0)

# A melody on channel 0, so on amsynth.
m1 >> MidiOut([0, 2, 4, 7], dur=1/2, channel=0)

# --- 3 · Several instruments ------------------------------------------------
#
# Each gets its own channels: 0 to amsynth, 1 and 2 to Helm. Each synth
# hears only its own channels, so leave the synths themselves on all
# channels (omni, the default): nothing to set there.
midi_out(amsynth=0, helm=[1, 2])

m1 >> MidiOut([0, 2, 4, 7], dur=1/2, channel=0)   # amsynth
m2 >> MidiOut([(0, 2, 4)], dur=2, oct=4, channel=1)   # Helm

# One name without a channel takes every channel not named:
# here 0 goes to amsynth, all the others to the Scarlett's MIDI out.
midi_out("scarlett", amsynth=0)

# --- 4 · When a name is not found -------------------------------------------
#
# The log says so; the notes of its channels fall away rather than sound on
# the wrong instrument. Started the synth after midi_out? Run the line again.
#
# Some programs show no input of their own (Surge XT on its own, many
# DAWs); they choose in their settings what they listen to. Then take the
# cable that is always there: in the program, listen to "Midi Through"
# (Surge XT: Options > Audio/MIDI Settings > Active MIDI inputs), and here:
midi_out(amsynth=0, through=1)
# On macOS the IAC driver does the same, on Windows a program like loopMIDI.
#
# Without midi_out, notes go to SuperCollider's own output, as in Renardo:
# nothing hears it until you connect it by hand (aconnect, qpwgraph).

# --- 5 · Playing ------------------------------------------------------------

# Everything you know from players works: scale, octave, chords, patterns.
m1 >> MidiOut([0, 2, 4, (0, 4)], dur=[1/2, 1/4], oct=4, channel=0)

# amp is the velocity (1 = 127), sus how long a note is held.
m1 >> MidiOut([0, 4, 7], dur=1, sus=0.25, amp=[1, 0.6, 0.8], channel=0)

# A drum machine on channel 10 (9 here) wants note numbers (General MIDI:
# 36 kick, 38 snare, 42 closed hat). Renardo makes the note from the degree:
# 12 * oct + root + the step of the scale. With the chromatic scale from
# octave 3 the degree is the number above 36: 0 kick, 2 snare, 6 hat.
m3 >> MidiOut([0, 6, 2, 6], dur=1/2, scale=Scale.chromatic, oct=3, root=0, channel=9)

# Your own synths and the MIDI instruments together, on the same clock.
d1 >> play("x-o-")

# Too early or too late against Renardo's sound? Move all MIDI notes in
# time, in seconds (the instrument's latency).
Clock.midi_nudge = 0.02

# The synth's sound goes straight to your speakers, past Renardo. To give it
# effects, a mixer channel and the recording, bring it back as audio: on
# Linux connect the synth's outputs to SuperCollider's inputs (qpwgraph),
# then play the input as a player. The snippet "external synth" has it all.
# a1 >> audioin(dur=4, channel=1, room=0.3)

# MIDI players stop like any other.
m1.stop()

Clock.clear()
