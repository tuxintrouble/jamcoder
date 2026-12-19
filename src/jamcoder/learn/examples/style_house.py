# Style: House
#
# Four to the floor, claps on 2 and 4, an open hi-hat between the beats, and
# warm seventh chords that never fall on the beat.
#
# Run the card below with Ctrl+Enter: tempo, key and chords. F8 shows the
# launcher: start the scenes from the top with the ▶ at the right of a row.

Clock.bpm = 122
Scale.default = Scale.minor
Root.default = "A"
chords = var([0, 3, 5, 4], 8)


# [scene intro]
d1 >> play("X ", amp=1)  # [kick]

d4 >> play("s", dur=1/4, amp=[0.5, 0.2, 0.6, 0.3], sample=2, pan=0.3)  # [shaker]

p1 >> rhpiano(chords + (0, 2, 4, 6), dur=[3/2, 5/2], sus=1/2, amp=0.6,
              lpf=linvar([500, 2500], 32), room=0.5, mix=0.3)  # [keys far]


# [scene groove]
d1 >> play("X ", amp=1)  # [kick]

d2 >> play("  * ", amp=0.6, sample=1, room=0.3, mix=0.2)  # [clap]

d3 >> play(" =", amp=0.8, sample=1)  # [open hat]

d4 >> play("s", dur=1/4, amp=[0.5, 0.2, 0.6, 0.3], sample=2, pan=0.3)  # [shaker]

b1 >> bass(chords + [0, 0, 7, 0, 4], dur=[3/4, 3/4, 1/2, 5/4, 3/4], sus=1/3, oct=4, amp=0.2)  # [bass]

p1 >> rhpiano(chords + (0, 2, 4, 6), dur=[3/4, 3/4, 1, 3/2], sus=1/4, amp=0.7, room=0.4,
              mix=0.2)  # [keys]


# [scene break]
d4 >> play("s", dur=1/4, amp=[0.5, 0.2, 0.6, 0.3], sample=2, pan=0.3)  # [shaker]

p1 >> rhpiano(chords + (0, 2, 4, 6), dur=4, amp=0.7, room=0.7, mix=0.4)  # [keys long]

p2 >> strings(chords + (0, 2, 4), pan=(-0.5, 0, 0.5), dur=8, amp=1.2, hpf=300, room=0.7,
             mix=0.4)  # [strings]

l1 >> organ2([7, 4, 6, 4, 2, 0], dur=[3/4, 3/4, 1/2, 1, 1/2, 1/2], sus=1/4, amp=1.2,
             echo=0.75, room=0.4, mix=0.2)  # [organ]


# [scene peak]
d1 >> play("X ", amp=1)  # [kick]

d2 >> play("  * ", amp=0.6, sample=1, room=0.3, mix=0.2)  # [clap]

d3 >> play("-=", amp=[0.6, 0.8], sample=1)  # [hats]

d4 >> play("s", dur=1/4, amp=[0.5, 0.2, 0.6, 0.3], sample=2, pan=0.3)  # [shaker]

b1 >> bass(chords + [0, 0, 7, 0, 4, 7], dur=[3/4, 3/4, 1/2, 3/4, 1/2, 3/4], sus=1/3, oct=4,
           amp=0.2)  # [bass busy]

p1 >> rhpiano(chords + (0, 2, 4, 6), dur=[3/4, 3/4, 1, 3/2], sus=1/4, amp=0.7, room=0.4,
              mix=0.2)  # [keys]

p2 >> strings(chords + (0, 2, 4), pan=(-0.5, 0, 0.5), dur=8, amp=0.9, hpf=300, room=0.7,
             mix=0.4)  # [strings]

l1 >> organ2([7, 4, 6, 4, 2, 0], dur=[3/4, 3/4, 1/2, 1, 1/2, 1/2], sus=1/4, amp=1,
             echo=0.75, room=0.4, mix=0.2)  # [organ]


# A sound for a moment: its pad plays it once, at once.
fx >> play("#", amp=0.5, room=0.8, mix=0.3)  # [crash @6]
once(fx, now=True)

# Everything off.
Clock.clear()
