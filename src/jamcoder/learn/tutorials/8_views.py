# 8 · Mixer, Player and Controls
#
# Views under the editor, worked with the mouse (a controller can work
# them too, lesson 11). F6 or Ctrl+Alt+M shows the mixer, F7 or Ctrl+Alt+P
# the player, Shift+F7 or Ctrl+Alt+C the controls; the same key again
# folds the view to its head.
# Run the cards one by one (Ctrl+Enter).

# Some players to mix.
d1 >> play("x-o-")
d2 >> play(" * *", amp=0.6)
b1 >> bass([0, 0, 3, 4], dur=1/2)
p1 >> pluck([0, 2, 4, 7], dur=1/4, amp=0.6)

# F6: a strip per player, in the order they appear in the text. The fader
# is its volume, the knob its panning; S stops and starts it now, B at the
# next bar, M mutes, ◎ solos, cue sends it to the headphones only (a sound
# card with a second output; settings page Audio). ↳ jumps to its code,
# ▤ shows it in Player. The master at the right of every view is everything.
# The fader does not touch your code: run a line again, the level stays.
# Four fifths up is 0 dB, as written; above that it gets louder. Saving
# the set writes the mix into a line at its end, jcmix.levels(…).

# Which strip is what can be said in code; the rest follows the text.
jcmix.strips(d1, d2, b1, p1)

# A Group is several players as one: what you set on it goes to all.
drums = Group(d1, d2)
drums.amp = 0.6

# Marked # [strip], it is one strip as well: one fader, one S for both.
drums = Group(d1, d2)  # [strip]

# F7: the player at the cursor, its strip on the left, then a knob per
# parameter its line names. Put the cursor on the pluck line and turn the
# lpf knob: the number in the line changes, and the player plays it at once.
# "+ parameter" in the head adds one: type "ch", Enter, and chop is in the line.
p1 >> pluck([0, 2, 4, 7], dur=1/4, amp=0.6, lpf=1200, room=0.3)

# The view follows the cursor. From code: show b1, turn to its second page.
jcpar.focus(b1)
jcpar.page(2)

# Shift+F7: the controls. Parameters of any player on one page; they do
# not follow the cursor, so the pluck's filter stays at hand while you
# write the drums. Click the "+" of a free place and type "p1 lp", or
# right-click a knob in Player, "p1.lpf to controls": JamCoder writes a
# line like this one. A move writes the number into the player's line.
jcctl.page(1, knobs=["p1.lpf", "p1.room"], faders=["b1.amp"])

# Stop everything.
Clock.clear()
