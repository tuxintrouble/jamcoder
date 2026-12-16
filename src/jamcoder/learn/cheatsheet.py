# Cheat sheet
#
# Ctrl+Enter      run the card (lines between blank lines)
# Alt+Enter       run the line
# Ctrl+Alt+Enter  run the card at the next bar
# Ctrl+.          stop all       Ctrl+Shift+.  panic
# Ctrl+F10        start again what played before the last stop all or panic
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
# Alt+I           inspect pattern        F1    help for the word
# Ctrl+I          indent the lines       Ctrl+Shift+I  unindent
# F2              browser                F5    projection (Shift+F5 fullscreen)
# Ctrl+Alt+S      save scene             Ctrl+L  MIDI learn
# Ctrl+B          bookmark the line      F3 / Shift+F3  next / previous bookmark
# Alt+letter      open a menu (the underlined letter), then a letter for the entry
# Ctrl+F / Ctrl+H find / replace         Ctrl+G  find next (Shift: previous)
# F4 / Shift+F4   console / OSC stream
# F6 / F7 / F8    mixer / player / launcher under the editor (again: fold)
#                 also Ctrl+Alt+M / P / G, Ctrl+Alt+C controls, Ctrl+Alt+V fold
#                 Ctrl+Alt+B browser, K keyboard, J console, O looper, R recording
# Shift+F7        controls: parameters of any player, they stay put
#                 in code: jcmix.strips(d1, b1), jcpar.focus(b1), jclaunch.scene(2), jckey,
#                 jcctl.page(1, knobs=["b1.lpf"], faders=["b1.atk"])
# F9              keyboard on screen (show / hide): play with A S D F …, W E T …,
#                 ← → octave; Space there: record from the next bar, again: stop and paste
# Shift+F9        next synth for the keyboard    Ctrl+Shift+F9  previous
# Alt+F9          arpeggiator on / off           Alt+Shift+F9   the arpeggio as a player
# Shift+F12 recording window: sound or video
# Shift+F11       looper: opens it; again: record / stop (on the bar)
# Shift+F8        sample editor: cut and slice the loop(…) line at the cursor, or a file
# Ctrl+Alt+E      the editor for the player at the cursor: play("…") beat editor,
#                 notes piano roll, loop(…) sample editor
# Ctrl+Tab        next tab (Ctrl+Shift+Tab back)   Ctrl+1 … Ctrl+9  a tab directly

# Launcher (Alt+1 … Alt+0, the pads of an APC mini, the grid with F8)
# d1 >> play("x-o-")  # [1 groove green @2]   number, label, colour, row
# # [scene chorus]      the blocks below, up to the next one: one launcher row
# # [scene drop keep h1] launching it stops players without a block, but h1
# p9 >> pads([0])  # [-]                      this block not on the grid
# drums = Group(d1, d2)  # [strip]            one column for both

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

# Global
Clock.bpm = 120
Scale.default = Scale.minor
Root.default = 0
Clock.clear()
