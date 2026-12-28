# Cheat sheet
#
# Ctrl+Enter      run the card (lines between blank lines)
# Alt+Enter       run the line
# Ctrl+Alt+Enter  run the card at the next bar
# Ctrl+Shift+Enter run the whole tab   Ctrl+↓ / Ctrl+↑  next / previous card
# Alt+Shift+Enter run the card into the cue (headphones)
# Ctrl+Shift+H    the player: cue ↔ hall        Ctrl+Alt+.  stop the cued players
# Ctrl+.          stop all       Ctrl+Shift+.  panic
# Ctrl+Shift+F10 start again what played before the last stop all or panic
# Ctrl+Space      complete       Tab           template after  d1 >> synth
#                 the list also opens by itself at the first letter: Tab takes an item
# Ctrl+K          snippets       Ctrl+P        commands
# Ctrl+Alt+N      new snippet from the selection
# Alt+Up / Down   change the number (Shift: finer)
# Ctrl+E          on a parameter (lpf=800): a slider, drag it or ↑ ↓ (Shift: finer)
# Ctrl+M          mute player    Ctrl+Shift+M  solo player
# F10             stop / start the player of the line   Shift+F10  at the bar
# Ctrl+/ or Ctrl+#  comment the selected lines in or out; their players stop
# Ctrl+D          copy card      Alt+PgUp/PgDn older / newer version
# Ctrl+Shift+D / K  duplicate / delete lines   Ctrl+Shift+↑ ↓  move them
# Ctrl+J          arguments one per line / on one line
# Alt+G           go to line     Ctrl+Shift+O  go to a player
# Alt+I           inspect pattern        F1    help for the word
# Ctrl+I          indent the lines       Ctrl+Shift+I  unindent
# F2              browser                F5    projection (Shift+F5 fullscreen)
# Ctrl+Alt+S      save snapshot          Ctrl+L  MIDI learn
# Ctrl+B          bookmark the line      F3 / Shift+F3  next / previous bookmark
# Alt+letter      open a menu (the underlined letter), then a letter for the entry
# Ctrl+F / Ctrl+R find / replace         Ctrl+G  find next (Shift: previous)
# F4 / Shift+F4   console / OSC stream
# F6 / F7 / F8    mixer / player / launcher under the editor (again: fold)
#                 also Ctrl+Alt+M / P / G, Ctrl+Alt+C controls, Ctrl+Alt+V fold
# Ctrl+F8         sequence: the plan of the afters (Ctrl+Alt+A), Ctrl+Shift+F8 play / pause
#                 Ctrl+Alt+B browser, K keyboard, J console, O looper, R recording
# Shift+F6        next view    Shift+F7  controls: parameters of any player
#                 in code: jcmix.strips(d1, b1), jcpar.focus(b1), jclaunch.scene(2), jckey.synth(pluck),
#                 jcctl.page(1, knobs=["b1.lpf"], faders=["b1.atk"])
# F9              keyboard on screen (show / hide): play with A S D F …, W E T …,
#                 ← → octave; Space there: record from the next bar, again: stop and paste
# Shift+F9        next synth for the keyboard    Ctrl+Shift+F9  previous
# Alt+F9          arpeggiator on / off           Alt+Shift+F9   the arpeggio as a player
# F12             metronome on / off: a click on every beat, higher on the one
# Shift+F12       recording window: sound or video
# Shift+F11       looper: opens it; again: record / stop (on the bar)
# Shift+F8        sample editor: cut and slice the loop(…) line at the cursor, or a file
#                 also Ctrl+Alt+W (waveform)
# Ctrl+Alt+E      the editor for the player at the cursor: play("…") beat editor,
#                 notes piano roll, loop(…) sample editor
# Ctrl+Alt+D      beat editor    Ctrl+Alt+I  piano roll
# Ctrl+Alt+H      try synths on the line (Alt+↑ ↓ on the synth's name: the next one)
# Ctrl+Shift+P    a preset for the line (Ctrl+Shift+W: save one), Ctrl+Shift+U unused params out
# Ctrl+Shift+B    bounce the selection or the block into a sample
# Ctrl+Alt+F      circle of fifths: hear keys, choose one, see the degrees as notes
# Ctrl+Alt+U      visuals on / off: cards with what a player plays, where a comment asks:
#                 # [punchcard p1]   # [spectrum p1 16]   # [punchcard spectrum d1 b1]
#                 # [punchcard names p1]   # [keyboard p1]   # [level p1]   # [scope p1]
#                 # [level d1]       # [scope b1]       # [level drums]  (a Group)
# #! comment      keeps the line off the projection (F5)
# Ctrl+Tab        next tab (Ctrl+Shift+Tab back)   Ctrl+1 … Ctrl+9  a tab directly

# Launcher (Alt+1 … Alt+0, the pads of a grid controller, the grid with F8)
# d1 >> play("x-o-")  # [1 groove green @2]   number, label, colour, row
# # [scene chorus]      the blocks below, up to the next one: one launcher row
# # [scene drop keep h1] launching it stops players without a block, but h1
# p9 >> pads([0])  # [-]                      this block not on the grid
# drums = Group(d1, d2)  # [strip]            one column, one pad per scene

# Presets and macros (type, then Tab; : where a value goes lists them)
# p1 >> pluck:soft     a preset          d1 >> play:house   a drum pattern
# p1 >> pluck([0, :Am7 a chord           p1 >> pluck([0], :dub  effects
# p2 >> :p1            p1's call         p1 >> pluck([0]):rev4  .every(4, "reverse")
# lpf=:lin400-4000/16  a sweep           dur=:e3/8   3 hits over 8 steps
# lpf=:knob            move a knob       :harm2      a voice over the player above

# Players
p1 >> pluck([0, 2, 4], dur=1/2, oct=5, amp=0.8, sus=1, pan=0)
d1 >> play("x-o[--]", sample=0)
p1.stop()
p1.solo()
p1.solo(0)

# Patterns
notes = P[0, 2, 4] + [0, 1]       # calculate with patterns
chord = P[0, 2, 4] + (0, 2)       # tuples are chords
rhythm = PDur(3, 8)               # euclidean rhythm
random_notes = PRand([0, 2, 4])   # random choice
counting = PRange(8)              # 0 .. 7

# Time
chords = var([0, 3, 4], 4)        # steps every 4 beats
sweep = linvar([200, 4000], 16)   # glides over 16 beats

# JamCoder in Renardo
# l1 >> loop("foxdot", dur=4); once(l1)        a loop or sample one time
# after(times=4, scene="drop")   in a block: 4 runs, then the scene (player=d1: a block)
# after(bars=8, scene="drop")    the same, counted in bars
d1 >> play("x-o-", spack=1)       # sample pack 1: JamCoder's own
a1 >> audioin(dur=4, channel=1)   # an input of the audio interface
knob = jcmidi.cc(21).hz(200, 8000)  # a controller knob, then lpf=knob
# bounce(b1, p1, dur=4, filename="riff.wav")   record players as a sample
# midi_out(helm=0); m1 >> MidiOut([0, 2], channel=0)   a MIDI synth

# Global
Clock.bpm = 120
Scale.default = Scale.minor
Root.default = 0
Clock.clear()
