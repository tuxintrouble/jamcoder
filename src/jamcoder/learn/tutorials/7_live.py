# 7 · Playing live
#
# The gutter shows every player: S stops or starts it, B stops or starts
# it at the next bar, M mutes it.

d1 >> play("x-o-")
b1 >> bass([0, 0, 3, 4], dur=1/2)
p1 >> pluck([0, 2, 4, 7], dur=1/4, amp=0.5)

# Ctrl+Alt+Enter runs a card at the next bar, so changes land on the one.
b1 >> bass([0, 0, 5, 4], dur=1/2)

# Ctrl+E on a value (put the cursor on 0.5) opens a slider: drag it, or
# ↑ ↓, and the player follows while it plays.
p1 >> pluck([0, 2, 4, 7], dur=1/4, amp=0.5)

# Ctrl+D copies a card below itself, as the start of a variation.
# Alt+PgUp / Alt+PgDn go back and forth between the versions you ran.
# Ctrl+Alt+S keeps the whole text as a scene (File > Scenes… brings it back).
# Ctrl+B bookmarks a line, F3 jumps from bookmark to bookmark.

# Solo one player, then let the others back in.
b1.solo()

b1.solo(0)

# Ctrl+Shift+Enter runs the whole tab. Ctrl+. stops all players,
# Ctrl+Shift+. is the panic key: it also silences notes that hang.
# Ctrl+F10 starts again what played before. Pre-listening in headphones,
# recording and the projection: lesson 15.
Clock.clear()
