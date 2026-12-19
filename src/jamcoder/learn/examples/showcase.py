# Showcase: a whole set, three scenes, two pages of controls
#
# Every view has something to show (JamCoder's screenshots use it too).
# Launcher (F8): three scenes with labels (one clip with a colour of its own), one-shot sounds in
# rows of their own (@6 to @8), a code pad. Mixer (F6): eight players.
# Player (F7): put the cursor on b1 or l1, they name effects and synth
# arguments. Controls (Shift+F7): two pages over several players.
# Run the cards above "intro", then "intro" (its ▶ in the launcher, or Ctrl+Enter
# on each block below the heading).

Clock.bpm = 122
Scale.default = Scale.minor
Root.default = "A"


def lift(key="C", bars=4):
    """Everything in another key for a few bars, then back."""
    Root.default = key
    Clock.future(bars * 4, lambda: Root.default.set("A"))


# Controls: two pages, knobs above, faders below
jcctl.page(1, knobs=["b1.lpf", "b1.room", "l1.lpf", "l1.room", "p1.lpf", "p1.room", "lo.lpf", "lo.mix"],
           faders=["d1.amp", "d2.amp", "b1.amp", "l1.amp", "p1.amp", "lo.amp", "k1.amp", "fx.amp"])
jcctl.page(2, knobs=["b1.lpr", "l1.echo", "p1.chop", "k1.lpf"], faders=["b1.sus", "l1.sus"])


# [scene intro]
d1 >> play("x   ", sample=2, amp=0.9)  # [kick]

d2 >> play("  - ", amp=0.4)  # [hat]

b1 >> bass([0, 0, 0, -2], dur=2, amp=0.2, lpf=900, lpr=0.4, room=0.2)  # [bass long]

l1 >> pluck([0, 4, 7, 4], dur=1, amp=0.3, lpf=3000, room=0.6, echo=0.25)  # [pluck slow]

p1 >> pads([(0, 2, 4)], dur=8, amp=0.4, lpf=1800, room=0.7, chop=0)  # [pad]

lo >> loop("foxdot", dur=12, lpf=1200, amp=0.5, room=0.5, mix=0.4)  # [voice]


# [scene groove]
d1 >> play("x-o-x-o-", sample=2, amp=1)  # [groove]

d2 >> play("[--]-[--]-", amp=0.5, pan=[-0.4, 0.4])  # [hats]

b1 >> bass([0, 0, 3, 4, 0, 0, 5, 4], dur=1/2, amp=0.2, lpf=1400, lpr=0.3)  # [bass run]

l1 >> pluck([0, 2, 4, 7, 4, 2], dur=1/4, amp=0.4, lpf=4000, echo=0.125)  # [arp]

p1 >> pads([(0, 2, 4), (3, 5, 7)], dur=4, amp=0.4, lpf=2400, room=0.6)  # [chords]

k1 >> keys([0, 2, 4, 2], dur=1, oct=6, amp=0.3, lpf=2000)  # [keys]


# [scene break keep p1]
d1 >> play("x       ", sample=2, amp=0.7)  # [one]

d2 >> play("        [--]----", amp=0.5)  # [roll]

b1 >> bass([0, -3], dur=4, amp=0.2, lpf=600)  # [bass drop]

# A colour in the mark is for this clip only; the rest take the track's colour.
l1 >> pluck([7, 4, 2, 0], dur=1/2, amp=0.4, lpf=linvar([800, 4000], 16))  # [sweep pink]

lo >> loop("foxdot", P[0, 2, 4, 6], dur=2, sus=1, amp=0.5, lpf=2000)  # [voice chops]


# Sounds: one each time, at once, in rows of their own (@6 to @8), in no scene.
fx >> play("!", amp=0.8)  # [yeah @6]
once(fx, now=True)

fx >> play("#", amp=0.7)  # [crash @7]
once(fx, now=True)

fx >> play("/", amp=0.8)  # [reverse @8]
once(fx, now=True)

# A block without players gets a pad only when marked; it runs at once.
lift("C")  # [lift @6]

# Everything off.
Clock.clear()
