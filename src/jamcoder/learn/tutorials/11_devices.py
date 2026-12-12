# 11 · Several devices at once
#
# A nanoKONTROL2 to mix, an APC mini to launch, a keyboard to play: they all
# run together. No device at hand? Each one is a copy on screen (F6).
# Run the cards one by one (Ctrl+Enter).
#
# Without any code: Settings > Settings > devices gives every MIDI input a
# role (keyboard, nanoKONTROL2, APC mini …); JamCoder then starts it when it
# is plugged in (JamCoder names them kb, nkp, nkf, apf for MIDI learn).
# This lesson makes them in code, which you need for bind or strips; a
# device made in code takes the place of one JamCoder started.

# Some players to work with.
d1 >> play("x-o-")
d2 >> play(" * *", amp=0.6)
b1 >> bass([0, 0, 3, 4], dur=1/2)
p1 >> pluck([0, 2, 4, 7], dur=1/4, amp=0.6)

# Two controllers. F6 shows both: the nanoKONTROL2 below the editor, the
# APC mini in a window of its own. What you click goes to its device.
from nanokontrol2 import NanoKontrol2
from apc_mini import ApcMini
nk = NanoKontrol2(start_vol=0.8)
nkp, nkf = nk.knobs, nk.faders
apc = ApcMini()

# Each device has its own strips. The nanoKONTROL2 mixes the drums and
# the bass, the APC mini's first column launches the pluck.
nk.strips(d1, d2, b1)
apc[1].bind(p1)

# The APC mini docked as well: both share the panel below, a tab each.
# A click on a tab shows its device; View > Arrange acts on the device
# shown. Ctrl+L listens on every device: the one you move is learned.
apc = ApcMini(dock=True)
apc[1].bind(p1)

# A keyboard on top. The status line says "midi: 2 devices" (or more)
# while more than one is connected.
from live_play import LivePlay
kb = LivePlay(pluck, amp=0.8)

# Devices can steer each other's players: the keyboard's volume fader
# sets how loud the pluck is (and no longer the keyboard), a knob of the
# nanoKONTROL2 its filter. Its knobs are free in parameter mode: press
# CYCLE (on the device or in its panel) first.
kb.own_volume = False
p1 >> pluck([0, 2, 4, 7], dur=1/4, amp=kb.volume.amp(), lpf=nkp[1].hz(400, 6000))

# One device mixes, the other plays effects: the APC mini's faders set
# the volumes, the nanoKONTROL2 has no mixer, every knob and fader of it
# is free (in the settings: the role "nanoKONTROL2 (no mixer)").
nk = NanoKontrol2(mixer=False)
nkp, nkf = nk.knobs, nk.faders
apc.strips(d1, b1, p1)
b1 >> bass([0, 0, 3, 4], dur=1/2, lpf=nkf[1].hz(200, 4000), room=nkp[1].f(0, 1))

# Done: every device lets go of its port, the players stop.
kb.close()
apc.close()
nk.close()
Clock.clear()
