# Call and response
#
# Two melodies take turns, eight beats each.

Clock.bpm = 100
Scale.default = Scale.minor
Root.default = 0

d1 >> play("x-o-", amp=0.8)

p1 >> pluck([0, 2, 4, 2, 0, -1, 0, 0], dur=1/2, amp=var([0.7, 0], 8))

p2 >> pluck([4, 4, 5, 4, 2, 4, 0, 0], dur=1/2, oct=6, amp=var([0, 0.6], 8))

b1 >> bass(var([0, 3], 8), dur=PDur(3, 8), amp=0.7)

Clock.clear()
