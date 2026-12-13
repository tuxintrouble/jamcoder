# 11 · Several devices at once
#
# A nanoKONTROL2 to mix, an APC mini to launch, a keyboard to play: they all
# run together, and none of them needs a line of code. Each one only moves
# what the views show: the mixer (F6), the player view (F7), the fixed
# controls (Shift+F7), the launcher (F8), the keyboard (F9). No device at
# hand? The views work with the mouse.
# Run the cards one by one (Ctrl+Enter).

# Tools > Settings > devices lists every MIDI input. Say what each is; a
# "device" gets a tick for each mode (JamCoder suggests them):
#   nanoKONTROL2   device: mixer, instrument, fixed   CYCLE goes round them
#   APC mini mk2   device: mixer, launcher            pads launch, faders mix
#   Keystation     keyboard                           plays the keyboard's synth
# JamCoder starts each one when it is plugged in, and again after a restart.

# Some players to work with.
d1 >> play("x-o-")
d2 >> play(" * *", amp=0.6)
b1 >> bass([0, 0, 3, 4], dur=1/2)
p1 >> pluck([0, 2, 4, 7], dur=1/4, amp=0.6)

# Both mixers move the same strips: fader 1 of the nanoKONTROL2 and of the
# APC mini, and the first strip on screen, are one volume.
jcmix.strips(d1, d2, b1, p1)

# The keyboard plays a synth of its own.
jckey.synth(pluck, amp=0.8)

# Devices can steer each other's players: the keyboard's volume fader sets
# how loud the pluck is (and no longer the keyboard) ...
jckey.own_volume = False
p1 >> pluck([0, 2, 4, 7], dur=1/4, amp=jckey.volume.amp())

# ... and a knob you learned (right-click a knob in the player view, move
# the knob on any device) its filter.
p1 >> pluck([0, 2, 4, 7], dur=1/4, amp=jckey.volume.amp(), lpf=jcmidi.cc(16).hz(400, 6000))

# One device mixes, the other only plays: untick mixer for the
# nanoKONTROL2. Its knobs and faders then turn the parameters of the player
# at the cursor (F7) and the fixed controls (Shift+F7), while the APC
# mini's faders mix.

# A device of your own: a device file says what it is (the manual's page
# "Describe your own controller"). Save it, and JamCoder takes it at once.

# Done.
jckey.own_volume = True
Clock.clear()
