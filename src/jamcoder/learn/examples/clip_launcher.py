# Clip launcher: six players, three scenes, three sounds, a function
#
# F8 shows the launcher. Each heading "# [scene name]" is a row of pads, each
# player a column. A scene button on the right starts its whole row at the
# next bar and stops what the scene has no block for: the loop has no pad in
# "groove", so that scene stops it and "break" brings it back. "keep" lets a
# player play on. A pad switches one player. The column "fx" has sounds for a
# moment, played at once; the column "code" calls a function of your own.
# The intro's kick says after(times=4, scene="groove"): after four runs of
# it the groove starts by itself; its pad counts "2/4 → groove".
# Run the card below with Ctrl+Enter, then play from the grid.

Clock.bpm = 122
Scale.default = Scale.minor
Root.default = "A"
def lift(key="C", bars=4):
    """Everything in another key for a few bars, then back to A."""
    Root.default = key
    Clock.future(bars * 4, lambda: Root.default.set("A"))


# [scene intro]
d1 >> play("x   ", sample=2, amp=0.9)  # [kick]
after(times=4, scene="groove")

d2 >> play("  - ", amp=0.4)  # [hat]

b1 >> bass([0, 0, 0, -2], dur=2, amp=0.2)  # [bass long]

l1 >> pluck([0, 4, 7, 4], dur=1, amp=0.3, room=0.6)  # [pluck slow]

p1 >> pads([(0, 2, 4)], dur=8, amp=0.4)  # [pad]

lo >> loop("foxdot", dur=12, lpf=1200, amp=0.5, room=0.5, mix=0.4)  # [voice]


# [scene groove]
d1 >> play("x-o-x-o-", sample=2, amp=1)  # [groove]

d2 >> play("[--]-[--]-", amp=0.5, pan=[-0.4, 0.4])  # [hats]

b1 >> bass([0, 0, 3, 4, 0, 0, 5, 4], dur=1/2, amp=0.2)  # [bass run]

l1 >> pluck([0, 2, 4, 7, 4, 2], dur=1/4, amp=0.4)  # [arp]

p1 >> pads([(0, 2, 4), (3, 5, 7)], dur=4, amp=0.4)  # [chords]


# [scene break keep p1]
d1 >> play("x       ", sample=2, amp=0.7)  # [one]

d2 >> play("        [--]----", amp=0.5)  # [roll]

b1 >> bass([0, -3], dur=4, amp=0.2)  # [bass drop]

l1 >> pluck([7, 4, 2, 0], dur=1/2, amp=0.4, lpf=linvar([800, 4000], 16))  # [sweep]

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
