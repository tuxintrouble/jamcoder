// jc_fmsyn: JamCoder's six-operator FM synth in the manner of the DX7. Its
// voices come from DX7 cartridges (Presets > Import DX7 cartridges): they
// lie in a buffer on the server, a row of 140 numbers each (dx7.py), and
// `dxv` says which one plays: p1 >> jc_fmsyn([0, 2, 4], dxv=17), or by name,
// p1 >> jc_fmsyn:e_piano_1. The laws are the DX7's as Dexed's engine (msfa)
// has them: envelopes that move in decibels, attacks that slow down near
// the top, rate and level scaling by the note, the 32 algorithms, feedback,
// the pitch envelope and the LFO. Renardo has no note-off: a note's key is
// let go after `sus`.
//
// bright: the modulators louder or softer (in the DX7's level steps,
// -20 .. 20): a brighter or a duller sound. etime: the envelopes' times
// multiplied (0.5 twice as fast).
SynthDef.new(\jc_fmsyn, {
    |amp=1, sus=1, pan=0, freq=0, fmod=0, rate=0, bus=0, blur=1, beat_dur=1,
     dxv=0, dxbuf=1023, bright=0, etime=1|
    var algs, expdata, base, p, alg, note, gate, lfo, lfod, pitch, f0, lf0, sig, out, ncar;
    // per algorithm: who modulates whom ([from, to]), the carriers, the
    // operator with feedback (the loops of 4 and 6 as an operator's own)
    algs = [
        [[[6,5],[5,4],[4,3],[2,1]], [1,3], 6], [[[6,5],[5,4],[4,3],[2,1]], [1,3], 2],
        [[[3,2],[2,1],[6,5],[5,4]], [1,4], 6], [[[3,2],[2,1],[6,5],[5,4]], [1,4], 6],
        [[[2,1],[4,3],[6,5]], [1,3,5], 6], [[[2,1],[4,3],[6,5]], [1,3,5], 6],
        [[[2,1],[4,3],[5,3],[6,5]], [1,3], 6], [[[2,1],[4,3],[5,3],[6,5]], [1,3], 4],
        [[[2,1],[4,3],[5,3],[6,5]], [1,3], 2], [[[3,2],[2,1],[5,4],[6,4]], [1,4], 3],
        [[[3,2],[2,1],[5,4],[6,4]], [1,4], 6], [[[2,1],[4,3],[5,3],[6,3]], [1,3], 2],
        [[[2,1],[4,3],[5,3],[6,3]], [1,3], 6], [[[2,1],[4,3],[5,4],[6,4]], [1,3], 6],
        [[[2,1],[4,3],[5,4],[6,4]], [1,3], 2], [[[2,1],[3,1],[5,1],[4,3],[6,5]], [1], 6],
        [[[2,1],[3,1],[5,1],[4,3],[6,5]], [1], 2], [[[2,1],[3,1],[4,1],[5,4],[6,5]], [1], 3],
        [[[3,2],[2,1],[6,4],[6,5]], [1,4,5], 6], [[[3,1],[3,2],[5,4],[6,4]], [1,2,4], 3],
        [[[3,1],[3,2],[6,4],[6,5]], [1,2,4,5], 3], [[[2,1],[6,3],[6,4],[6,5]], [1,3,4,5], 6],
        [[[3,2],[6,4],[6,5]], [1,2,4,5], 6], [[[6,3],[6,4],[6,5]], [1,2,3,4,5], 6],
        [[[6,4],[6,5]], [1,2,3,4,5], 6], [[[3,2],[5,4],[6,4]], [1,2,4], 6],
        [[[3,2],[5,4],[6,4]], [1,2,4], 3], [[[2,1],[5,4],[4,3]], [1,3,6], 5],
        [[[4,3],[6,5]], [1,2,3,5], 6], [[[5,4],[4,3]], [1,2,3,6], 5],
        [[[6,5]], [1,2,3,4,5], 6], [[], [1,2,3,4,5,6], 6]
    ];
    expdata = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 14, 16, 19, 23, 27, 33, 39, 47, 56, 66, 80,
               94, 110, 126, 142, 158, 174, 190, 206, 222, 238, 250];
    sus = sus * blur;
    base = dxv.round * 140;
    p = { |i| Index.kr(dxbuf, base + i) };
    alg = p.(120);
    freq = In.kr(bus, 1) + fmod;
    note = freq.max(1).cpsmidi.round;
    gate = Trig1.kr(1, sus);
    lfo = Select.kr(p.(123), [
        LFTri.kr(p.(122)) * 0.5 + 0.5, LFSaw.kr(p.(122)) * -0.5 + 0.5,
        LFSaw.kr(p.(122)) * 0.5 + 0.5, LFPulse.kr(p.(122)),
        SinOsc.kr(p.(122)) * 0.5 + 0.5, LFNoise0.kr(p.(122)) * 0.5 + 0.5
    ]);
    lfod = EnvGen.kr(Env([0, 0, 1], [p.(124), p.(125)]));
    pitch = EnvGen.kr(Env([p.(133), p.(130), p.(131), p.(132), p.(133)],
        [p.(134), p.(135), p.(136), p.(137)].max(0.0005) * etime, releaseNode: 3), gate);
    pitch = pitch + (p.(126) * p.(128) * (lfo - 0.5) * lfod * (512 / 16777216));
    f0 = freq * (2 ** ((p.(129) / 12) + pitch));
    lf0 = f0.max(1).log2;
    sig = Array.newClear(7);
    out = 0;
    ncar = 0;
    (6..1).do { |k|
        var o = (k - 1) * 20, car, off, side, group, depth, curve, lin, ex, scale, ol,
            lvl, start, rs, times, curves, env, g, det, f, pm, fbop, isfb, fbamt, osc;
        car = Select.kr(alg, algs.collect { |a| a[1].includes(k).binaryValue });
        // level scaling by the note, around the break point
        off = note - p.(o + 10) - 17;
        side = off >= 0;
        group = Select.kr(side, [((1 - off) / 3).floor, ((off + 1) / 3).floor]).max(0);
        depth = Select.kr(side, [p.(o + 11), p.(o + 12)]);
        curve = Select.kr(side, [p.(o + 13), p.(o + 14)]);
        lin = (group * depth * 329 / 4096).floor;
        ex = (Select.kr(group.min(32), expdata) * depth * 329 / 32768).floor;
        scale = Select.kr((curve > 0.5) * (curve < 2.5), [lin, ex]) * ((curve > 1.5) * 2 - 1);
        ol = (((p.(o + 8) + scale).min(127) * 32) + (bright * 32 * (1 - car))).max(0);
        // the envelope, in the DX7's level units (256 an octave of amplitude)
        lvl = 4.collect { |i| (p.(o + i) + ol - 4256).max(16) };
        start = lvl[0].min(1716);
        rs = (p.(o + 9) * ((note / 3).floor - 7).clip(0, 31) / 8).floor;
        times = Array.newClear(4);
        curves = Array.newClear(4);
        4.do { |i|
            var from = [start, lvl[0], lvl[1], lvl[2]][i], to = lvl[i], q, inc, up, rise, fall;
            q = (p.(o + 4 + i) + rs).min(63);
            inc = (4 + (q % 4)) * (2 ** (2 + (q / 4).floor)) / 65536 * 44100;
            up = ((4352 - from.max(1716)) / (4352 - to)).max(1).log;
            rise = up * 256 / inc;
            fall = (from - to).max(0) / inc;
            times[i] = Select.kr(to > from, [fall, rise]).max(0.0005) * etime;
            curves[i] = Select.kr(to > from, [0, up.neg]);
        };
        env = EnvGen.kr(Env([start, lvl[0], lvl[1], lvl[2], lvl[3]], times, curves,
            releaseNode: 3), gate);
        env = env - (p.(127) / 127 * p.(o + 18) * lfo * lfod * 1024);
        g = 2 ** ((env / 256) - 14);
        det = p.(o + 17) * 0.0209 * (-0.396 * lf0).exp / 7 * lf0;
        f = Select.kr(p.(o + 15), [f0 * p.(o + 16), p.(o + 16) * (2 ** pitch)]) * (2 ** det);
        pm = 0;
        if(k < 6) {
            ((k + 1)..6).do { |j|
                var by = Select.kr(alg, algs.collect { |a| a[0].includesEqual([j, k]).binaryValue });
                pm = pm + (sig[j] * by);
            };
        };
        fbop = Select.kr(alg, algs.collect { |a| a[2] });
        isfb = (fbop - k).abs < 0.5;
        fbamt = pi * (2 ** (p.(121) - 7)) * (p.(121) > 0) * g;
        osc = if(k == 1, {
            SinOsc.ar(f, (pm * 2pi).mod(2pi))
        }, {
            Select.ar(isfb, [SinOsc.ar(f, (pm * 2pi).mod(2pi)), SinOscFB.ar(f, fbamt)])
        });
        sig[k] = osc * g;
        out = out + (sig[k] * car);
        ncar = ncar + car;
    };
    out = out * 0.2 / ncar.max(1).sqrt * amp;  // a carrier at full: about as loud as Renardo's synths
    out = Pan2.ar(out.clip2(1), pan);
    ReplaceOut.ar(bus, out)
}).add;
