# Style: Trance
#
# Fast and euphoric: a bass that rolls between the kicks, a plucked arpeggio
# with echo, wide saws, and a break that makes everybody wait for the drop.
#
# Run the card below with Ctrl+Enter: tempo, key, chords and tune. F8 shows the
# launcher: start the scenes from the top with the ▶ at the right of a row.

Clock.bpm = 138
Scale.default = Scale.minor
Root.default = "A"
chords = var([0, 5, 2, 6], 4)
arp = P[0, 4, 7, 9, 7, 4, 11, 7]
tune = P[4, 7, 6, 7, 5, 4, 6, 4, 2, 3, 6, 8]


# [scene intro]
d1 >> play("x ", amp=0.5, sample=4)  # [kick]

d3 >> play(" =", amp=0.5, sample=1)  # [open hat]

b1 >> sawbass(chords, dur=1/4, sus=1/6, oct=4, amp=[0, 0.8, 1, 0.9], lpf=900)  # [rolling bass]


# [scene arp]
d1 >> play("x ", amp=0.5, sample=4)  # [kick]

d2 >> play("  * ", amp=0.9, sample=3, room=0.4, mix=0.2)  # [clap]

d3 >> play(" =", amp=0.5, sample=1)  # [open hat]

b1 >> sawbass(chords, dur=1/4, sus=1/6, oct=4, amp=[0, 0.8, 1, 0.9], lpf=900)  # [rolling bass]

l1 >> pluck(chords + arp, dur=1/4, amp=0.8, pan=[-0.5, 0.5], echo=0.75, room=0.5, mix=0.3)  # [arp]


# [scene break]
p1 >> supersaw(chords + (0, 2, 4), pan=(-0.5, 0, 0.5), dur=4, amp=1.6, hpf=200, room=0.8, mix=0.4,
               lpf=linvar([700, 5000], [64, inf], start=now))  # [saws opening]

l1 >> pluck(chords + arp, dur=1/4, amp=0.7, pan=[-0.5, 0.5], echo=0.75, room=0.7, mix=0.5)  # [arp far]

l2 >> charm(tune, dur=[3/2, 3/2, 1], amp=1.5, room=0.7, mix=0.4)  # [tune]


# [scene build keep p1 l1]
d2 >> play("o", dur=var([1, 1/2, 1/4], [16, 8, inf], start=now),
           amp=linvar([0.1, 0.4], [32, inf], start=now))  # [roll]

n1 >> pink([0], dur=1/4, sus=1/2, amp=linvar([0, 0.7], [32, inf], start=now),
            hpf=linvar([300, 7000], [32, inf], start=now))  # [riser]


# [scene drop]
d1 >> play("x ", amp=0.5, sample=4)  # [kick]

d2 >> play("  * ", amp=0.9, sample=3, room=0.4, mix=0.2)  # [clap]

d3 >> play("-=", amp=[0.4, 0.5], sample=1)  # [hats]

b1 >> sawbass(chords, dur=1/4, sus=1/6, oct=4, amp=[0, 0.8, 1, 0.9], lpf=1200)  # [rolling bass]

p1 >> supersaw(chords + (0, 2, 4), pan=(-0.5, 0, 0.5), dur=1/4, amp=[0.2, 0.8, 1.3, 1.1], hpf=250,
               room=0.5, mix=0.2)  # [saws pumping]

l1 >> pluck(chords + arp, dur=1/4, amp=0.7, pan=[-0.5, 0.5], echo=0.75, room=0.5, mix=0.3)  # [arp]

l2 >> supersaw(tune, dur=[3/2, 3/2, 1], oct=6, amp=1.5, hpf=400, echo=0.75, room=0.6, mix=0.3)  # [lead]


# A sound for a moment: its pad plays it once, at once.
fx >> play("#", amp=0.5, room=0.8, mix=0.3)  # [crash @6]
once(fx, now=True)

# Everything off.
Clock.clear()
