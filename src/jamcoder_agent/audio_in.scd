// Live input without seams (audio_in.py). Renardo's own pair (scsynth/audioin
// and sceffects/makeSound, renardo_lib 0.9.13) gives each note a 10 ms fade
// and writes it with OffsetOut, which moves live input by up to 64 samples per
// note: back to back, the notes then dip by up to 5.5 dB where they meet.
// Here a note fades in and out over `fade` seconds and lasts `fade` past its
// end, so the next one crossfades in, and Out keeps it in step with the input.

SynthDef.new(\jamcoder_audioin, {
	|amp=1, sus=1, pan=0, freq=0, bus=0, blur=1, channel=1, fade=0.05|
	var osc, env;
	sus = sus * blur;
	osc = AudioIn.ar(channel);
	env = EnvGen.ar(Env([0, 1, 1, 0], [fade, max(sus - fade, 0), fade]), doneAction: 0);
	osc = Mix(osc * env * amp) * 0.5;
	osc = Pan2.ar(osc, pan);
	ReplaceOut.ar(bus, osc)
}).add;

SynthDef.new(\jamcoder_makesound_live, {
	|bus=0, sus=1, out=0|
	var osc, on;
	osc = In.ar(bus, 2);
	osc = EnvGen.ar(Env([1, 1, 0], [sus * 8, 0.1]), doneAction: 14) * osc;
	on = EnvGen.ar(Env([1, 1, 0], [sus + 0.1, 0]));  // no silence test while the note runs
	DetectSilence.ar(osc.abs + on, amp: 0.0001, time: 0.1, doneAction: 14);
	Out.ar(out, osc)  // out: the hall's 0, or the cue's (cue.py)
}).add;
