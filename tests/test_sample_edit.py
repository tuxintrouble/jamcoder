"""The sample editor's logic: a loop statement read, cut, written back."""

import struct
import wave

import pytest

from jamcoder import audio_file
from jamcoder import sample_edit as se

SET = """b1 >> bass([0])

l1 >> loop("rec/take1",
           dur=16, amp=0.8)

l2 >> loop("rec/täke2", [0, 2, 1, 3], dur=1, tempo=120)
l3 >> loop("x", [0.5, 0.5], dur=[1, rest(1)], tempo=90)
"""


def test_a_loop_statement_is_found_with_its_arguments():
    assert se.find(SET, 1) is None  # bass
    assert se.find(SET, 2) is None  # blank
    call = se.find(SET, 4)
    assert (call.player, call.name, call.line, call.end_line) == ("l1", "rec/take1", 3, 4)
    assert call.pos is None and call.keywords["dur"].value == 16
    assert call.name_end == (3, 22) and call.close == (4, 26)
    umlaut = se.find(SET, 6)
    assert umlaut.pos.value == [0, 2, 1, 3]
    assert (umlaut.pos.start, umlaut.pos.end) == (24, 36)  # characters, not UTF-8 bytes
    assert se.find(SET, 7).keywords["dur"].value == [1, None]


def test_the_cut_a_statement_plays():
    plain = se.cut_of(se.find(SET, 3), seconds=8.0, bpm=120)
    assert plain == se.Cut(beats=16.0, tempo=120.0, start=0.0, length=16.0)  # dur: 16 beats in 8 s
    sliced = se.cut_of(se.find(SET, 6), seconds=2.0, bpm=100)
    assert (sliced.beats, sliced.slices, sliced.order, sliced.slice_beats) == (
        4.0,
        4,
        (0, 2, 1, 3),
        1,
    )
    gap = se.cut_of(se.find(SET, 7), seconds=4.0)
    assert (gap.start, gap.slices, gap.order) == (0.5, 2, (0, None))
    whole = se.cut_of(None, seconds=3.0, bpm=125)
    assert whole.tempo == 120.0 and whole.length == 6.0  # 6 beats in 3 s, nearest 125


def test_a_tempo_is_guessed_from_dur_or_the_clock():
    assert se.guess_tempo(8.0, 16) == 120.0
    assert se.guess_tempo(8.0, 1) == 120.0  # 7.5 bpm from dur=1: no, from the clock
    assert se.guess_tempo(2.0, None, 90) == 90.0
    assert se.guess_tempo(2.1, None, 120) == 114.29


def test_a_cut_is_written_into_the_statement_and_nothing_else():
    call = se.find(SET, 3)
    cut = se.cut_of(call, 8.0).moved(start=2, end=6)
    first, last, new = se.write(SET, call, cut)
    assert (first, last) == (3, 4)
    assert new == 'l1 >> loop("rec/take1", 2,\n           dur=4, amp=0.8, tempo=120)'
    sliced = cut.sliced(4)
    sliced = se.Cut(**{**sliced.__dict__, "order": (3, None, 1, 0)})
    _, _, new = se.write(SET, call, sliced)
    assert new == (
        'l1 >> loop("rec/take1", [5, 2, 3, 2],\n'
        "           dur=[1, rest(1), 1, 1], amp=0.8, tempo=120)"
    )
    call = se.find(SET, 6)
    back = se.cut_of(call, 2.0).sliced(1)
    assert se.write(SET, call, back)[2] == 'l2 >> loop("rec/täke2", 0, dur=4, tempo=120)'
    bare = 'l4 >> loop("y")'
    assert se.write(bare, se.find(bare, 1), se.cut_of(None, 2.0).moved(start=1))[2] == (
        'l4 >> loop("y", 1, dur=3, tempo=120)'
    )


def test_numbers_are_written_as_one_would():
    assert [se.number(v) for v in (2.0, 0.5, 1 / 3, 0.125, 2.71828)] == [
        "2", "0.5", "1/3", "0.125", "2.7183",
    ]  # fmt: skip
    assert se.snapped(1.3, 0.5) == 1.5 and se.snapped(1.3, 0) == 1.3


def make_wav(path, frames, width=2, channels=2, rate=1000, float32=False):
    with wave.open(str(path), "wb") as out:
        out.setnchannels(channels)
        out.setsampwidth(width)
        out.setframerate(rate)
        if width == 2:
            data = b"".join(struct.pack("<hh", 16384 if i < frames // 2 else -32768, 0)
                            for i in range(frames))  # fmt: skip
        else:
            data = b"".join(b"\x00\x00\x40" * channels if i % 2 else b"\x00\x00\xc0" * channels
                            for i in range(frames))  # fmt: skip
        out.writeframes(data)


def test_a_wav_files_outline(tmp_path):
    path = tmp_path / "a.wav"
    make_wav(path, 2000)
    sound = audio_file.read(path)
    assert (sound.seconds, sound.rate, sound.channels) == (2.0, 1000, 2)
    left, right = sound.peaks(0.0, 0.5, 1)[0], sound.peaks(0.5, 1.0, 1)[0]
    assert left == (0.0, 0.5) and right == (-1.0, 0.0)
    assert len(sound.peaks(0, 1, 300)) == 300
    deep = tmp_path / "b.wav"
    make_wav(deep, 100, width=3, channels=1)
    assert audio_file.read(deep).peaks(0, 1, 1) == [(-0.5, 0.5)]
    (tmp_path / "c.flac").write_bytes(b"x")
    with pytest.raises(audio_file.SoundError, match="needs ffmpeg"):
        audio_file.read(tmp_path / "c.flac")
    (tmp_path / "d.wav").write_bytes(b"nothing")
    with pytest.raises(audio_file.SoundError, match="no WAV"):
        audio_file.read(tmp_path / "d.wav")


def test_a_new_player_for_a_cut_and_a_files_name(tmp_path):
    cut = se.Cut(16.0, 120.0, 2.0, 4.0)
    assert se.statement("s1", "drums/beat", cut) == 's1 >> loop("drums/beat", 2, dur=4, tempo=120)'
    whole = se.Cut(8.0, 120.0, 0.0, 8.0)
    assert se.statement("s2", "x", whole) == 's2 >> loop("x", dur=8, tempo=120)'
    pack = tmp_path / "pack"
    (pack / "rec").mkdir(parents=True)
    assert se.name_for(str(pack / "rec" / "take1.wav"), ["", str(pack)]) == "rec/take1"
    other = tmp_path / "a b.wav"
    assert se.name_for(str(other), [str(pack)]) == str(other)
    call = se.find(se.statement("s1", "drums/beat", cut), 1)
    assert se.cut_of(call, 8.0) == cut  # it reads back as it was written


def test_the_steps_a_cut_plays():
    assert se.steps_of(se.Cut(8.0, 120.0, 2.0, 4.0)) == [(2.0, 4.0)]
    cut = se.Cut(8.0, 120.0, 0.0, 8.0, 4, (0, 2, None, 1))
    assert se.steps_of(cut) == [(0.0, 2.0), (4.0, 2.0), (None, 2.0), (2.0, 2.0)]


def test_a_cut_saved_as_a_file_plays_as_the_line(tmp_path):
    import struct
    import wave

    from jamcoder import audio_file

    source = tmp_path / "beat.wav"
    with wave.open(str(source), "wb") as out:  # 8 frames a second, frame n is n
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(8)
        out.writeframes(b"".join(struct.pack("<h", n) for n in range(32)))  # 4 s
    sound = audio_file.pcm(source)
    assert (sound.rate, sound.channels, sound.width, sound.frames) == (8, 1, 2, 32)
    cut = se.Cut(8.0, 120.0, 0.0, 8.0, 4, (2, None, 0, 3))  # 4 slices of 2 beats = 1 s
    data = audio_file.render(sound, se.seconds_of(cut))
    values = list(struct.unpack(f"<{len(data) // 2}h", data))
    assert values == [*range(16, 24), *[0] * 8, *range(0, 8), *range(24, 32)]
    saved = tmp_path / "cuts" / "beat_cut.wav"
    audio_file.write_wav(saved, sound, data)
    with wave.open(str(saved)) as back:
        assert (back.getframerate(), back.getnframes()) == (8, 32)
    assert audio_file.pcm(saved).data == data
    beyond = audio_file.render(sound, [(3.5, 1.0)])  # past the end: silence
    assert list(struct.unpack("<8h", beyond)) == [28, 29, 30, 31, 0, 0, 0, 0]


def test_the_line_takes_another_file():
    text = 'l1 >> loop("rec/take1", 2, dur=4, tempo=120)'
    call = se.find(text, 1)
    _, _, new = se.write(text, call, se.Cut(4.0, 120.0, 0.0, 4.0), name="rec/take1_cut")
    assert new == 'l1 >> loop("rec/take1_cut", 0, dur=4, tempo=120)'


def test_stretch_plays_the_whole_file_and_goes_back_to_loop():
    text = 'l1 >> loop("rec/take1_cut", dur=6, tempo=120, amp=0.8)'
    call = se.find(text, 1)
    cut = se.cut_of(call, 3.0)
    assert se.whole(cut) and not se.whole(cut.moved(start=1.0))
    _, _, new = se.write(text, call, cut, synth="stretch")
    assert new == 'l1 >> stretch("rec/take1_cut", dur=6, tempo=120, amp=0.8)'
    back = se.find(new, 1)
    assert back.synth == "stretch" and se.cut_of(back, 3.0) == cut
    assert se.write(new, back, cut, synth="loop")[2] == text


def test_the_steps_typed():
    assert se.order_text((0, 2, 2, None)) == "1 3 3 -"
    assert se.parse_order("1 3 3 -", 4) == (0, 2, 2, None)
    assert se.parse_order("1,2, 0,4", 4) == (0, 1, None, 3)
    assert se.parse_order("1 5 1 1", 4) is None and se.parse_order(" ", 4) is None
    assert se.parse_order("1 2 3", 4) is None  # a step for each slice
