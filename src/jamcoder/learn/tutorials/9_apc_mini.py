# 9 · Launching clips
#
# A grid that starts your blocks like clips: every player has a column, its
# variations lie one below the other. F8 shows it under the editor, worked
# with the mouse. A pad controller (APC mini mk2, Launchpad) works it too:
# Tools > Settings > devices, set its MIDI input to "device" and tick
# launcher (and mixer, for its faders to mix). Run the cards one by one
# (Ctrl+Enter) and watch the grid.

# Every block with a player is a clip. Its column is the player,
# its row the how-manyth block of that player from the top.
d1 >> play("x-o-")

d1 >> play("x-o-[--]-o-")

# A second player, a second column. A pad starts its block at the next
# bar; the pad of what a player plays lights up, also after Ctrl+Enter here.
b1 >> bass([0, 0, 3, 4], dur=1/2)

b1 >> bass([0, 2, 3, 5], dur=1/4)

# A comment in brackets names the clip, colours it, or gives it a row:
# label, colour and @row, each one optional, in any order.
p1 >> pluck([0, 2, 4, 7], dur=1/4, amp=0.6)  # [arp blue]

p1 >> pluck([7, 4, 2, 0], dur=1/2, amp=0.6)  # [down purple @3]

# A block without players joins only when it is marked. It goes to the
# column "code" and runs at once, not at the bar.
Clock.bpm = 132  # [faster orange]

Clock.bpm = 120  # [slower]

# A sound for a moment: once() plays the player's next sound one time, then
# stops it. With now=True it does not wait for the bar: right for effects.
# The blocks share player s1, so they lie in one column, and a pad pressed
# again starts its sound over, as on a sampler (cut=False: they overlap).
s1 >> play("!", amp=0.8)  # [yeah red]
once(s1, now=True)

s1 >> play("#", amp=0.7)  # [crash yellow]
once(s1, now=True)

# The ▶ at the right of a row starts the whole row together, at the bar: a
# scene. The ■ under a column stops its player at the bar, the last ■ all.
# Shift+click on a pad stops its player. On an APC mini the same buttons are
# on the device; shift with the four right buttons below (▲ ▼ ◀ ▶) shows the
# next 8 columns or rows, and faders 1 to 8 are the columns' volume. Shift
# with the first four buttons below chooses the mode: mixer, instrument,
# fixed, launcher. The pads launch in every mode; the faders follow it.

# From code: launch a pad (column, row), a row, stop a column or all.
jclaunch.launch(2, 1)
jclaunch.scene(2)
jclaunch.stop(2)

# Off the grid: a block with # [-], players with # [- p9] anywhere,
# everything between # [- begin] and # [- end].
p9 >> pluck([0], dur=4)  # [-]

# A hi-hat to go with the kick and snare: a column of its own for now.
d2 >> play(" * *", amp=0.6)

# A group as one column: d1 and d2 share it, its stop button and fader
# act on both.
drums = Group(d1, d2)  # [strip]

# Or say in code which column is what; the rest follows the text.
# The mixer (F6) and every device that mixes use the same strips.
jcmix[3].bind(b1)

jcmix.strips(d1, b1, p1)

# Your own pad controller: describe it in a device file (the manual's page
# "Describe your own controller"), set it to "device", tick launcher, done.

# Everything off.
Clock.clear()
