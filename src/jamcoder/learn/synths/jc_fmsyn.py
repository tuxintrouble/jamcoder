# jc_fmsyn · FM synth: the DX7's electric pianos, bells, basses
#
# What it is: six sines, the operators. Some you hear (carriers), the
# others shake their pitch (modulators), so fast that new overtones come
# out instead of vibrato. Who shakes whom is one of 32 algorithms; each
# operator has an envelope of its own. This is how Yamaha's DX7 works.
#
# All of that lies in a voice, 150 settings that nobody types into a line.
# So you choose a voice and shape it with a few parameters.
#
# Silent? The voices are downloaded once: Help > Check setup, DX7 sounds.
# Run the cards one by one (Ctrl+Enter).

# A voice is a preset: type  p1 >> jc_fmsyn:  and the list opens, with
# e_piano_1, brass_1, tub_bells, bass_1 ... In the line it becomes its
# number, dxv (which one it is depends on the voices you have).
p1 >> jc_fmsyn([0, 2, 4, 7], dur=1/2, dxv=10)

# The first 16 voices, four notes each: a quick way to find one.
p1 >> jc_fmsyn([0, 4, 7, 4], dur=1/2, dxv=PRange(0, 16).stutter(4))

# bright turns the modulators up or down: the sound gets brighter or duller,
# as a filter would do it, but from within. Good on a knob.
p1 >> jc_fmsyn([0, 2, 4, 7], dur=1/2, dxv=10, bright=linvar([-15, 10], 16))

# A pattern gives accents.
p1 >> jc_fmsyn([0, 2, 4, 7], dur=1/4, dxv=10, bright=P[8, -6, -2, -6])

# etime stretches all envelopes: 0.5 is twice as fast, 2 half as fast.
p1 >> jc_fmsyn([0, 2, 4, 7], dur=1/2, dxv=10, etime=[0.3, 1, 2])

# A note is let go after sus; what rings on then is the voice's release.
p1 >> jc_fmsyn([(0, 2, 4), (3, 5, 7)], dur=4, sus=3, dxv=3)

# It is the dearest of JamCoder's synths for the processor: with many notes
# at once, bounce the line into a sample (bounce(p1, dur=8)).

# dxbuf is where the voices lie on the server: leave it alone. Other
# voices: Code > Presets > Import DX7 folder... takes cartridges (.syx).
p1.stop()
