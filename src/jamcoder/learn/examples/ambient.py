# Ambient
#
# Slow chords, long notes, a lot of room.

Clock.bpm = 70
Scale.default = Scale.major
Root.default = 0

chords = var([0, 3, 5, 4], 8)

a1 >> pads(chords + (0, 2, 4), dur=8, amp=0.5, room=0.8, mix=0.5)

p1 >> pluck(chords + PRand([0, 2, 4, 7]), dur=[1, 1/2, 3/2], amp=0.4, oct=6, room=0.8, mix=0.5)

b1 >> bass(chords, dur=4, amp=0.6)

Clock.clear()
