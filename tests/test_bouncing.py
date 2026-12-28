from jamcoder import bouncing
from jamcoder.language import PlayerLine


def line(name, first, last=None):
    return PlayerLine(name, first, last or first, 0, len(name))


def test_the_players_of_a_line_a_selection_or_a_block():
    lines = [line("d1", 1), line("p1", 2, 4), line("d1", 6), line("b1", 8)]
    assert bouncing.players_in(lines, 1, 6) == ["d1", "p1"]
    assert bouncing.players_in(lines, 3, 3) == ["p1"]  # inside a statement of several lines
    assert bouncing.players_in(lines, 5, 5) == []


def test_names_and_how_the_file_plays():
    assert bouncing.clean_name(" loops/my beat.WAV ") == "my beat"
    assert bouncing.clean_name("a:b?") == "a_b_"
    assert bouncing.suggested_name(["d1", "p1"]) == "d1-p1"
    assert bouncing.suggested_name([]) == "bounce"
    assert bouncing.play_line("loops", "beat", 8) == 'loop("loops/beat", dur=8)'
    assert bouncing.play_line("x", "kick", 2) == 'play("x", spack=1)'
    assert bouncing.play_line("/tmp/s/", "beat", 4) == 'loop("/tmp/s/beat.wav", dur=4)'
    assert bouncing.play_line("", "beat", 4) == 'loop("beat", dur=4)'


def test_progress_counts_in_records_and_writes():
    assert bouncing.progress("waiting", 16, 8, 13) == (0.0, "starts in 3 beats")
    assert bouncing.progress("waiting", 16, 8, 15.2) == (0.0, "starts in 1 beat")
    assert bouncing.progress("waiting", 16, 8, 18) == (0.25, "recording 3/8 beats")
    assert bouncing.progress("waiting", 16, 8, 24.5) == (1.0, "writing the file…")
    assert bouncing.progress("done", 16, 8, 30) == (0.0, "")


def test_length_in_bars():
    assert bouncing.length_text(8, 4) == "2 bars"
    assert bouncing.length_text(4, 4) == "1 bar"
    assert bouncing.length_text(3, 4) == "3 beats"


def test_the_lines_that_start_the_players():
    code = "d1 >> play('x')\np1 >> pluck([0],\n    dur=1)\n\nd1 >> play('o')"
    lines = [line("d1", 1), line("p1", 2, 3), line("d1", 5)]
    assert bouncing.lines_of(lines, code, 1, 3) == {
        "d1": "d1 >> play('x')",
        "p1": "p1 >> pluck([0],\n    dur=1)",
    }
    assert bouncing.lines_of(lines, code, 1, 5)["d1"] == "d1 >> play('o')"  # the last one
