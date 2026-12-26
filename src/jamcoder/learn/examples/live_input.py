# Live input
#
# audioin plays an input of your audio interface, a microphone, a guitar or a
# synth, as a player: louder, softer, effects, a mute, all as for any synth.
# Use headphones with a microphone, or it hears the speakers and rings.
# channel counts from 1: the first input of the interface.

Clock.bpm = 110

d1 >> play("x-o-", amp=0.8)

# Each note is one stretch of the input; they crossfade, so it sounds through.
a1 >> audioin(dur=4, channel=1, amp=0.8)

# Effects as on any player; a change comes in with the next note.
a1.room = 0.6
a1.mix = 0.3

a1.lpf = 1200

a1.lpf = 0

# Patterns work too: an echo on every other bar.
a1.echo = [0, 0.75]

a1.echo = 0

# Stereo: two inputs, one to each side.
a1 >> audioin(dur=4, channel=(1, 2), pan=(-1, 1), amp=0.8)

# Stutter: short notes cut the input into pieces.
a1 >> audioin(dur=[1/2, 1/4, 1/4, 1], amp=0.8)

a1.stop()

# An external synth: notes out over MIDI, its sound back in as a player.
# Linux: connect the synth's outputs to SuperCollider's inputs once (qpwgraph,
# or pw-link "Helm:out_1" "SuperCollider:in_1"); elsewhere a loopback device
# (BlackHole, VB-Cable) is the audio input. midi_out() says where notes go.
midi_out(helm=0)
m1 >> MidiOut([0, 2, 4], dur=1/2, channel=0)
a1 >> audioin(dur=4, channel=1, amp=0.8, room=0.3)

m1.stop()
a1.stop()
