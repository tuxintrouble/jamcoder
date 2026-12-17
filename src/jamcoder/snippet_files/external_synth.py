# external synth: notes out over MIDI, its sound back in as a player
# Linux: connect the synth's outputs to SuperCollider's inputs once (qpwgraph,
# or pw-link "Helm:out_1" "SuperCollider:in_1"); elsewhere a loopback device
# (BlackHole, VB-Cable) as the audio input. midi_out() says where notes go.
midi_out(${1:helm}=0)
${2:m1} >> MidiOut(${3:[0, 2, 4]}, dur=${4:1/2}, channel=0)
${5:a1} >> audioin(dur=4, channel=${6:1}, amp=0.8, room=${7:0.3})$0
