# 15 · Playing the set: pre-listen, run, record, project
#
# Headphones on a second output of the sound card (Tools > Settings, page
# Audio, cue output) let you try a player before the hall hears it.
# Run the cards one by one (Ctrl+Enter).

Clock.bpm = 120
d1 >> play("x-o-")
b1 >> bass([0, 0, 3, 4], dur=1/2)

# Alt+Shift+Enter runs a card into the cue: only the headphones hear it.
# The margin shows its dot blue.
p1 >> pluck([0, 2, 4, 7], dur=1/4, amp=0.6)

# Sounds right? Ctrl+Shift+H on its line puts it into the hall, again
# back into the cue. Ctrl+Alt+. stops every cued player. The browser (F2)
# has a cue switch too: every preview then plays in the headphones.

# Ctrl+Shift+Enter runs the whole tab: the set from the top.
# Ctrl+↓ and Ctrl+↑ go from card to card, Ctrl+Shift+O to a player.

# After Ctrl+. or panic, Ctrl+F10 starts again what played, at the bar.

# A comment that starts with #! keeps the line off the projection (F5,
# Shift+F5 full screen): notes to yourself.
p2 >> pads([0, 4], dur=4, amp=0.4)  #! fade in later

# Shift+F12 (File > Recording) records the sound, or a video of the
# screen with it.

# Your own sound, live: input 1 of the audio interface as a player, with
# effects like any other. Use headphones with a microphone.
a1 >> audioin(dur=4, channel=1, amp=0.8, room=0.3)

# Shift+F11 (Tools > Looper) records the input in step, from the next bar,
# and plays the take back as a loop.

Clock.clear()
