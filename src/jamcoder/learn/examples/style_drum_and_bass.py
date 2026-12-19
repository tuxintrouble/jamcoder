# Style: Drum & Bass
#
# Two speeds at once: the drums race at 174, bass and pads move at half of
# it. The snare stands firm on 2 and 4, the second kick comes late.
#
# Run the card below with Ctrl+Enter: tempo, key and chords. F8 shows the
# launcher: start the scenes from the top with the ▶ at the right of a row.

Clock.bpm = 174
Scale.default = Scale.minor
Root.default = "F"
chords = var([0, 5, 3, 4], 8)


# [scene intro]
d3 >> play("-", amp=[0.6, 0.3, 0.5, 0.3], sample=2)  # [hats]

p1 >> ambi(chords + (0, 2, 4, 6), dur=8, amp=0.7, hpf=150, room=0.8, mix=0.5)  # [pad]

l1 >> bell(PRand([0, 2, 4, 6, 7, 9]), dur=PRand([1, 3/2, 2, 3]), amp=0.3, echo=1.5, room=0.8,
           mix=0.5, pan=PWhite(-0.8, 0.8))  # [drops]


# [scene roller]
d1 >> play("x    x  ", amp=0.5, sample=4)  # [kick]

d2 >> play("  o ", amp=0.6, sample=2, room=0.2, mix=0.15)  # [snare]

d3 >> play("---=", amp=[0.6, 0.3, 0.5, 0.4], sample=2)  # [hats]

d4 >> play("   i     i    i ", dur=1/4, amp=0.2, sample=2)  # [ghosts]

b1 >> jbass([0, 0, 2, 0, -1], dur=[3/2, 1, 3/2, 2, 2], oct=4, amp=0.55, lpf=300)  # [sub]

b2 >> sawbass(P[0, 0, 2, 0, -1] + (0, 0.15), dur=[3/2, 1, 3/2, 2, 2], oct=5, amp=0.5, hpf=120,
              lpf=linvar([400, 1500], 4))  # [reese]


# [scene break]
p1 >> ambi(chords + (0, 2, 4, 6), dur=8, amp=0.7, hpf=150, room=0.8, mix=0.5,
            lpf=linvar([500, 5000], [64, inf], start=now))  # [pad opening]

l1 >> rhpiano(chords + [0, 4, 7, 9, 7, 4], dur=1, amp=0.6, echo=1.5, room=0.8, mix=0.4)  # [keys]

b1 >> jbass(chords, dur=8, oct=4, amp=0.4, lpf=300)  # [sub long]


# [scene drop]
d1 >> play("x    x  x x  x  ", amp=0.5, sample=4)  # [kick broken]

d2 >> play("  o ", amp=0.6, sample=2, room=0.2, mix=0.15)  # [snare]

d3 >> play("~", dur=1, amp=0.4, sample=2)  # [ride]

d4 >> play("  ii   i i i  ii", dur=1/4, amp=[0.2, 0.3], sample=2)  # [ghosts]

b1 >> jbass([0, 0, 0, 2, 0, -1, -2], dur=[1, 1/2, 1, 3/2, 1, 1, 2], oct=4, amp=0.55, lpf=300)  # [sub]

b2 >> sawbass(P[0, 0, 0, 2, 0, -1, -2] + (0, 0.15), dur=[1, 1/2, 1, 3/2, 1, 1, 2], oct=5, amp=0.35,
              hpf=120, lpf=linvar([300, 2500], [1, 1]), lpr=0.4)  # [reese growl]

l1 >> rhpiano([(0, 2, 4, 6)], dur=[3/2, 13/2], sus=1/2, amp=0.7, echo=0.75, room=0.7, mix=0.4)  # [stab]


# A sound for a moment: its pad plays it once, at once.
fx >> play("#", amp=0.5, room=0.8, mix=0.3)  # [crash @6]
once(fx, now=True)

# Everything off.
Clock.clear()
