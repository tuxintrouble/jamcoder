# 8 · Your own controller
#
# Any MIDI controller with knobs, faders, buttons or pads. Two ways:
# - It should work the mixer, the player view or the launcher, as the
#   nanoKONTROL2 and the APC mini do: describe it in a device file, no code
#   (the manual's page "Describe your own controller", step by step).
# - You want its knobs in your code: that is this lesson. You say which
#   number each control sends, and its controls work like knobs learned
#   with Ctrl+L. The log (F4) says what happens.

# Plug the device in and name it: part of its port's name is enough.
# Tools > Settings > devices lists the MIDI inputs there are.
mc = Controller("MiniLab")

# Which numbers does it send? Run this, then move a knob, press a pad:
# the log names each one ("cc 74 (channel 1)", "note 36 (channel 10)").
mc.learn()

# Knobs and faders send CC numbers. Give them in the order of the device;
# knobs[1] is then the first one.
knobs = mc.knobs([74, 71, 76, 77])

# Or let JamCoder learn them: move 4 knobs one after the other.
# The log shows the line to keep in your set.
mc.learn("knobs", 4)

# A knob means what you say where you use it, as with the nanoKONTROL2.
l1 >> pluck([0, 2, 4, 7], dur=1/2, lpf=knobs[1].hz(200, 8000), room=knobs[2].f(0, 1))

# Whole numbers, octaves, one of a list.
l1 >> pluck([0, 2, 4, 7], dur=knobs[3].choice([1, 1/2, 1/4]), oct=knobs[4].oct(4, 6))

# Pads and keys send notes. Most pads send on channel 10.
hits = mc.pads(range(36, 40), channel=10)

# A pad can do something when it is hit ...
d1 >> play("x-o-")

hits[1].press(lambda: d1.stop())
hits[2].press(lambda: d1 >> play("x-o-"))

# ... or mute a player and bring it back, hit by hit.
b1 >> bass([0, 0, 3, 4], dur=1/2)
hits[3].mute(b1)

# Buttons that send CC work the same; toggle=True keeps them on until pressed again.
buttons = mc.buttons([20, 21], toggle=True)

# Keep what you made as a profile. Next time Controller(profile="my minilab"),
# or just Controller(): it finds the device that has a profile.
mc.save("my minilab")

# The profiles there are (yours are in JamCoder/controllers in your music folder).
print(mc.profiles())

# Stop everything; the controller stays on until Renardo ends.
Clock.clear()
