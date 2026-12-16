"""cue.py: cued players end in the cue's makeSound, on the cue pair."""

from jamcoder_agent import cue
from jamcoder_agent.controllers.live_play import live_bundle
from tests.test_audio_in import Message, Server


class Player:
    def __init__(self, name, server):
        self.id, self.server = name, server
        self.stopped = False

    def push_osc_to_server(self, packet):
        return self.server.get_bundle("pluck", packet)

    def stop(self):
        self.stopped = True


def installed(**options):
    server, errors = Server(), []
    found = cue.Cue(server, errors.append, **options)
    found.message_class = Message
    sent = []
    found._send = sent.append
    found.install(Player, load=False)
    found.ready = True
    return server, found, errors, sent


def exit_of(bundle):
    return bundle[-1][1:]


def test_a_cued_player_plays_on_the_cue_pair_the_others_on_1_2():
    server, found, errors, sent = installed()
    found.set("d1", True, playing=False)
    cued = exit_of(Player("d1", server).push_osc_to_server({"sus": 0.5}))
    main = exit_of(Player("p1", server).push_osc_to_server({"sus": 0.5}))
    assert (
        cued[0] == cue.EXIT and cued[-2:] == ["out", 2] and cued[3:8] == [10, "bus", 66, "sus", 0.5]
    )
    assert main[0] == "makeSound"
    assert sent  # the cue pair's limiter, made with the first cued player
    assert not errors


def test_not_ready_the_note_goes_out_as_renardo_sends_it():
    server, found, _errors, _sent = installed()
    found.ready = False
    found.set("d1", True, playing=False)
    assert exit_of(Player("d1", server).push_osc_to_server({"sus": 1}))[0] == "makeSound"


def test_a_playing_player_changes_at_the_next_bar():
    waiting = []
    server, found, _errors, _sent = installed(schedule_bar=waiting.append)
    found.set("d1", True, playing=True)
    assert "d1" not in found.names  # the hall keeps it until the bar
    waiting.pop()()
    assert "d1" in found.names
    found.set("d1", False, playing=True)
    waiting.pop()()
    assert "d1" not in found.names


def test_a_cued_player_that_stops_is_no_longer_cued():
    _server, found, _errors, _sent = installed()
    found.set("d1", True, playing=False)
    found.tidy(set())  # not started yet: it stays
    assert "d1" in found.names
    found.tidy({"d1"})
    found.tidy(set())
    assert "d1" not in found.names


def test_stop_all_stops_the_cued_players_only():
    server, found, _errors, _sent = installed()
    players = {name: Player(name, server) for name in ("d1", "p1")}
    found.set("d1", True, playing=False)
    found.set(cue.KEYBOARD, True, playing=False)
    assert found.stop_all(players) == ["d1"]
    assert players["d1"].stopped and not players["p1"].stopped
    assert found.names == {cue.KEYBOARD}


def test_the_input_monitor_moves_to_the_cue_pair_and_back():
    moved = []
    _server, found, _errors, _sent = installed(on_input=moved.append)
    found.set(cue.INPUT, True, playing=True)  # at once: no bar for the input
    found.configure(out=4)
    found.set(cue.INPUT, False, playing=False)
    assert moved == [2, 4, 0]


def test_the_keyboards_notes_are_cued_while_built_as_its_own():
    server, found, _errors, _sent = installed()
    found.set(cue.KEYBOARD, True, playing=False)
    with found.building(cue.KEYBOARD):
        notes = server.get_bundle("pluck", {"sus": 1})
    assert exit_of(notes)[0] == cue.EXIT


def test_a_held_keyboard_note_waits_for_the_key_in_the_cue_too():
    decoded = [
        "#bundle",
        0,
        ["/s_new", ",siiisisf", "pluck", 101, 1, 10, "bus", 66, "sus", 1.0],
        ["/s_new", ",siiisisfsi", cue.EXIT, 102, 1, 10, "bus", 66, "sus", 1.0, "out", 2],
    ]
    data = live_bundle(decoded, "pluck", "jamcoder_gate_pluck")
    assert b"jamcoder_gate_pluck" in data and cue.EXIT.encode() in data
    assert b"makeSound" not in data


def test_configure_keeps_its_bounds():
    _server, found, _errors, _sent = installed()
    found.configure(out=-3, volume=5)
    assert (found.out, found.volume) == (0, 2.0)
    assert found.state() == {"players": [], "out": 0, "volume": 2.0}


def test_the_inputs_live_player_goes_with_the_input():
    """With effects the looper's input is heard by a hidden player (LIVE): cueing
    the input cues it too."""
    server, found, _errors, _sent = installed()
    assert exit_of(Player(cue.LIVE, server).push_osc_to_server({"sus": 1}))[0] == "makeSound"
    found.set(cue.INPUT, True, playing=True)
    cued = exit_of(Player(cue.LIVE, server).push_osc_to_server({"sus": 1}))
    assert cued[0] == cue.EXIT and cued[-2:] == ["out", 2]


def test_an_exit_made_by_another_hook_keeps_it_and_gets_the_cue_out():
    """audioin's seamless exit (audio_in.py) stays, on the cue pair."""
    server, found, _errors, _sent = installed()
    made = server.get_exit_node

    def live_exit(node, bus, group_id, packet):
        msg, node = made(node, bus, group_id, packet)
        msg[1] = "jamcoder_makesound_live"
        return msg, node

    server.get_exit_node = live_exit
    found.install(Player, load=False)  # over it, as the runtime installs them
    found.set("a1", True, playing=False)
    cued = exit_of(Player("a1", server).push_osc_to_server({"sus": 1}))
    assert cued[0] == "jamcoder_makesound_live" and cued[-2:] == ["out", 2]
    assert cued[1] == server.node  # the node the inner hook made


def test_the_previews_go_to_the_cue_while_it_is_on_stops_and_all():
    server, found, _errors, _sent = installed()
    found.set(cue.PREVIEWS, True, playing=False)
    cued = exit_of(Player(cue.PREVIEW, server).push_osc_to_server({"sus": 1}))
    assert cued[0] == cue.EXIT
    found.tidy({cue.PREVIEW})
    found.tidy(set())  # the preview player stopped: the previews stay cued
    assert cue.PREVIEWS in found.names
    assert found.stop_all({}) == []  # a source, nothing to stop
    found.set(cue.PREVIEWS, False, playing=False)
    assert exit_of(Player(cue.PREVIEW, server).push_osc_to_server({"sus": 1}))[0] == "makeSound"
