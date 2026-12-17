# chords: a chord progression for pads, the bass on the roots
chords = var([${1:0, 3, 4, 3}], ${2:4})
${3:p1} >> ${4:pads}(chords + (0, 2, 4), dur=4, amp=0.5)
${5:b1} >> bass(chords, dur=1/2, oct=4)$0
