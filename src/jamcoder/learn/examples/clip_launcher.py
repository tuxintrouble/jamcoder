# Clip launcher: five players, three scenes, three sounds
#
# A set for the APC mini (or its copy on screen, F6): five players in five
# columns, each with three variations, one per scene. A scene button on the
# right starts a whole row at the next bar; a pad switches one player. The
# sixth column has sounds for a moment, played at once. Run the first two
# cards with Ctrl+Enter, then play from the grid.

Clock.bpm = 122
Scale.default = Scale.minor
Root.default = "A"

from apc_mini import ApcMini
apc = ApcMini()

# ---- scene 1: intro ----

d1 >> play("x   ", sample=2, amp=0.9)  # [kick]

d2 >> play("  - ", amp=0.4)  # [hat]

b1 >> bass([0, 0, 0, -2], dur=2, amp=0.6)  # [bass long green]

p1 >> pluck([0, 4, 7, 4], dur=1, amp=0.3, room=0.6)  # [pluck slow cyan]

k1 >> pads([(0, 2, 4)], dur=8, amp=0.4)  # [pad blue]

# ---- scene 2: groove ----

d1 >> play("x-o-x-o-", sample=2, amp=1)  # [groove]

d2 >> play("[--]-[--]-", amp=0.5, pan=[-0.4, 0.4])  # [hats]

b1 >> bass([0, 0, 3, 4, 0, 0, 5, 4], dur=1/2, amp=0.8)  # [bass run green]

p1 >> pluck([0, 2, 4, 7, 4, 2], dur=1/4, amp=0.4)  # [arp cyan]

k1 >> pads([(0, 2, 4), (3, 5, 7)], dur=4, amp=0.4)  # [chords blue]

# ---- scene 3: break ----

d1 >> play("x       ", sample=2, amp=0.7)  # [one orange]

d2 >> play("        [--]----", amp=0.5)  # [roll orange]

b1 >> bass([0, -3], dur=4, amp=0.7)  # [bass drop orange]

p1 >> pluck([7, 4, 2, 0], dur=1/2, amp=0.4, lpf=linvar([800, 4000], 16))  # [sweep orange]

k1 >> pads([(0, 2, 4)], dur=8, amp=0.5, room=0.9, mix=0.5)  # [wash orange]

# ---- sounds: one each time, at once (rows 6 to 8, away from the scenes) ----

s1 >> play("!", amp=0.8)  # [yeah red @6]
once(s1, now=True)

s1 >> play("#", amp=0.7)  # [crash yellow @7]
once(s1, now=True)

s1 >> play("/", amp=0.8)  # [reverse pink @8]
once(s1, now=True)

# Everything off.
Clock.clear()
