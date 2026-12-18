"""Linux: the main and the cue output on any sound card, through PipeWire.

SuperCollider is a JACK client there with many outputs (`SuperCollider:out_1`
…); PipeWire connects them to the devices' playback ports. The main pair
(out_1/out_2) and the cue pair (out_3/out_4 by default) are connected here to
the pairs chosen in the settings, with `pw-link`, while the music plays. Pure
functions for the lists, thin wrappers for the commands; nothing here raises.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass

CLIENT = "SuperCollider"
TIMEOUT = 5.0


@dataclass(frozen=True)
class Pair:
    """Two playback ports of one device: where main or cue can go."""

    node: str  # alsa_output.usb-Focusrite_Scarlett_2i4_USB-00.analog-surround-40
    left: str  # playback_RL
    right: str  # playback_RR
    name: str = ""  # what the desktop calls the device: "Scarlett 2i4 Pro"

    @property
    def label(self) -> str:
        """Short for the settings: the device's name and the two ports."""
        name = self.name or self.node
        for prefix in ("alsa_output.", "bluez_output."):
            if name.startswith(prefix):
                name = name[len(prefix) :]
        return (
            f"{name} {self.left.removeprefix('playback_')}/{self.right.removeprefix('playback_')}"
        )

    def ports(self) -> tuple[str, str]:
        return f"{self.node}:{self.left}", f"{self.node}:{self.right}"


def pairs(listing: str, names: dict[str, str] | None = None) -> list[Pair]:
    """Playback ports (`pw-link -i`) as pairs per device: 1/2, 3/4 …; MIDI
    and the ports of programs that take sound in (no `playback_`) left out.
    `names`: node -> what the desktop calls it (`descriptions`)."""
    names = names or {}
    by_node: dict[str, list[str]] = {}
    for line in listing.splitlines():
        line = line.strip()
        node, sep, port = line.rpartition(":")
        if not sep or not port.startswith("playback_") or "midi" in line.lower():
            continue
        by_node.setdefault(node, []).append(port)
    return [
        Pair(node, ports[i], ports[i + 1], names.get(node, ""))
        for node, ports in by_node.items()
        for i in range(0, len(ports) - 1, 2)
    ]


def outputs(channel: int) -> tuple[str, str]:
    """SuperCollider's ports for the pair starting at `channel` (0-based)."""
    return f"{CLIENT}:out_{channel + 1}", f"{CLIENT}:out_{channel + 2}"


def links_from(listing: str, port: str) -> list[str]:
    """Where `port` is connected, from `pw-link -l`: its lines that follow it
    with `|->`."""
    out, current = [], None
    for line in listing.splitlines():
        if not line.startswith(" "):
            current = line.strip()
        elif current == port and "|->" in line:
            out.append(line.split("|->", 1)[1].strip())
    return out


def tool() -> str | None:
    return shutil.which("pw-link") or shutil.which("jack_connect")


def _run(args: list[str], env: dict | None = None) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=TIMEOUT, env=env)
    except (OSError, subprocess.SubprocessError):
        return None


def descriptions(listing: str) -> dict[str, str]:
    """`pactl list sinks` (LC_ALL=C): node name -> its description."""
    out, name = {}, ""
    for line in listing.splitlines():
        key, sep, value = line.strip().partition(": ")
        if not sep:
            continue
        if key == "Name":
            name = value.strip()
        elif key == "Description" and name:
            out[name] = value.strip()
    return out


def list_pairs() -> list[Pair]:
    """The pairs there are now ([] without pw-link), with the devices' names
    as the desktop shows them where pactl tells them."""
    if not shutil.which("pw-link"):
        return []
    done = _run(["pw-link", "-i"])
    if done is None or done.returncode != 0:
        return []
    names = {}
    if shutil.which("pactl"):
        sinks = _run(["pactl", "list", "sinks"], env={**os.environ, "LC_ALL": "C"})
        if sinks is not None and sinks.returncode == 0:
            names = descriptions(sinks.stdout)
    return pairs(done.stdout, names)


def default_pair(found: list[Pair]) -> Pair | None:
    """The first pair of the desktop's own output device."""
    done = _run(["pactl", "get-default-sink"]) if shutil.which("pactl") else None
    node = done.stdout.strip() if done is not None and done.returncode == 0 else ""
    return next((p for p in found if p.node == node), None)


def connect(channel: int, label: str, what: str = "cue") -> str:
    """Connect SuperCollider's pair from `channel` on to the pair called
    `label` (one of list_pairs(); "": the desktop's own device), and nowhere
    else. `what` names it in the answer: what was done, for the log."""
    there = list_pairs()
    found = next((p for p in there if p.label == label), None) if label else default_pair(there)
    if found is None:
        return f"{what}: {label or 'the default device'} is not there"
    ours = outputs(channel)
    listing = _run(["pw-link", "-l"])
    if listing is not None and listing.returncode == 0:
        for port in ours:  # in two places at once would confuse
            for target in links_from(listing.stdout, port):
                _run(["pw-link", "-d", port, target])
    failed = []
    for port, target in zip(ours, found.ports(), strict=True):
        done = _run(["pw-link", port, target])
        if done is None or (done.returncode != 0 and "File exists" not in (done.stderr or "")):
            failed.append(target)
    if failed:
        return f"{what}: could not connect {', '.join(failed)} (is SuperCollider running?)"
    return f"{what}: {ours[0]}/{ours[1].rsplit('_', 1)[1]} → {found.label}"
