"""jc_drum's presets sound, and its pitch is fixed or played."""

import shutil
import subprocess
from pathlib import Path

import pytest

from jamcoder import sounds
from jamcoder import synth_check as sc
from jamcoder_agent.oscmsg import message

FILE = Path(sc.__file__).parent / "synth_files" / "jc_drum.scd"
PRESETS = sounds.load(None)["jc_drum"]


def render(work: Path, name: str, freq: float = 261.63, **more) -> list[float]:
    """One second of the preset, left side."""
    values = {**PRESETS[name], **more}
    args = [x for k, v in values.items() for x in (k, float(v))]
    entries = [
        sc.bundle(message("/d_load", str(work / "jc_drum.scsyndef")), at=0.0),
        sc.bundle(message("/c_set", 0, freq),
                  message("/s_new", "jc_drum", 1000, 0, 0, "bus", 0, *args), at=0.01),
        sc.bundle(message("/c_set", 0, 0.0), at=1.0),
    ]  # fmt: skip
    (work / "one.osc").write_bytes(b"".join(len(b).to_bytes(4, "big") + b for b in entries))
    subprocess.run([shutil.which("scsynth"), "-N", str(work / "one.osc"), "_",
                    str(work / "one.wav"), str(sc.RATE), "WAV", "float", "-o", "2", "-i", "0"],
                   capture_output=True, check=True, timeout=30)  # fmt: skip
    return list(sc.samples(work / "one.wav")[::2])


def pitch(values: list[float]) -> float:
    """From the zero crossings between 0.2 and 0.6 s (the sweep is over)."""
    part = values[int(0.2 * sc.RATE) : int(0.6 * sc.RATE)]
    ups = [i for i in range(1, len(part)) if part[i - 1] < 0 <= part[i]]
    return (len(ups) - 1) * sc.RATE / (ups[-1] - ups[0])


@pytest.mark.skipif(not shutil.which("sclang"), reason="no SuperCollider")
def test_every_preset_sounds_and_the_notes_play_it_only_with_key(tmp_path):
    assert sc.build(shutil.which("sclang"), {"jc_drum": str(FILE)}, tmp_path) == {"jc_drum"}
    for name in PRESETS:
        peak = max(abs(v) for v in render(tmp_path, name))  # NaN fails the comparison
        assert 0.1 < peak < 1, (name, peak)
    g = 392.0
    assert pitch(render(tmp_path, "kick_deep", g)) == pytest.approx(50, rel=0.03)
    # middle C is the C nearest to 50 Hz, the G a fifth above it
    assert pitch(render(tmp_path, "kick_deep", key=1)) == pytest.approx(65.4, rel=0.01)
    assert pitch(render(tmp_path, "kick_deep", g, key=1)) == pytest.approx(98, rel=0.01)
