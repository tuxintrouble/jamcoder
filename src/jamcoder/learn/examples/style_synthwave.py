# Style: Synthwave
#
# The eighties as they never were: a bass in eighth notes, a snare with a
# big room, warm analogue chords and a lead that sings over them.
#
# Run the card below with Ctrl+Enter: tempo, key and chords. F8 shows the
# launcher: start the scenes from the top with the ▶ at the right of a row.

Clock.bpm = 100
Scale.default = Scale.minor
Root.default = "A"
chords = var([0, 5, 2, 6], 4)


# [scene intro]
p1 >> prophet(chords + (0, 2, 4), pan=(-0.5, 0, 0.5), dur=4, amp=1.5, lpf=2500, room=0.8,
              mix=0.4)  # [prophet]

l1 >> pulse(chords + [0, 2, 4, 7, 4, 2, 4, 7], dur=1/4, sus=1/8, amp=0.8, lpf=2500, echo=0.75,
            room=0.5, mix=0.3, pan=[-0.5, 0.5])  # [arp]


# [scene verse]
d1 >> play("x   ", amp=0.5, sample=4)  # [kick]

d2 >> play("  O ", amp=0.6, sample=2, room=0.8, mix=0.35)  # [big snare]

d3 >> play("-", amp=[0.6, 0.3], sample=2)  # [hats]

b1 >> bass(chords, dur=1/2, sus=0.4, oct=4, amp=[0.2, 0.13])  # [bass]

p1 >> prophet(chords + (0, 2, 4), pan=(-0.5, 0, 0.5), dur=4, amp=1.4, lpf=2000, room=0.7,
              mix=0.4)  # [prophet]


# [scene chorus]
d1 >> play("x ", amp=0.5, sample=4)  # [kick four]

d2 >> play("  O ", amp=0.6, sample=2, room=0.8, mix=0.35)  # [big snare]

d3 >> play("--=-", dur=1/4, amp=[0.5, 0.2, 0.5, 0.2], sample=2)  # [hats]

d4 >> play("m", dur=[14, 1/2, 1/2, 1], amp=[0, 0.6, 0.6, 0.6], rate=[1, 1.5, 1.2, 1], room=0.6,
           mix=0.3)  # [toms]

b1 >> bass(chords + [0, 0, 7, 0, 0, 7, 0, 7], dur=1/4, sus=0.2, oct=4,
           amp=[0.2, 0.12, 0.16, 0.12])  # [bass fast]

p1 >> prophet(chords + (0, 2, 4, 7), dur=4, amp=1.1, lpf=5000, room=0.7, mix=0.4)  # [prophet open]

l1 >> pulse(chords + [0, 2, 4, 7, 4, 2, 4, 7], dur=1/4, sus=1/8, amp=0.6, lpf=3500, echo=0.75,
            room=0.5, mix=0.3, pan=[-0.5, 0.5])  # [arp]

l2 >> saw([4, 7, 7, 5, 6, 4, 3, 1], dur=[3, 1, 3, 1, 3, 1, 2, 2], amp=1.2, vib=5, vibdepth=0.01,
          lpf=3000, echo=0.75, room=0.7, mix=0.4)  # [lead]


# [scene bridge keep p1]
l1 >> pulse(chords + [0, 2, 4, 7, 4, 2, 4, 7], dur=1/4, sus=1/8, amp=0.8, lpf=2500, echo=0.75,
            room=0.5, mix=0.3, pan=[-0.5, 0.5])  # [arp]

b1 >> bass(chords, dur=4, oct=4, amp=0.12)  # [bass long]


# A sound for a moment: its pad plays it once, at once.
fx >> play("#", amp=0.5, room=0.8, mix=0.3)  # [crash @6]
once(fx, now=True)

# Everything off.
Clock.clear()
