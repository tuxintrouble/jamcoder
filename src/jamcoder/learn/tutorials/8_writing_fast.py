# 8 · Writing fast: presets, macros, snippets
#
# A sound, a chord, effects or a whole player in a few letters. The comment
# over a card says what to type; Tab turns it into the card's line. Type it
# on an empty line to try, or just run the cards (Ctrl+Enter).

Clock.bpm = 120

# Presets: a sound by name, the : right after the synth.
#     p1 >> pluck:soft      then ( or Tab; after  pluck:  the list shows them
# pluck:soft
p1 >> pluck([0, 2, 4, 7], dur=1/2, amp=0.8, sus=2, lpf=1500, room=0.4, mix=0.3)

# Drum patterns are the presets of play: house, basic, rock, breaks, halftime.
#     d1 >> play:house      then Tab
d1 >> play("<x x x x >< - - - -><  *   * >")

# A sound you like: right click on its line > Save preset…, and it is
# pluck:yourname from then on. F2, tab synths, plays every preset.

# Effects for any synth: where an argument goes, : and a name.
#     b1 >> bass([0, 0, 3, 4], dur=1/2, amp=0.2, :dub      then Tab
# Also :space, :lofi, :dirt; :dry takes them off again.
b1 >> bass([0, 0, 3, 4], dur=1/2, amp=0.2, echo=0.5, echotime=0.75, room=0.6, mix=0.4, lpf=2500)

# Chords by name in a note list, in the line's scale: C, Am7, Fmaj7, G7 …
#     p2 >> pads([:C   Tab   , :F   Tab   , :G   Tab   , :Am7   Tab
p2 >> pads([(0, 2, 4), (3, 5, 7), (4, 6, 8), (5, 7, 9, 11)], dur=4, amp=0.5)

# Another player's call, to change: after  >>  a : and its name.
#     p3 >> :p1      then Tab, then  oct=6  at the end
p3 >> pluck([0, 2, 4, 7], dur=1/2, amp=0.8, sus=2, lpf=1500, room=0.4, mix=0.3, oct=6)

# A variation every few beats: right after the call's  )  type :rev4.
#     p1 >> pluck([0, 2, 4, 7], dur=1/2):rev4      then Tab
# Also :shuf, :rot, :mirror, :stut, :jump, each with its number of beats.
p1 >> pluck([0, 2, 4, 7], dur=1/2).every(4, "reverse")

# A second voice that follows the player above, two steps higher: on the
# line under it, :harm2 and Tab.
p4 >> pluck(p1.pitch) + 2

# Values: a sweep from 400 to 4000 over 16 beats, 3 hits spread over 8.
#     lpf=:lin400-4000/16      dur=:e3/8
p1 >> pluck([0, 2, 4, 7], dur=1/2, lpf=linvar([400, 4000], 16))
d2 >> play("o", dur=PDur(3, 8), amp=0.7)

# lpf=:knob with a controller: move a knob and it is written there.
# Typing : where a value goes lists every macro that fits; Code > Macros
# shows them all, "New macro…" makes your own (a small file).

# Notes: while you type a note list, a small stroke at each number shows
# how high the note sounds, chords one over the other. In P[0, 2, 4] + 2
# what plays lies over the notes typed, which turn pale.

# Snippets: Ctrl+K inserts one (drums, bassline, every, external synth …),
# Tab goes from value to value. Select lines and Ctrl+Alt+N: your own.

Clock.clear()
