"""Synths checked before they play (no Tk): each synth's .scd is built by
sclang offline and rendered by scsynth without a sound card (NRT, `-N`),
three notes low to high; what comes out is looked at for NaN or Inf (one
such note silences Renardo's output), a sound much too loud, a direct
current, or none at all. Nothing of this touches the running server.

The results are kept in `~/.cache/jamcoder/synth_check.json` by the file's
contents and SuperCollider's version: a synth is checked again only when
its file changes (or SuperCollider does).
"""

from __future__ import annotations

import array
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Collection
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from jamcoder_agent.oscmsg import message

from . import documents, paths

RATE = 48000
NOTES = (65.41, 261.63, 1046.5)  # C2, C4, C6
SLOT = 1.2  # seconds a note has
SUS = 0.6
LOUD = 2.0  # peak at amp=1: 6 dB over full scale
DC = 0.1  # the mean of a note's sound, of full scale
QUIET = 1e-4
RENDER_SECONDS = 30  # a render that takes longer: the synth hangs
PROBLEMS = {  # what the browser and the keyboard say, worst first
    "crash": "crashes SuperCollider",
    "nan": "NaN or Inf: silences the output",
    "loud": "far too loud",
    "dc": "direct current",
    "silent": "no sound",
    "failed": "does not build",
}


@dataclass
class Result:
    name: str
    problems: list[str] = field(default_factory=list)
    detail: str = ""
    load: float | None = None  # synth_load: for those asked for
    weighed: bool = False  # whether that was tried

    def text(self) -> str:
        """`NaN or Inf: silences the output (C2)`: for a tooltip."""
        said = "; ".join(PROBLEMS.get(p, p) for p in self.problems)
        return f"{said} ({self.detail})" if said and self.detail else said


def cache_path() -> Path:
    return paths.user_dir("cache") / "synth_check.json"


def digest(path: Path, sc_version: str) -> str:
    try:
        text = Path(path).read_bytes()
    except OSError:
        return ""
    return hashlib.sha1(text + sc_version.encode()).hexdigest()


def load_cache() -> dict[str, dict]:
    try:
        found = json.loads(cache_path().read_text(encoding="utf-8"))
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def known(files: dict[str, str], sc_version: str) -> dict[str, Result]:
    """The results kept for these synths' files as they are now."""
    cache = load_cache()
    out = {}
    for name, path in files.items():
        entry = cache.get(name)
        if isinstance(entry, dict) and entry.get("hash") == digest(Path(path), sc_version):
            problems = list(entry.get("problems") or [])
            out[name] = Result(name, problems, str(entry.get("detail", "")),
                               entry.get("load"), "load" in entry)  # fmt: skip
    return out


def forget(files: dict[str, str]) -> None:
    """These synths' results gone: the next check renders them anew."""
    cache = load_cache()
    for name in files:
        cache.pop(name, None)
    documents.write_file(cache_path(), json.dumps(cache, indent=1, sort_keys=True) + "\n")


def save_cache(files: dict[str, str], sc_version: str, results: dict[str, Result]) -> None:
    cache = load_cache()
    for name, result in results.items():
        if name in files:
            cache[name] = {
                "hash": digest(Path(files[name]), sc_version),
                "problems": result.problems,
                "detail": result.detail,
            } | ({"load": result.load} if result.weighed else {})
    documents.write_file(cache_path(), json.dumps(cache, indent=1, sort_keys=True) + "\n")


# --- building and rendering ---------------------------------------------------------------


def build_script(files: dict[str, str], out: Path) -> str:
    """sclang code that runs each file (its SynthDef `.add`s without a
    server) and writes the def; before each a file `<name>.start`, so a
    file that hangs sclang is known."""
    pairs = ", ".join(f"[{json.dumps(n)}, {json.dumps(str(p))}]" for n, p in files.items())
    folder = json.dumps(str(out) + "/")
    # one literal list and a loop: sclang allows a block only 256 literals
    return (
        f"~jcfiles = [{pairs}];\n"
        "~jcfiles.do { |pair|\n"
        f'    File.use({folder} ++ pair[0] ++ ".start", "w", {{ }});\n'
        "    { thisProcess.interpreter.executeFile(pair[1]);\n"
        f"      SynthDescLib.global.at(pair[0].asSymbol).def.writeDefFile({folder});\n"
        "    }.try { };\n"
        "};\n"
        "0.exit;\n"
    )


def build(sclang: str, files: dict[str, str], out: Path,
          timeout: Callable[[int], float] = lambda n: 60 + n) -> set[str]:  # fmt: skip
    """The names whose def sclang wrote into `out`. A file that hangs sclang
    is left out, and sclang goes on with the files after it."""
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    todo = dict(files)
    while todo:
        script = out / "build.scd"
        script.write_text(build_script(todo, out), encoding="utf-8")
        try:
            subprocess.run(
                [sclang, str(script)], capture_output=True, timeout=timeout(len(todo)),
                env=env, **_quiet(),
            )  # fmt: skip
        except subprocess.TimeoutExpired:
            pass
        except OSError:
            break
        started = [name for name in todo if (out / f"{name}.start").is_file()]
        if not started:
            break  # sclang did not get going
        todo = {name: path for name, path in todo.items() if name not in started}
    return {name for name in files if (out / f"{name}.scsyndef").is_file()}


def bundle(*messages: bytes, at: float = 0.0) -> bytes:
    """A bundle of an NRT score: its time in seconds from the start."""
    out = b"#bundle\0" + int(at * 2**32).to_bytes(8, "big")
    for item in messages:
        out += len(item).to_bytes(4, "big") + item
    return out


def tables(name: str) -> list[bytes]:
    """What a synth reads from a buffer, for its render: jc_fmsyn a voice."""
    if name != "jc_fmsyn":
        return []
    from . import dx7

    row = dx7.row(dx7.init_voice())
    return [message("/b_alloc", dx7.BUFFER, len(row), 1),
            message("/b_setn", dx7.BUFFER, 0, len(row), *[float(v) for v in row])]  # fmt: skip


def score(defs: Path, name: str) -> bytes:
    """The NRT score: the def, then each note on its own (freq on control
    bus 0 as Renardo gives it), freed at the end of its slot."""
    entries = [bundle(message("/d_load", str(defs / f"{name}.scsyndef")), *tables(name), at=0.0)]
    for i, freq in enumerate(NOTES):
        start = i * SLOT + 0.01
        node = 1000 + i
        entries.append(bundle(message("/c_set", 0, float(freq)), at=start))
        entries.append(bundle(message("/s_new", name, node, 0, 0, "bus", 0, "sus", SUS,
                                      "amp", 1.0, "freq", float(freq)), at=start))  # fmt: skip
        entries.append(bundle(message("/n_free", node), at=(i + 1) * SLOT))
    entries.append(bundle(message("/c_set", 0, 0.0), at=len(NOTES) * SLOT + 0.01))
    return b"".join(len(b).to_bytes(4, "big") + b for b in entries)


def render(scsynth: str, defs: Path, name: str, work: Path) -> Path | str | None:
    """The WAV; "crash" if scsynth died of a signal; None if it hung."""
    commands, out = work / f"{name}.osc", work / f"{name}.wav"
    commands.write_bytes(score(defs, name))
    try:
        done = subprocess.run(
            [scsynth, "-N", str(commands), "_", str(out), str(RATE), "WAV", "float",
             "-o", "2", "-i", "0"],
            capture_output=True, timeout=RENDER_SECONDS, **_quiet(),
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode < 0 or (sys.platform == "win32" and done.returncode >= 0xC0000000):
        return "crash"  # a segfault in the synth's UGens: live it would end scsynth
    return out if out.is_file() else None


def samples(wav: Path) -> array.array:
    """The float samples of a WAV scsynth wrote (interleaved)."""
    data = wav.read_bytes()
    at = data.find(b"data")
    found = array.array("f")
    if at >= 0:
        size = int.from_bytes(data[at + 4 : at + 8], "little")
        body = data[at + 8 : at + 8 + size]
        found.frombytes(body[: len(body) // 4 * 4])
        if sys.byteorder != "little":
            found.byteswap()
    return found


def analyse(name: str, values: array.array, channels: int = 2) -> Result:
    """What is wrong with the three notes' sound."""
    problems: list[str] = []
    detail = ""
    per = int(SLOT * RATE) * channels
    loudest = 0.0
    labels = ("C2", "C4", "C6")
    for i, label in enumerate(labels):
        part = values[i * per : (i + 1) * per]
        if not part:
            continue
        bad = next((n for n, v in enumerate(part) if math.isnan(v) or math.isinf(v)), None)
        if bad is not None:
            if "nan" not in problems:
                problems.append("nan")
                detail = f"{label}, after {bad / channels / RATE:.2f} s"
            continue
        peak = max(abs(v) for v in part)
        loudest = max(loudest, peak)
        if peak > LOUD and "loud" not in problems:
            problems.append("loud")
            detail = detail or f"{label}: peak {peak:.3g}"
        if peak > QUIET and abs(sum(part) / len(part)) > DC and "dc" not in problems:
            problems.append("dc")
    if not problems and loudest < QUIET:
        problems.append("silent")
    return Result(name, problems, detail)


def check(files: dict[str, str], sclang: str | None = None, scsynth: str | None = None,
          sc_version: str = "", say: Callable[[str], None] = lambda text: None,
          workers: int = 2, weigh: Collection[str] = ()) -> dict[str, Result]:  # fmt: skip
    """Check these synths ({name: .scd}) not checked yet; all results
    (known ones too). Those in `weigh` get their load measured as well.
    Takes a few seconds a synth, in this thread."""
    from . import synth_load

    results = known(files, sc_version)
    todo = {name: path for name, path in files.items()
            if name not in results or (name in weigh and not results[name].weighed)}  # fmt: skip
    sclang = sclang or shutil.which("sclang")
    scsynth = scsynth or _scsynth_beside(sclang)
    if not todo or not sclang or not scsynth:
        return results
    say(f"checking {len(todo)} synths")
    with tempfile.TemporaryDirectory(prefix="jamcoder-synths-") as folder:
        work = Path(folder)
        built = build(sclang, todo, work)
        fresh = {name: Result(name, ["failed"]) for name in todo if name not in built}

        def one(name: str) -> Result:
            wav = render(scsynth, work, name, work)
            if wav is None:
                return Result(name, ["failed"], "the render hung")
            if wav == "crash":
                return Result(name, ["crash"])
            try:
                return analyse(name, samples(wav))
            finally:
                wav.unlink(missing_ok=True)

        with ThreadPoolExecutor(max_workers=workers) as pool:
            for result in pool.map(one, sorted(built)):
                fresh[result.name] = result
        sound = [n for n in sorted(built) if n in weigh and "crash" not in fresh[n].problems]
        loads = synth_load.measure(scsynth, work, sound)
        for name in fresh:
            if name in weigh:
                fresh[name].load, fresh[name].weighed = loads.get(name), True
    save_cache(files, sc_version, fresh)
    results.update(fresh)
    bad = sorted(n for n, r in fresh.items() if r.problems)
    say(f"synths checked: {len(fresh)}" + (f", with problems: {', '.join(bad)}" if bad else ""))
    return results


def _scsynth_beside(sclang: str | None) -> str | None:
    if sclang:
        beside = Path(sclang).with_name("scsynth" + Path(sclang).suffix)
        if beside.is_file():
            return str(beside)
    return shutil.which("scsynth")


def _quiet() -> dict:
    """Low priority, no console window: the check must not disturb the music."""
    if sys.platform == "win32":
        return {"creationflags": 0x08000000 | 0x00004000}  # no window, below normal
    return {"preexec_fn": _low}


def _low() -> None:
    """In the child: low priority, and no core dump of a synth that crashes it."""
    os.nice(10)
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    except (ImportError, ValueError, OSError):
        pass
