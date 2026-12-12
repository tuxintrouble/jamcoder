# 9 · Launching clips (APC mini)
#
# A grid of pads that starts your blocks like clips: every player has a
# column, its variations lie one below the other. Works with an Akai APC
# mini mk2, and without one: F6 shows it on screen, worked with the mouse.
# Run the cards one by one (Ctrl+Enter) and watch the grid.

# Switch it on. Without the device it is a copy on screen.
from apc_mini import ApcMini
apc = ApcMini()

# Every block with a player is a clip. Its column is the player,
# its row the how-manyth block of that player from the top.
d1 >> play("x-o-")

d1 >> play("x-o-[--]-o-")

# A second player, a second column. A pad starts its block at the next
# bar; the pad of what a player plays lights up, also after Ctrl+Enter here.
b1 >> bass([0, 0, 3, 4], dur=1/2)

b1 >> bass([0, 2, 3, 5], dur=1/4)

# A comment in brackets names the clip, colours it, or gives it a row:
# label, colour and @row, each one optional, in any order.
p1 >> pluck([0, 2, 4, 7], dur=1/4, amp=0.6)  # [arp blue]

p1 >> pluck([7, 4, 2, 0], dur=1/2, amp=0.6)  # [down purple @3]

# A block without players joins only when it is marked. It goes to the
# column "code" and runs at once, not at the bar.
Clock.bpm = 132  # [faster orange]

Clock.bpm = 120  # [slower]

# A sound for a moment: once() plays the player's next sound one time, then
# stops it. With now=True it does not wait for the bar: right for effects.
# The blocks share player s1, so they lie in one column, and a pad pressed
# again starts its sound over, as on a sampler (cut=False: they overlap).
s1 >> play("!", amp=0.8)  # [yeah red]
once(s1, now=True)

s1 >> play("#", amp=0.7)  # [crash yellow]
once(s1, now=True)

# The buttons on the right start a whole row together, at the bar: a scene.
# The buttons below the pads stop a column's player at the bar.
# Shift with a pad stops its player; shift with one of the first four
# buttons below mutes it. More than 8 players? Shift with the four right
# buttons below (printed ▲ ▼ ◀ ▶) shows the next 8 columns or rows.
# On screen: Shift+click, or the SHIFT button (it stays down until clicked again).

# Faders 1 to 8 are the volume of the column's player, fader 9 of all.
# Docked (View > Arrange) they stand right of the pads, in a window below.
apc = ApcMini(dock=True)

# Off the controller: a block with # [-], players with # [- p9] anywhere,
# everything between # [- begin] and # [- end].
p9 >> pluck([0], dur=4)  # [-]

# A hi-hat to go with the kick and snare: a column of its own for now.
d2 >> play(" * *", amp=0.6)

# A group as one column: d1 and d2 share it, its stop button and fader
# act on both.
drums = Group(d1, d2)  # [strip]

# Or say in code which column is what; the rest follows the text
# (ApcMini(auto=False): the rest stays empty). The same on every controller.
apc[3].bind(b1)

apc.strips(d1, b1, p1)

# Another pad controller works the same: a Novation Launchpad X or Mini MK3
# (experimental: not yet tried on a device) ...
from launchpad import LaunchpadX, LaunchpadMini
lp = LaunchpadMini()

# ... or your own: say which note each pad sends, the rest is done for you
# (more in the manual: "Your own pad controller").
from launch_grid import GridController

class MyPads(GridController):
    device, port = "my pads", "MyPads"
    columns, rows, tracks, scenes = 4, 4, 0, 0
    def pad(self, column, row):
        return ("note", 36 + (4 - row) * 4 + column - 1)

mp = MyPads()

# Everything off.
Clock.clear()
