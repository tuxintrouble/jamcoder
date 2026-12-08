# nanokontrol: MIDI controller on (nanoKONTROL2), knobs and faders
from nanokontrol2 import NanoKontrol2

nk = NanoKontrol2(start_vol=${1:0.7})
nkp, nkf = nk.knobs, nk.faders$0
