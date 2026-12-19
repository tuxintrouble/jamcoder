# Style: Lo-fi hip hop
#
# Slow, dusty, a little late: drums that lean back, jazz chords on an
# electric piano, a round bass, and the hiss of an old tape.
#
# Run the card below with Ctrl+Enter: tempo, key, chords, swing. F8 shows the
# launcher: start the scenes from the top with the ▶ at the right of a row.

Clock.bpm = 80
Scale.default = Scale.dorian
Root.default = "D"
chords = var([0, 3, -1, 2], 4)
late = [0, 0.07]  # every second note comes a little late: the swing


# [scene intro]
n1 >> pink([0], dur=4, amp=0.2, hpf=2000)  # [tape hiss]

p1 >> rhpiano(chords + (0, 2, 4, 6, 8), dur=4, oct=4, amp=0.7, lpf=1600, room=0.4, mix=0.2)  # [chords]


# [scene beat keep n1]
d1 >> play("v  vv   ", amp=0.6)  # [kick]

d2 >> play("  u ", amp=0.8, sample=3, delay=0.03, room=0.2, mix=0.1)  # [snare]

d3 >> play("-", amp=[0.8, 0.4, 0.7, 0.4], sample=2, delay=late, pan=0.2)  # [hats]

b1 >> bass(chords + [0, 0, 4, 2], dur=[3/2, 1, 1, 1/2], oct=5, amp=0.15, lpf=500)  # [bass]

p1 >> rhpiano(chords + (0, 2, 4, 6, 8), dur=[3/2, 5/2], oct=4, amp=0.7, lpf=1800, room=0.4,
              mix=0.2)  # [chords]


# [scene melody keep n1 d1 d2 d3 b1 p1]
l1 >> kalimba([7, 6, 4, 2, 4, 3, 2, 0], dur=[1, 1/2, 1/2, 2, 1, 1/2, 1/2, 2], delay=late,
              amp=1.2, echo=0.75, room=0.5, mix=0.3)  # [melody]


# [scene outro keep n1 p1]
l1 >> kalimba([7, 4, 2, 0], dur=[3, 3, 4, 6], amp=1.2, echo=0.75, room=0.7, mix=0.4)  # [last notes]

# Everything off.
Clock.clear()
