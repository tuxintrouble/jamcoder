# 13 · Playing live
#
# What helps on stage: change on the beat, try in the headphones, stop and
# start, come back from a mistake, record and project.
# Run the cards one by one (Ctrl+Enter).

Clock.bpm = 120
d1 >> play("x-o-")
b1 >> bass([0, 0, 3, 4], dur=1/2, amp=0.2)
p1 >> pluck([0, 2, 4, 7], dur=1/4, amp=0.5)

# --- Change ------------------------------------------------------------------

# Ctrl+Alt+Enter runs a card at the next bar, so changes land on the one.
b1 >> bass([0, 0, 5, 4], dur=1/2, amp=0.2)

# Ctrl+E on a value (put the cursor on 0.5) opens a slider: drag it, or
# ↑ ↓, and the player follows while it plays.
p1 >> pluck([0, 2, 4, 7], dur=1/4, amp=0.5)

# Ctrl+D copies a card below itself, as the start of a variation.
# Ctrl+↓ and Ctrl+↑ go from card to card, Ctrl+Shift+O to a player.
# Ctrl+B bookmarks a line, F3 jumps from bookmark to bookmark.

# Solo one player, then let the others back in.
b1.solo()

b1.solo(0)

# --- Try it first ------------------------------------------------------------

# With headphones on a second output of the sound card (Tools > Settings,
# page Audio, cue output), Alt+Shift+Enter runs a card into the cue: only
# you hear it. The margin shows its dot blue.
p2 >> pads([0, 4], dur=4, amp=0.4)

# Sounds right? Ctrl+Shift+H on its line puts it into the hall, again
# back into the cue. Ctrl+Alt+. stops every cued player. The browser (F2)
# has a cue switch too: every preview then plays in the headphones.

# --- Stop, start, go back ----------------------------------------------------

# Ctrl+. stops all players, Ctrl+Shift+F10 starts again what played, at the bar.
# Ctrl+Shift+. is the panic key: it also silences notes that hang.
# Ctrl+Shift+Enter runs the whole tab: the set from the top.

# Alt+PgUp / Alt+PgDn go back and forth between the versions you ran.
# Ctrl+Alt+S keeps the whole text as a snapshot (File > Snapshots… brings it back).

# --- Show and record ---------------------------------------------------------

# F5 opens the projection for the audience, Shift+F5 full screen. A comment
# that starts with #! keeps its line off it: notes to yourself.
p2 >> pads([0, 4], dur=4, amp=0.4)  #! fade in later

# Shift+F12 (Tools > Recording) records the sound, or a video of the
# screen with it.

# --- Your own sound ----------------------------------------------------------

# Input 1 of the audio interface as a player, with effects like any other.
# Use headphones with a microphone.
a1 >> audioin(dur=4, channel=1, amp=0.8, room=0.3)

# Shift+F11 (Tools > Looper) records the input in step, from the next bar,
# and plays the take back as a loop.

Clock.clear()
