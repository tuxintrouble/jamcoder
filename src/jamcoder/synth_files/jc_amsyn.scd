// jc_amsyn: JamCoder's two-oscillator analogue synth, built as amsynth is
// (Nick Dowell, GPL-2+; src/core/synth/VoiceBoard.cpp): two oscillators with
// sync and ring modulation, a 12/24 dB filter whose cutoff follows the note,
// an ADSR each for filter and volume, one LFO, crunch. amsynth's banks come
// in as presets (Presets > Import amsynth banks); its reverb is Renardo's
// room/mix. Renardo has no note-off: a note's key is let go after `sus`.
//
// Waves: 0 sine, 1 pulse, 2 saw (pw 1 saw, 0 triangle), 3 noise, 4 random.
// LFO waves: 0 sine, 1 square, 2 triangle, 3 noise, 4 random, 5 saw up,
// 6 saw down. ftype: 0 low, 1 high, 2 band pass, 3 notch, 4 off; fslope 0
// 12 dB, 1 24 dB. fcut: times the note (fkey 1) or middle C (fkey 0).
SynthDef.new(\jc_amsyn, {
    |amp=1, sus=1, pan=0, freq=0, vib=0, fmod=0, rate=0, bus=0, blur=1, beat_dur=1,
     o1wave=2, o1pw=1, o2wave=2, o2pw=1, o2oct=0, o2semi=0, o2det=0, osync=0,
     omix=0, oring=0, fcut=64, fres=0, fenv=0, ftype=0, fslope=1, fkey=1,
     aatk=0.0005, adec=0.0005, asus=1, arel=0.0005,
     fatk=0.0005, fdec=0.0005, fsus=1, frel=0.0005,
     lfohz=0, lfowave=0, lfopitch=0, lfoosc=0, lfofilt=0, lfoamp=0, crunch=0, mvol=0.4489|
    var gate, lfo, pm, f1, f2, wave, o1, o2, ph, width2, synced, sync, mix,
        fe, ae, cut, rq, one, two, out;
    sus = sus * blur;
    freq = In.kr(bus, 1) + fmod;
    gate = Trig1.kr(1, sus);
    lfo = Select.kr(lfowave, [
        SinOsc.kr(lfohz), LFPulse.kr(lfohz, 0, 0.5, 2, -1), LFTri.kr(lfohz),
        WhiteNoise.kr, LFNoise0.kr(lfohz), LFSaw.kr(lfohz), LFSaw.kr(lfohz, 0, -1)
    ]);
    pm = (lfopitch * (lfo + 1)) + 1 - lfopitch;
    f1 = freq * Select.kr(lfoosc > 1.5, [pm, 1]);
    f2 = freq * (o2det / 100).midiratio * (2 ** o2oct) * o2semi.midiratio;
    f2 = f2 * Select.kr((lfoosc > 0.5) * (lfoosc < 1.5), [pm, 1]);
    wave = { |f, shape, pw|
        Select.ar(shape, [
            SinOsc.ar(f), Pulse.ar(f, (1 + pw.min(0.9)) / 2), VarSaw.ar(f, 0, ((pw + 1) / 2).clip(0.001, 0.999)),
            WhiteNoise.ar, LFNoise0.ar(f)
        ])
    };
    o1 = wave.(f1, o1wave, o1pw);
    o2 = wave.(f2, o2wave, o2pw);
    // sync: osc 2 starts again with each period of osc 1 (as amsynth: only
    // from sine or saw, and for osc 2's sine, pulse and saw)
    ph = Phasor.ar(Impulse.ar(f1), f2 / SampleRate.ir, 0, 1);
    width2 = ((o2pw + 1) / 2).clip(0.001, 0.999);
    synced = Select.ar(o2wave.min(2), [
        sin(ph * 2pi),
        (ph < ((1 + o2pw.min(0.9)) / 2)) * 2 - 1,
        Select.ar(ph < (width2 / 2), [
            Select.ar(ph > (1 - (width2 / 2)), [(1 - (2 * ph)) / (1 - width2), (2 * ph - 2) / width2]),
            2 * ph / width2
        ])
    ]);
    sync = osync * ((o1wave < 0.5) + ((o1wave > 1.5) * (o1wave < 2.5))) * (o2wave < 2.5);
    o2 = Select.ar(sync, [o2, synced]);
    mix = (o1 * (1 - oring) * (1 - omix) / 2) + (o2 * (1 - oring) * (1 + omix) / 2) + (oring * o1 * o2);
    fe = EnvGen.kr(Env.adsr(fatk, fdec, fsus, frel, 1, \lin), gate);
    ae = EnvGen.ar(Env.adsr(aatk, adec, asus, arel, 1, \lin), gate);
    // amsynth's shortest step is 0.5 ms: from full level a click; 3 ms do not click
    ae = Lag.ar(ae, 0.003);
    cut = fcut * ((fkey * freq) + ((1 - fkey) * 261.626));
    cut = cut * (((lfo * 0.5 + 0.5) * lfofilt) + 1 - lfofilt);
    cut = cut + Select.kr(fenv > 0, [cut * fenv / 16 * fe, freq * fe * fenv]);
    cut = cut.clip(20, SampleRate.ir * 0.45);
    // RLPF is stable while cut * rq stays under half the sample rate: amsynth's
    // rq of 2 (no resonance) with a high cutoff would give NaN
    rq = (2 * (1 - fres)).max(0.05).min(SampleRate.ir * 0.4 / cut);
    one = Select.ar(ftype, [RLPF.ar(mix, cut, rq), RHPF.ar(mix, cut, rq), BPF.ar(mix, cut, rq), BRF.ar(mix, cut, rq), mix]);
    two = Select.ar(ftype, [RLPF.ar(one, cut, rq), RHPF.ar(one, cut, rq), BPF.ar(one, cut, rq), BRF.ar(one, cut, rq), one]);
    out = Select.ar(fslope, [one, two]);
    out = out * ae * (((lfo * 0.5 + 0.5) * lfoamp) + 1 - lfoamp);
    out = out.sign * (out.abs ** (1 - crunch).max(0.01));
    out = LeakDC.ar(out) * amp * mvol;
    out = Pan2.ar(out.tanh, pan);  // a high resonance rounded off, not cut
    ReplaceOut.ar(bus, out)
}).add;
