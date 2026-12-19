# 15 · Controllers
#
# A nanoKONTROL2 to mix, an APC mini to launch, a keyboard to play: they
# run together, and none of them needs a line of code. Each one moves what
# the views show (lessons "Mixer, Player and Controls" and "Launcher").
# Then the other way: a knob of any controller in your code.
# Run the cards one by one (Ctrl+Enter).

# Tools > Settings, page Devices, lists every MIDI input. Say what each is;
# a "device" gets a tick for each mode (JamCoder suggests them):
#   nanoKONTROL2   device: mixer, player, controls   CYCLE goes round them
#   APC mini mk2   device: mixer, launcher            pads launch, faders mix
#   Keystation     keyboard                           plays the keyboard's synth
# JamCoder starts each one when it is plugged in, and again after a restart.
# A control takes over a value only when it reaches it: nothing jumps.

# Some players to work with.
d1 >> play("x-o-")
b1 >> bass([0, 0, 3, 4], dur=1/2)
p1 >> pluck([0, 2, 4, 7], dur=1/4, amp=0.6, lpf=1200)

# Both mixers move the same strips: fader 1 of the nanoKONTROL2 and of the
# APC mini, and the first strip on screen, are one volume.
jcmix.strips(d1, b1, p1)

# On an APC mini the launcher's buttons are on the device: shift with the
# four right buttons below (▲ ▼ ◀ ▶) shows the next 8 columns or rows, shift
# with the first four chooses the mode, as printed on them: Volume (mixer),
# Pan (the mixer's faders on pan), Send (controls), Device (player).
# The pads launch in every mode; the faders follow it.

# Another controller as a device (faders, pads, a mode button)? Describe it
# in a device file, no code: the manual's page "Describe your own
# controller". Save it, and JamCoder takes it at once.

# A knob in your code: put the cursor on 1200 above, press Ctrl+L (or
# right-click the knob in Player, "learn") and move a knob on any device.
# JamCoder writes the knob there, with a range that fits lpf:
p1 >> pluck([0, 2, 4, 7], dur=1/4, amp=0.6, lpf=jcmidi.cc(16).hz(200, 8000))

# By hand: a knob means what you say where you use it: a frequency, a
# float, a whole number, an octave, one of a list. Its number: move it, and
# the settings page Devices shows "cc 74 = 64" beside its input.
l2 >> pluck([0, 2, 4, 7], dur=1/2, lpf=jcmidi.cc(74).hz(200, 8000), room=jcmidi.cc(71).f(0, 1))
l3 >> pluck([0, 2, 4, 7], dur=jcmidi.cc(76).choice([1, 1/2, 1/4]), oct=jcmidi.cc(77).oct(4, 6))

# Pads send notes, most of them on channel 10.
jcmidi.note(36, ch=10).press(lambda: d1.solo())        # when it is hit
jcmidi.note(36, ch=10).release(lambda: d1.solo(0))     # when it is let go: solo while held

# Ready-made: mute and unmute, start and stop, hit by hit.
jcmidi.note(38, ch=10).mute(b1)
jcmidi.note(39, ch=10).start(b1, bar=True)  # stops it, or starts it again at the next bar

# A button that sends CC works the same. toggle() keeps it on until it is
# pressed again.
l4 >> pluck([0, 2, 4, 7], dur=1/2, room=jcmidi.cc(20).toggle().f(0, 0.8))

# Two devices send the same number? Name the device (part of its name)
# and, if needed, the channel: jcmidi.cc(74, "MiniLab", ch=2).

# Devices steer each other's players. The keyboard's volume fader (CC 7)
# sets how loud the keyboard plays, full until you move it; here it sets
# how loud the pluck is instead (and no longer the keyboard) ...
jckey.own_volume = False
p1 >> pluck([0, 2, 4, 7], dur=1/4, amp=jckey.volume.amp())

# ... and any other knob of the keyboard by its CC number: the settings
# page Devices shows it beside the keyboard's input when you move it.
p1 >> pluck([0, 2, 4, 7], dur=1/4, lpf=jckey.cc(74).hz(400, 6000))

# Not sure what a control sends? For 30 seconds the console (F4) names it.
jcmidi.learn()

# Done. A pad keeps what you gave it until its line runs again.
jckey.own_volume = True
Clock.clear()
