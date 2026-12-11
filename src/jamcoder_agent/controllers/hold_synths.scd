// Gate variants of Renardo's sustained synths, for keys that are held
// (live_play.py). The same sound as Renardo's own (renardo_lib's
// SynthDefManagement/sclang_code/scsynth/<name>.scd, 0.9.13), but the
// envelope stops at its sustain point while `gate` is 1 and goes on to its
// end once `gate` is 0 (a key let go). As in the originals, the note's group
// is freed by Renardo's makeSound when the bus falls silent.

SynthDef.new(\jamcoder_hold_pads, {
	|amp=1, sus=1, pan=0, freq=0, vib=0, fmod=0, rate=0, bus=0, atk=0.1, decay=0.5, rel=0.7, gate=1|
	var osc, env;
	freq = In.kr(bus, 1);
	freq = [freq, freq+fmod];
	amp = (amp * 2);
	freq = freq * [1, 1.01];
	osc = SinOsc.ar(Line.kr(freq * 4, freq, 0.01) + (Line.kr(10, (freq * 2), sus) * Pulse.ar(freq * rate, width: SinOsc.kr(0.225/sus))), mul:decay);
	env = EnvGen.ar(Env([0, atk, decay, 0], [atk, decay * sus, rel * sus], releaseNode: 2), gate);
	osc = RHPF.ar(osc, [Line.kr(400, 1000, sus), Line.kr(4000, 900, sus)], decay);
	osc = osc * env * amp * Line.ar(0.001, 1, sus * 0.05);
	osc = Mix(osc) * 0.5;
	osc = Pan2.ar(osc, pan);
	ReplaceOut.ar(bus, osc)
}).add;

SynthDef.new(\jamcoder_hold_keys, {
	|amp=1, sus=1, pan=0, freq=0, vib=0, fmod=0, rate=0, bus=0, cutoff=400, gate=1|
	var osc, env;
	freq = In.kr(bus, 1);
	freq = [freq, freq+fmod];
	freq = freq * [1, 1.005];
	amp = amp / 4;
	osc = SinOsc.ar(freq + (rate * 100) * XFade2.ar(LFPar.ar(freq * (1/2)), LFTri.ar(freq * 1)), phase: 0.2, mul: 0.8);
	osc = RHPF.ar(osc, 400, 3);
	env = EnvGen.ar(Env([0, 1, 0.9, 0.5, 0], [0.01, 0, 0.5 * sus, 1 * sus], releaseNode: 3), gate);
	osc = Mix(osc) * env * amp;
	osc = Pan2.ar(osc, pan);
	ReplaceOut.ar(bus, osc)
}).add;

SynthDef.new(\jamcoder_hold_saw, {
	|amp=1, sus=1, pan=0, freq=0, vib=0, fmod=0, rate=0, bus=0, blur=1, beat_dur=1, atk=0.01, decay=0.01, rel=0.01, peak=1, level=0.8, gate=1|
	var osc, env;
	sus = sus * blur;
	freq = In.kr(bus, 1);
	freq = [freq, freq+fmod];
	amp = (amp / 8);
	osc = Saw.ar(freq);
	osc = (osc * amp);
	env = EnvGen.ar(Env([0, 1, 0], [0.01, 0.05], 'lin', releaseNode: 1), gate);
	osc = (osc * env);
	osc = Mix(osc) * 0.5;
	osc = Pan2.ar(osc, pan);
	ReplaceOut.ar(bus, osc)
}).add;

SynthDef.new(\jamcoder_hold_bass, {
	|amp=1, sus=1, pan=0, freq=0, vib=0, fmod=0, rate=8, bus=0, blur=1, beat_dur=1, atk=0.01, decay=0.01, rel=0.01, peak=1, level=0.8, gate=1|
	var osc, env;
	sus = sus * blur;
	freq = In.kr(bus, 1);
	freq = [freq, freq+fmod];
	freq = (freq / 4);
	amp = (amp * 0.8);
	osc = ((LFTri.ar(freq, mul: amp) + VarSaw.ar(freq, width: (rate / 10), mul: amp)) + SinOscFB.ar(freq, mul: (amp / 2)));
	env = EnvGen.ar(Env([0, peak, level, 0], [atk, decay, max(rel, 0.05)], \sin, releaseNode: 2), gate);
	osc = (osc * env);
	osc = Mix(osc) * 0.5;
	osc = Pan2.ar(osc, pan);
	ReplaceOut.ar(bus, osc)
}).add;

SynthDef.new(\jamcoder_hold_ambi, {
	|amp=1, sus=1, pan=0, freq=0, vib=0, fmod=0, rate=0, bus=0, gate=1|
	var osc, env;
	freq = In.kr(bus, 1);
	freq = freq + fmod;
	freq = freq + ((XLine.kr(freq * rate, freq + LFNoise2.ar(4, mul:1), sus)) * SinOsc.ar(freq + LFNoise2.ar(4, mul:2)));
	osc = SinOsc.ar(freq + Rand(0.99, 1.01), phase: Rand(0, 2));
	env = EnvGen.ar(Env([0, 0.5 * amp, 0], [sus/4, sus/4], releaseNode: 1), gate);
	osc = osc * env * 0.2;
	osc = Pan2.ar(osc, pan);
	ReplaceOut.ar(bus, osc)
}).add;
