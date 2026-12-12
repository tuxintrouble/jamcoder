# 6 · MIDI controller
#
# For a nanoKONTROL2 (or any controller that sends the same messages).
# F6 shows it on the screen; without the hardware that panel does the same.
# The status line says "midi: ..." once a controller is connected.

# Switch the controller on. Nothing listens to MIDI before this card ran.
# JamCoder can also start it by itself: Settings > Settings > devices,
# role "nanoKONTROL2" (it then names nkp and nkf for you as well). In
# code, as here, you decide its options yourself.
from nanokontrol2 import NanoKontrol2
nk = NanoKontrol2(start_vol=0.7)
nkp, nkf = nk.knobs, nk.faders

# A player ...
d1 >> play("x-o-")

# ... on channel 1: the fader is its volume, the knob its panning,
# M mutes it, S stops and starts it now, R at the next bar.
nk[1].bind(d1)

# A second channel. The definition lets S and R start a player
# that has never run.
nk[2].bind(b1, bass([0, 3, 4], dur=1/2))

# CYCLE switches the knobs and faders from the mixer to free controls:
# nkp[1] is knob 1, nkf[1] fader 1. Say what a control means where you use it.
p1 >> pluck([0, 2, 4, 7], dur=1/2, lpf=nkp[1].hz(200, 8000), room=nkf[1].f(0, 1))

# More ways to read a control: whole numbers, octaves, one of a list.
p1 >> pluck([0, 2, 4, 7], dur=nkp[2].choice([1, 1/2, 1/4]), oct=nkp[3].oct(4, 6))

# Ctrl+L on a number or behind a bare lpf= , then move a control:
# the IDE writes the link for you.
p1 >> pluck([0, 2, 4, 7], dur=1/2, amp=0.8)

# What is bound and linked, in the console (F4).
nk.bindings()

# The transport buttons can run your own functions.
nk.on_button("stop", lambda: Clock.clear(), "stop all")

# Stop everything; the controller stays on until Renardo ends.
Clock.clear()
