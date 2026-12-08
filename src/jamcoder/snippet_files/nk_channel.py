# nk channel: player on a MIDI controller channel (volume, pan, S M R)
${2:p1} >> ${3:pluck}(${4:[0, 2, 4]}, amp=nk[${1:1}].amp, pan=nk[${1:1}].pan)
nk[${1:1}].bind(${2:p1})$0
