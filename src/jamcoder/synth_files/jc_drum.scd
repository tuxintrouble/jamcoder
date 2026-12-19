// jc_drum: JamCoder's drum synth: kicks, snares, hi-hats, cymbals, claps,
// toms and cowbells from four simple parts, each with a decay of its own:
//
// body:  a sine that falls from `punch` octaves above to its pitch within
//        `pdec` seconds, stays loud for `hold` and dies away in `bdec`;
//        `fm` bends it with a second sine at `fmr` times its pitch
// metal: six squares, as the TR-808's hi-hats and cymbals have them
// hiss:  noise. Metal and hiss share `hdec` and the filter at `hcut`
//        (hband 0 high pass, 1 band pass); `claps` strokes come before
// click: a tick of noise at the start
//
// hard drives it all into distortion, tail makes every decay longer or
// shorter. The decays are the time to silence (-60 dB), in seconds.
//
// Pitch: `tone` in Hertz, whatever the note (key=0). With key=1 the notes
// play it, moved by octaves so that middle C is the C nearest to `tone`: a
// kick stays a kick and is in tune with the bass. `tune` adds semitones.
SynthDef.new(\jc_drum, {
    |amp=1, sus=1, pan=0, freq=0, fmod=0, rate=0, bus=0, blur=1, beat_dur=1,
     tone=50, key=0, tune=0, punch=3, pdec=0.06, body=1, hold=0.03, bdec=0.4, fm=0, fmr=1.5,
     metal=0, hiss=0, hdec=0.1, hcut=6000, hband=0, claps=0, click=0.2, hard=0, tail=1|
    var t, fall, note, f, long, benv, sig, squares, gap, stroke, last, henv, high, cut, drive, out;
    fall = { |time, seconds| (time.max(0) * -6.9 / seconds.max(0.001)).exp };
    long = tail.max(0.01);
    t = Sweep.ar(0, 1);
    // pitch: the octaves that bring middle C nearest to `tone`
    note = (In.kr(bus, 1) + fmod).max(1) * (2 ** (tone.max(1) / 261.626).log2.round);
    f = Select.kr(key > 0.5, [tone, note]) * tune.midiratio;
    // body
    benv = fall.(t - hold, bdec * long);
    sig = (f * (2 ** (punch * fall.(t, pdec)))).clip(10, 18000);
    sig = SinOsc.ar(sig, (SinOsc.ar((sig * fmr).clip(1, 18000)) * fm * benv).mod(2pi));
    sig = sig * benv * body;
    // metal and hiss
    squares = Pulse.ar((f * [1, 1.483, 1.8, 2.546, 2.63, 3.897]).clip(10, 18000)).sum / 6;
    gap = 0.011;  // seconds between the strokes of a clap
    stroke = (t / gap).floor;
    last = claps.round.max(0);
    henv = Select.ar(stroke < last, [
        fall.(t - (last * gap), hdec * long),
        fall.(t - (stroke * gap), gap * 1.5)
    ]) * (t / 0.0005).min(1);
    cut = hcut.clip(40, SampleRate.ir * 0.42);
    high = (squares * metal * 8) + (WhiteNoise.ar * hiss);
    high = Select.ar(hband > 0.5, [
        LPF.ar(HPF.ar(HPF.ar(high, cut), cut), 9000),
        // a narrow band of noise is quiet: up to about the same loudness
        BPF.ar(high, cut, 0.7) * (SampleRate.ir / 2 / cut).sqrt.min(10)
    ]) * henv;
    out = sig + high + (HPF.ar(WhiteNoise.ar, 1500) * click * fall.(t, 0.012));
    drive = 0.01 + (hard.max(0).squared * 40);
    out = (out * drive).tanh / drive.tanh;
    out = (LeakDC.ar(out) * 0.7).tanh * amp;
    out = Pan2.ar(out, pan);
    ReplaceOut.ar(bus, out)
}).add;
