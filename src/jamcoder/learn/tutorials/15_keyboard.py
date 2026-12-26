# 15 · Keyboard: play live and record
#
# Notes from keys sound at once, not 0.25 s later like a pattern: Renardo plans
# patterns ahead, a key cannot wait. No keyboard at hand? F9 opens one on the
# screen: A S D F … are white keys, W E T … black ones, ← → the octave.
# The status line says "keys: pluck" and the name of the keyboard that plays.

# Switch the keyboard on with a sound. A MIDI keyboard is found by itself
# (another one: Tools > Settings, page Devices, set it to "keyboard"). Play a few notes now.
jckey.synth(pluck, amp=0.8)

# Another sound, as with >> : what you leave out comes back to its default.
# While you play: Shift+F9 takes the next synth, Ctrl+Shift+F9 the one before.
jckey.synth(keys, sus=2, room=0.4)

# Change single parameters and keep the others. Values that move over time
# work as in a pattern: here the filter opens over 8 beats.
jckey.set(lpf=linvar([400, 4000], 8))

# An octave up: play a few notes ...
jckey.transpose = 12

# ... and back.
jckey.transpose = 0

# How hard you strike counts fully (1); with 0 every note is equally loud.
jckey.velocity = 0.5

# How long Python takes per note (the sound card adds its own buffer).
jckey.stats()

# The keyboard's volume fader sets how loud it plays. Its fader and knobs
# can steer the players instead: lesson "Controllers".

# Record. Start a beat, then press Space in the keyboard window (F9)
# or the record button of a fader box: a click counts in up to the next bar.
# Play, then Space or the button again: your take is pasted below the cursor as
# k1 >> keys([...], dur=[...], ...), in the sound you played. Ctrl+Enter loops it.
# Grid: 1/4 puts the notes on sixteenths, "off" keeps your timing (to 1/48 beat).
d1 >> play("x-o-")

# A take is an ordinary player: mute it, solo it, bind it to a fader,
# change the notes or the durations by hand. This one was played in:
k1 >> keys([0, 2, (0, 4), 4], dur=[1, 1, 1/2, 3/2], amp=[0.8, 0.7, 1, 0.8], scale=Scale.major)

# Arpeggiator: Alt+F9 (or "arp" in the keyboard window). Hold a chord: its
# notes play one after another, in step. A row above the keys sets the
# pattern, the step (1/16 …), octaves, gate, swing and latch. Alt+Shift+F9
# (→ code) turns what you hold into a player that takes over at the next bar:
jckey.arp.set(on=True, pattern="up-down", rate="1/8", octaves=2)

# A riff as the pattern: disco, alberti, ballad, tresillo, pedal, zigzag, trance, acid
jckey.arp.set(pattern="trance", rate="1/16", octaves=1)

# Back to plain keys:
jckey.arp.on = False

# Done: the keyboard lets go of its port, the players stop.
jckey.close()
Clock.clear()
