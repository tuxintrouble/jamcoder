# midi out: a hardware or software synth plays on Renardo's clock
midi_out(${1:helm}=0)
${2:m1} >> MidiOut(${3:[0, 2, 4]}, dur=${4:1/2}, channel=0)$0
