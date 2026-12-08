from nanokontrol2 import NanoKontrol2
from renardo_lib.runtime import SynthDefs

# A small set to try JamCoder with: drums, bass, chords and a lead.
# It uses a Korg nanoKONTROL2 as mixer. Without the hardware the controller
# still works: `F6` shows it on screen, to be worked with the mouse.
nk = NanoKontrol2(start_vol=0.7, log="normal")
knobs, faders = nk.knobs, nk.faders

# Effects for everything, on faders 1 and 2 of parameter page 1
all_room = faders[1].f(0, 1, default=0.25)
all_phaser = faders[2].f(0, 1, default=0.0)

# ---- settings ---------------------------------------------------------------
Clock.bpm = 122
Scale.default = Scale.minor

# ---- material ---------------------------------------------------------------
melodies = [
    P[0, 2, 4, 7, 4, 2],
    P[0, 3, 4, 6, 4, 3, 0, -1],
    P[7, 6, 4, 2, 4, 0],
]

chords = [
    P[(0, 2, 4), (3, 5, 7), (4, 6, 8), (0, 2, 4)],
    P[(0, 2, 4, 6), (-2, 0, 2, 4), (3, 5, 7, 9), (4, 6, 8, 10)],
]

melody_index = 0


def next_melody(step: int = 1):
    """Switch the lead to the next melody of `melodies`."""
    global melody_index
    melody_index = (melody_index + step) % len(melodies)
    l1.degree = melodies[melody_index]
    print(f"melody {melody_index + 1}")


# ---- drums: channels 1 to 3 -------------------------------------------------
d1 >> play("x ", amp=nk[1].amp, pan=nk[1].pan, room=all_room, phaser=all_phaser)
nk[1].bind(d1)

d2 >> play("  o ", amp=nk[2].amp, pan=nk[2].pan, room=all_room, sample=2)
nk[2].bind(d2)

d3 >> play("--[--]-", amp=nk[3].amp, pan=nk[3].pan, room=all_room, phaser=all_phaser)
nk[3].bind(d3)

# ---- bass, chords and lead: channels 4 to 6 ---------------------------------
b1 >> bass(P[0, 0, 3, 4], dur=1/2, oct=4, lpf=900,
           amp=nk[4].amp, pan=nk[4].pan)
nk[4].bind(b1)

p1 >> pads(chords[0], dur=4, sus=4,
           amp=nk[5].amp, pan=nk[5].pan, room=all_room, phaser=all_phaser)
nk[5].bind(p1)

# The lead: knob 8 chooses the synth, knobs 1 to 4 shape it.
lead_synth = knobs[8].choice(["pluck", "saw", "bell", "sine", "pulse"])


def play_lead(name=None):
    synth = SynthDefs[name or lead_synth.value]
    l1 >> synth(
        melodies[melody_index],
        dur=1/4,
        amp=nk[6].amp,
        pan=nk[6].pan,
        lpf=knobs[1].hz(200, 8000, default=3500),
        lpr=knobs[2].f(1, 0.1, default=1),  # resonance: more to the right
        echo=knobs[3].f(0, 0.5, default=0),
        oct=knobs[4].oct(),
        room=all_room,
        phaser=all_phaser,
    )


lead_synth.on_change(play_lead)
play_lead()
nk[6].bind(l1)

# ---- lines to run one at a time ---------------------------------------------
# next_melody()
# p1.degree = chords[1]
# b1.lpf = linvar([400, 3000], 16)
# d1.stop()
# Clock.clear()                           # stop everything
