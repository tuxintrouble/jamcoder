# bassline: bass following a chord pattern
chords = var(${1:[0, 3, 4, 5]}, ${2:4})
b1 >> bass(chords, dur=${3:PDur(3, 8)}, oct=${4:3}, amp=${5:0.8})$0
