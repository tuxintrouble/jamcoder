# 10 · Playing MIDI instruments
#
# Renardo can play a hardware synth, a drum machine or a DAW instead of its
# own synths: a player with MidiOut sends MIDI notes. The notes go through
# SuperCollider, which sends them on time.
#
# Once, outside JamCoder: connect SuperCollider's MIDI output to the device.
# Renardo opens SuperCollider's first MIDI output when it boots. On Linux:
#   aconnect -o                       lists the outputs (find "SuperCollider")
#   aconnect SuperCollider:0 "MySynth"     or with numbers, e.g. 130:0 24:0
# The log (F4) says "Sending Renardo MIDI messages to …" at the start.

# A melody on MIDI channel 1 (Renardo counts channels from 0).
m1 >> MidiOut([0, 2, 4, 7], dur=1/2, channel=0)

# Everything you know from players works: scale, octave, chords, patterns.
m1 >> MidiOut([0, 2, 4, (0, 4)], dur=[1/2, 1/4], oct=4, channel=0)

# amp is the velocity (1 = 127), sus how long a note is held.
m1 >> MidiOut([0, 4, 7], dur=1, sus=0.25, amp=[1, 0.6, 0.8], channel=0)

# A drum machine on channel 10 wants note numbers (General MIDI: 36 kick,
# 38 snare, 42 closed hat). Renardo makes the note from the degree:
# 12 * oct + root + the step of the scale. With the chromatic scale from
# octave 3 the degree is the number above 36: 0 kick, 2 snare, 6 hat.
m2 >> MidiOut([0, 6, 2, 6], dur=1/2, scale=Scale.chromatic, oct=3, root=0, channel=9)

# Your own synths and the MIDI device together, on the same clock.
d1 >> play("x-o-")

# Too early or too late against the sound of Renardo? Move all MIDI notes
# in time, in seconds (the device's latency).
Clock.midi_nudge = 0.02

# MIDI players stop like any other.
m1.stop()

Clock.clear()
