"""jack_ports.py: the cue on any sound card under Linux (PipeWire)."""

from jamcoder import jack_ports as jp

INPUTS = """Midi-Bridge:Midi Through: Port-0 (playback)
alsa_output.pci-0000_00_1f.3.analog-stereo:playback_FL
alsa_output.pci-0000_00_1f.3.analog-stereo:playback_FR
alsa_output.usb-Focusrite_Scarlett_2i4_USB-00.analog-surround-40:playback_FL
alsa_output.usb-Focusrite_Scarlett_2i4_USB-00.analog-surround-40:playback_FR
alsa_output.usb-Focusrite_Scarlett_2i4_USB-00.analog-surround-40:playback_RL
alsa_output.usb-Focusrite_Scarlett_2i4_USB-00.analog-surround-40:playback_RR
SuperCollider:in_1
"""


def test_playback_ports_become_pairs_per_device():
    found = jp.pairs(INPUTS)
    assert [p.label for p in found] == [
        "pci-0000_00_1f.3.analog-stereo FL/FR",
        "usb-Focusrite_Scarlett_2i4_USB-00.analog-surround-40 FL/FR",
        "usb-Focusrite_Scarlett_2i4_USB-00.analog-surround-40 RL/RR",
    ]
    assert found[2].ports() == (
        "alsa_output.usb-Focusrite_Scarlett_2i4_USB-00.analog-surround-40:playback_RL",
        "alsa_output.usb-Focusrite_Scarlett_2i4_USB-00.analog-surround-40:playback_RR",
    )


SINKS = """Sink #57
	State: SUSPENDED
	Name: alsa_output.usb-Focusrite_Scarlett_2i4_USB-00.analog-surround-40
	Description: Scarlett 2i4 Pro
	Driver: PipeWire
Sink #58
	Name: alsa_output.pci-0000_00_1f.3.analog-stereo
	Description: Built-in Audio Analog Stereo
"""


def test_the_desktops_names_make_the_labels_short():
    names = jp.descriptions(SINKS)
    assert names["alsa_output.pci-0000_00_1f.3.analog-stereo"] == "Built-in Audio Analog Stereo"
    assert [p.label for p in jp.pairs(INPUTS, names)] == [
        "Built-in Audio Analog Stereo FL/FR",
        "Scarlett 2i4 Pro FL/FR",
        "Scarlett 2i4 Pro RL/RR",
    ]


def test_supercollider_ports_and_their_links():
    assert jp.outputs(2) == ("SuperCollider:out_3", "SuperCollider:out_4")
    listing = """SuperCollider:out_3
  |-> alsa_output.pci-0000_00_1f.3.analog-stereo:playback_FL
SuperCollider:out_4
  |-> alsa_output.pci-0000_00_1f.3.analog-stereo:playback_FR
alsa_output.pci-0000_00_1f.3.analog-stereo:playback_FL
  |<- SuperCollider:out_3
"""
    assert jp.links_from(listing, "SuperCollider:out_3") == [
        "alsa_output.pci-0000_00_1f.3.analog-stereo:playback_FL"
    ]
    assert jp.links_from(listing, "SuperCollider:out_1") == []


def test_connect_moves_the_cue_pair_to_the_chosen_device(monkeypatch):
    ran = []

    class Done:
        def __init__(self, out=""):
            self.returncode, self.stdout, self.stderr = 0, out, ""

    def run(args, env=None):
        ran.append(args)
        if args == ["pw-link", "-i"]:
            return Done(INPUTS)
        if args == ["pactl", "list", "sinks"]:
            assert env["LC_ALL"] == "C"  # its keys in English
            return Done(SINKS)
        if args == ["pactl", "get-default-sink"]:
            return Done("alsa_output.pci-0000_00_1f.3.analog-stereo\n")
        if args == ["pw-link", "-l"]:
            return Done("SuperCollider:out_3\n  |-> old:playback_FL\n")
        return Done()

    monkeypatch.setattr(jp.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(jp, "_run", run)
    said = jp.connect(2, "Scarlett 2i4 Pro RL/RR")
    node = "alsa_output.usb-Focusrite_Scarlett_2i4_USB-00.analog-surround-40"
    assert ["pw-link", "-d", "SuperCollider:out_3", "old:playback_FL"] in ran
    assert ran[-2:] == [
        ["pw-link", "SuperCollider:out_3", f"{node}:playback_RL"],
        ["pw-link", "SuperCollider:out_4", f"{node}:playback_RR"],
    ]
    assert said.startswith("cue: SuperCollider:out_3/4")
    assert jp.connect(2, "not there").endswith("is not there")
    # the main output, without a choice: the desktop's own device
    said = jp.connect(0, "", "main")
    assert said == "main: SuperCollider:out_1/2 → Built-in Audio Analog Stereo FL/FR"
    assert ran[-1][1:] == [
        "SuperCollider:out_2",
        "alsa_output.pci-0000_00_1f.3.analog-stereo:playback_FR",
    ]
