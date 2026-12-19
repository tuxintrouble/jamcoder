# Style: Ambient
#
# No beat, long notes, a lot of room. The voices have different lengths, so
# they meet anew each time. Change one thing every few minutes, or nothing.
#
# Run the card below with Ctrl+Enter: tempo and key. F8 shows the
# launcher: start the scenes from the top with the ▶ at the right of a row.

Clock.bpm = 60
Scale.default = Scale.lydian
Root.default = "D"


# [scene dawn]
p1 >> ambi([(0, 2, 4), (-2, 0, 4), (1, 3, 5)], pan=(-0.5, 0, 0.5), dur=12, oct=4, amp=1,
           room=0.9, mix=0.6)  # [warm pad]

b1 >> swell([0, -2], dur=24, oct=4, amp=1, lpf=400, room=0.6, mix=0.3)  # [ground]


# [scene stars keep p1 b1]
l1 >> bell(PRand([0, 2, 4, 6, 7, 9]), dur=PRand([3, 5, 8]), oct=6, amp=0.45, echo=1.5, room=0.9,
           mix=0.6, pan=sinvar([-0.8, 0.8], 21))  # [bells]

n1 >> shore([0], dur=16, amp=0.8)  # [shore]


# [scene river keep b1 n1]
p1 >> space([(0, 2, 4, 6), (-2, 0, 2, 4)], dur=16, amp=0.5, room=0.9, mix=0.6)  # [high pad]

l1 >> rhpiano(PWalk(7, 2)[:32], dur=[2, 1, 3, 2, 4], amp=0.9, echo=1.5, room=0.9, mix=0.5)  # [piano]

l2 >> klank([7, 4, 9], dur=[7, 5, 9], amp=1.2, room=0.9, mix=0.6)  # [glass]


# [scene night keep b1]
p1 >> ambi([(0, 4), (-1, 4)], dur=16, oct=4, amp=0.9, room=0.9, mix=0.6)  # [last light]

# Fade out: everything gets quiet over 30 seconds.
Master().fadeout(30)

# Everything off.
Clock.clear()
