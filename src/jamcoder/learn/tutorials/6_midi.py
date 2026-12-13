# 6 · Mixer, player view and fixed controls
#
# Views under the editor that work with the mouse, and with a MIDI
# controller such as the nanoKONTROL2 if you have one. F6 shows the mixer,
# F7 the player view, Shift+F7 the fixed controls; the same key again hides
# it.
# Run the cards one by one (Ctrl+Enter).

# Some players to mix.
d1 >> play("x-o-")
b1 >> bass([0, 0, 3, 4], dur=1/2)
p1 >> pluck([0, 2, 4, 7], dur=1/4, amp=0.6)

# F6: a strip per player, in the order they appear in the text. The fader
# is its volume, the knob its panning; S stops and starts it now, R at the
# next bar, M mutes, ◎ solos. The master at the right is everything.
# The fader does not touch your code: run a line again, the level stays.

# Which strip is what can be said in code; the rest follows the text.
jcmix.strips(d1, b1, p1)

# A group is one strip: its fader and buttons act on all its players.
drums = Group(d1)  # [strip]

# F7: the player at the cursor, its strip on the left, then a knob per
# parameter. Put the cursor on the pluck line and turn the lpf knob: the
# number in the line changes, and the player plays it at once.
p1 >> pluck([0, 2, 4, 7], dur=1/4, amp=0.6, lpf=1200, room=0.3)

# The view follows the cursor. From code: show b1, turn to its second page.
jcpar.focus(b1)
jcpar.page(2)

# Shift+F7: the fixed controls. Parameters of any player on one page, knobs
# above, faders below; they do not follow the cursor, so the pluck's filter
# stays at hand while you write the drums. Right-click a knob in the player
# view, "p1.lpf to fixed", and JamCoder writes a line like this one. A move
# writes the number into the player's line, as in the player view.
jcfix.page(1, knobs=["p1.lpf", "p1.room"], faders=["b1.amp"])

# A controller: Tools > Settings > devices, set its MIDI input to "device"
# and tick mixer, instrument and fixed. Its faders now move the strips of
# the mixer, and its mode button (CYCLE on the nanoKONTROL2) goes on to the
# player view and the fixed controls, where its knobs and faders turn the
# parameters. A control takes over a value only when it reaches it:
# nothing jumps.

# One knob just for you: right-click a knob in the player view (or Ctrl+L
# on a number), then move a knob on the device. The line gets jcmidi.cc(...),
# and that knob drives the parameter whatever the view shows.
p1 >> pluck([0, 2, 4, 7], dur=1/4, amp=0.6, lpf=jcmidi.cc(16).hz(200, 8000))

# Stop everything.
Clock.clear()
