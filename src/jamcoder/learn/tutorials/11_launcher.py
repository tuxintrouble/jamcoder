# 11 · Launcher and scenes
#
# A grid that starts your blocks like clips: every player has a column, its
# variations lie one below the other. F8 or Ctrl+Alt+G shows it under the
# editor, worked with the mouse or a grid controller (lesson "Controllers").
# Run the cards one by one (Ctrl+Enter) and watch the grid.

# Every block with a player is a clip. Its column is the player,
# its row the how-manyth block of that player from the top.
d1 >> play("x-o-")

d1 >> play("x-o-[--]-o-")

# A second player, a second column. A pad starts its block at the next
# bar; the pad of what a player plays lights up, also after Ctrl+Enter here.
b1 >> bass([0, 0, 3, 4], dur=1/2, amp=0.2)

b1 >> bass([0, 2, 3, 5], dur=1/4, amp=0.2)

# A comment in brackets names the clip, colours it, or gives it a row:
# label, colour and @row, each one optional, in any order.
p1 >> pluck([0, 2, 4, 7], dur=1/4, amp=0.6)  # [arp blue]

p1 >> pluck([7, 4, 2, 0], dur=1/2, amp=0.6)  # [down purple @3]

# A number puts the block on a key: Alt+1 runs it from anywhere in the
# text, Alt+0 is 10. Here Alt+4.
p1 >> pluck([0, 4, 7, 11], dur=1/4, amp=0.6)  # [4 high]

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
# Shift+click on a pad stops its player.

# Scenes written as such: a heading # [scene name] makes the blocks below
# it, up to the next heading, one row. Launching it stops the players it
# has no block for; keep names those that play on. Open the example
# "Clip launcher" (Help > Examples) for a whole set built this way:
#
#   # [scene intro]
#   d1 >> play("x   ")
#
#   b1 >> bass([0, 0, 0, -2], dur=2, amp=0.2)
#
#   # [scene break keep b1]
#   d1 >> play("x       ")

# From code: launch a pad (column, row), a row, stop a column or all.
jclaunch.launch(2, 1)
jclaunch.scene(2)
jclaunch.stop(2)

# Off the grid: a block with # [-], players with # [- p9] anywhere,
# everything between # [- begin] and # [- end].
p9 >> pluck([0], dur=4)  # [-]   it plays, but gets no pad

# The columns are the mixer's strips (F6): a Group marked # [strip] is one
# column, jcmix.strips(…) sets the order.
jcmix.strips(d1, b1, p1)

# Everything off.
Clock.clear()
