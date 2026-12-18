from jamcoder import guest_guard


def test_renardo_code_passes():
    for code in (
        'd1 >> play("x-o-", sample=2)',
        "p1 >> pluck(P[0, 2, 4] + [0, 1], dur=1/2).every(4, 'reverse')",
        "Clock.bpm = 120\nScale.default = Scale.minor",
        "def up(n):\n    return [i * 2 for i in range(n)]\n\nb1 >> bass(up(4), dur=var([1, 2], 4))",
        'p1 >> pluck([0, 2], lpf=slider(800, 200, 2000, _id="s1"))',
        "for p in (p1, p2):\n    p.stop()",
        "this does not parse (",
    ):
        assert guest_guard.problem(code) is None, code


def test_what_reaches_the_computer_does_not():
    assert guest_guard.problem("import os") == ("import", 1)
    assert guest_guard.problem("x = 1\nfrom subprocess import run") == ("import", 2)
    assert guest_guard.problem("open('/etc/passwd').read()") == ("open", 1)
    assert guest_guard.problem("p1 >> pluck()\nos.system('ls')") == ("os", 2)
    assert guest_guard.problem("().__class__.__mro__")[0] in ("__class__", "__mro__")
    assert guest_guard.problem("getattr(p1, 'x')")[0] == "getattr"
    assert guest_guard.problem("eval('1')")[0] == "eval"
    assert guest_guard.problem("p1._Player__x")[0] == "_Player__x"
    assert guest_guard.problem("__builtins__")[0] == "__builtins__"
