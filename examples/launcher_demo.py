# Launcher demo: one set, five scenes, built from a sandbox jam.
#
# F8 shows the launcher. Each heading "# [scene name]" makes a row of pads,
# each player a column (in the order the players first appear). A scene
# button at the right starts its whole row at the next bar and stops what
# the scene has no block for; "keep" lets players play on. A pad starts
# one block.
#
# Pads as switches: Tools > Settings > devices > launcher,
# "a playing pad: stops". Then a second press stops the player.
#
# Colours come from the player names (Settings > colours > load presets):
# drums green, loops blue, pads orange, leads magenta, bass yellow, effects
# white. A colour in a block's mark, as "# [lead red]", wins for its pad,
# and the column takes it on while that block plays.

Clock.bpm = 130
Scale.default = Scale.minor

chords = P[(0, 2, 4), (-2, 0, 2), (-3, -1, 1), (-1, 1, 3)]


# [scene intro]
p1 >> pads(chords, dur=8, sus=8, amp=0.45, room=0.6, mix=0.5)  # [chords]

lo >> loop("foxdot", dur=12, lpf=900, amp=0.6, room=0.5, mix=0.4)  # [voice loop]

hh >> play("-", dur=1/2, amp=0.4)  # [soft hats]


# [scene groove keep p1]
k1 >> play("v", dur=1, atk=0)  # [four floor]

hh >> play("-----=--", dur=1/4, amp=0.89, chop=4)  # [hats 16]

b1 >> sawbass([0, 0], dur=[drest(1/4), 1/4, 1/4],  # [saw bass]
              lpf=linvar([400, 800], 16), lpr=0.972,
              echo=0.27, room=0.5, mix=0.21, amp=0.57)


# [scene build]
# [keep b1 p1]
k1 >> play("v", dur=2, atk=0)  # [half time]

hh >> play("-------", dur=1/4, amp=1.2, room=0.1, mix=0.2)  # [hats open]

sd >> play("    o   ", sample=3, dur=1/4, amp=0.3, decay=1.35)  # [snare]

l1 >> prophet([0], dur=1/4, lpf=linvar(200, 8000, 16), amp=0.71, fmod=3.97)  # [rise]


# [scene drop]
k1 >> play("X", dur=1, sample=4, amp=1.25)  # [big kick]

hh >> play("-----=--", dur=1/4, amp=0.89, chop=4)  # [hats 16]

sd >> play("   *  * ", dur=1/4, amp=1.5, echo=0.9, room=0.25, mix=0.23)  # [claps]

b1 >> sawbass([0, 0], dur=[drest(1/4), 1/4, 1/4], lpf=8000, lpr=0.972,  # [bass open]
              echo=0.27, room=0.5, mix=0.21, amp=0.57)

l1 >> prophet([0, 2, 4, 7], dur=1/4, lpf=4000, amp=0.71, fmod=3.97)  # [lead]


# [scene outro]
p1 >> pads(chords, dur=8, sus=8, amp=0.35, room=0.8, mix=0.6)  # [chords wide]

lo >> loop("foxdot", P[0, 2, 4, 6], dur=2, sus=1, amp=0.5, lpf=1200, room=0.5)  # [voice chops]

l1 >> pluck([4, 2, 0], dur=[rest(2), 3/2, 9/2], sus=1/4, amp=0.85,  # [pluck]
            room=0.3, mix=0.39, lpf=896)


# One-shot: its own row (@6), in no scene; fires at once, not at the bar.
# Without "now=True" it would wait for the bar like the other pads.
fx >> loop("foxdot", dur=12, rate=1.1, room=0.4, mix=0.3)  # [FoxDot! @6]
once(fx, now=True)
