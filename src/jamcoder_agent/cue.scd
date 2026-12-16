// Cueing (cue.py): what is cued goes to the cue output (channels `out`,
// `out` + 1; 3/4 by default), not to the hall's 1/2.
//
// jamcoder_makesound_cue: Renardo's makeSound (sceffects/makeSound.scd,
// renardo_lib 0.9.13) with the output as an argument.
// jamcoder_cue_out: the cue pair's volume and a limiter, at the tail of the
// root (Renardo's StageLimiter guards 1/2 only).
// makeSound: Renardo's own, loaded again in its place with Sanitize. A synth
// that puts out NaN or inf (noquarter divides by an envelope that starts at
// 0) would make the sum of every note on 1/2 NaN; StageLimiter then puts out
// silence until that note ends (sus * 8). Cleaned here, the note alone is
// silent, and DetectSilence lets it go at once.

SynthDef.new(\makeSound, {
	|bus, sus|
	var osc;
	osc = Sanitize.ar(In.ar(bus, 2));
	osc = EnvGen.ar(Env([1, 1, 0], [sus * 8, 0.1]), doneAction: 14) * osc;
	DetectSilence.ar(osc, amp: 0.0001, time: 0.1, doneAction: 14);
	OffsetOut.ar(0, osc[0]);
	OffsetOut.ar(1, osc[1]);
}).add;

SynthDef.new(\jamcoder_makesound_cue, {
	|bus=0, sus=1, out=2|
	var osc;
	osc = Sanitize.ar(In.ar(bus, 2));
	osc = EnvGen.ar(Env([1, 1, 0], [sus * 8, 0.1]), doneAction: 14) * osc;
	DetectSilence.ar(osc, amp: 0.0001, time: 0.1, doneAction: 14);
	OffsetOut.ar(out, osc)
}).add;

SynthDef.new(\jamcoder_cue_out, {
	|out=2, amp=1|
	var sig = In.ar(out, 2) * Lag.kr(amp, 0.05);
	ReplaceOut.ar(out, Limiter.ar(sig, 0.95, 0.01))
}).add;
