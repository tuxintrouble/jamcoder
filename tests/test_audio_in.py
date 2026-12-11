from types import SimpleNamespace

from jamcoder_agent import audio_in
from jamcoder_agent.bounce import tap_args


class Message(list):
    def __init__(self, address):
        super().__init__([address])

    def append(self, values):
        self.extend(values)


class Server:
    """Renardo's ServerManager in short: a bundle asks its own methods."""

    def __init__(self):
        self.node = 100
        self.loaded = []

    def nextnodeID(self):
        self.node += 1
        return self.node

    def get_synth_node(self, node, bus, group_id, synthdef, packet):
        node = self.nextnodeID()
        msg = Message("/s_new")
        msg.append([synthdef.name, node, 1, group_id, synthdef.bus_name, bus, "sus", packet["sus"]])
        return msg, node

    def get_exit_node(self, node, bus, group_id, packet):
        node = self.nextnodeID()
        msg = Message("/s_new")
        msg.append(["makeSound", node, 1, group_id, "bus", bus, "sus", float(packet["sus"])])
        return msg, node

    def get_bundle(self, synthdef, packet, timestamp=0):
        synth = SimpleNamespace(name=synthdef, bus_name="bus")
        first, node = self.get_synth_node(1, 66, 10, synth, packet)
        last, _ = self.get_exit_node(node, 66, 10, packet)
        return [Message("/g_new") + [10, 1, 1], first, last]

    def loadSynthDef(self, path):
        self.loaded.append(path)


def installed():
    server, errors = Server(), []
    audio = audio_in.AudioIn(server, errors.append)
    audio.message_class = Message
    audio.install(load=False)
    return server, audio, errors


def test_audioin_plays_jamcoders_pair_once_the_server_has_it():
    server, audio, errors = installed()
    before = server.get_bundle("audioin", {"sus": 1})
    assert [m[1] for m in before[1:]] == ["audioin", "makeSound"]  # not loaded yet
    audio.ready = True
    notes = server.get_bundle("audioin", {"sus": 2})
    assert notes[1][1] == audio_in.SYNTH
    assert notes[2][:2] == ["/s_new", audio_in.EXIT] and notes[2][-1] == 2.0
    other = server.get_bundle("pluck", {"sus": 1})  # any other synth as before
    assert [m[1] for m in other[1:]] == ["pluck", "makeSound"]
    assert errors == []
    # a bounce taps it as any note
    assert tap_args([list(m) for m in notes], 4)[3] == 10


def test_a_failure_builds_the_note_as_renardo_does():
    server, audio, errors = installed()
    audio.ready = True
    audio.message_class = None  # renardo_lib is not here: the import fails
    notes = server.get_bundle("audioin", {"sus": 1})
    # its synth was swapped already; Renardo's exit plays it all the same
    assert [m[1] for m in notes[1:]] == [audio_in.SYNTH, "makeSound"]
    assert errors and not audio.ready
    assert [m[1] for m in server.get_bundle("audioin", {"sus": 1})[1:]] == ["audioin", "makeSound"]
