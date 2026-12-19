# Protocol between the IDE and the Renardo agent

The reference is `src/jamcoder_agent/protocol.py` (standard library only, used by both sides). Its `REQUESTS`, `EVENTS` and `ITEMS` name every request and event with its fields.
To change the protocol, change those lists first. `tests/test_protocol.py` checks against them: the server's handlers and the fields they read, the requests the IDE sends, the events of the agent and of the FakeBackend, and the two tables in this document.

## Start

1. The IDE picks a free port and makes a random token (`secrets.token_hex(16)`).
2. It boots SuperCollider itself, unless an `sclang` is running already, and then starts Renardo with `renardo --pipe` (never with Renardo's own `--boot`). So that Renardo survives a crash of the IDE (Linux and macOS):
   - stdin is a pipe whose write end Renardo **itself** inherits (`pass_fds`). The IDE closes its end right after the bootstrap line. No EOF ever comes while the agent holds that end.
   - stdout and stderr go to the file `renardo.log` in JamCoder's cache folder (`~/.cache/jamcoder/` on Linux). The IDE follows the file and shows it in the console.
   - Renardo runs in a session of its own (`start_new_session`); Ctrl+C in the IDE's terminal does not reach it.

   Windows passes no file descriptors on: there Renardo reads from a plain pipe and ends when the IDE does.
3. The IDE writes **one** line to stdin, followed by an empty line (`\n\n`):

   ```python
   import sys; sys.path.insert(0, "<absolute path>"); import jamcoder_agent; jamcoder_agent.start(port=<port>, token="<token>", keepalive_fd=<fd>)
   ```

   - The path is `src` in a checkout. In an installed JamCoder it is a copy of the agent in the cache folder (`agent/`), so that Renardo never imports packages made for the IDE's Python.
   - `keepalive_fd` is the inherited write end of the stdin pipe (left out on Windows).
   - The IDE can write the line right after the start: it waits in the pipe until Renardo reads stdin. Renardo is ready once a connection succeeds; the IDE retries until its timeout.
4. `jamcoder_agent.start()` starts a TCP server on `127.0.0.1:<port>` in daemon threads. It serves one IDE at a time. The call returns at once, so that Renardo's `handle_stdin()` goes on.
5. The IDE connects and sends `hello` with the token. With a wrong token, or without a `hello` within 5 seconds, the agent closes the connection.
6. When the connection breaks (the IDE crashed), Renardo plays on. The agent takes a new connection at any time; after a valid `hello` it replaces the old one. The IDE keeps `pid`, `port`, `token` and the path of the log in `session.json` in the cache folder (mode 0600). At its start it tries that session first, and starts a new Renardo only if nobody answers there.
7. To end Renardo, the IDE sends `shutdown`. The agent closes `keepalive_fd`, Renardo's `input()` gets EOF, and Renardo leaves by its normal way ("Quitting"). If that takes longer than 3 seconds, the IDE ends the whole process group (SIGTERM, then SIGKILL). To leave Renardo running, the IDE only disconnects.

## Format

- JSON Lines: one UTF-8 JSON message per line, ended by `\n`, at most 4 MiB.
- Requests of the IDE: `{"id": 17, "type": "exec", …}`
- Replies of the agent: `{"id": 17, "type": "result", "ok": true, …}` or `{"id": 17, "type": "result", "ok": false, "error": {"type", "message", "line", "traceback"}}`.
- Events of the agent (no `id`): `{"type": "event", "event": "notes", …}`.
- Unknown fields are ignored, so that both sides can grow on their own. `hello` exchanges `protocol_version`.
- An unknown request is answered with `error.type: "UnknownRequest"`, a line that is no valid message with `"ProtocolError"` and `id` 0.
- Replies can come in another order than their requests: code and slow requests run in threads of their own, so that `stop_all` and `panic` never wait for them.

## Requests

From the IDE to the agent. Every reply has `ok`; the last column names what else is in it.

### The fields in short

- **Player names** starting with `_` are JamCoder's own (previews, clicks, the looper's monitor). They appear neither in `players` nor in `notes`.
- **Columns, rows, strips, slots and channels** count from 1 unless noted otherwise.
- **Fader places** go from 0 to 1: 0.8 is 0 dB (the player as written), 1 is +6 dB (`fader_gain` and `fader_unit` in `protocol.py`).

| type | Fields | Reply and effect |
| --- | --- | --- |
| `hello` | `token`, `protocol_version`, `client` (name of the IDE). If the versions differ, the agent says so in the log and carries on | `agent_version`, `protocol_version`, `pid`, `code` (hash of the agent's `.py` files as they were at its start, `stamp.py`; if it differs from the files on disk, the IDE suggests *Run › Restart engine*), `renardo_version`, `python`, `bpm`, `synth_folders` (`synths`, `effects`: Renardo's `.scd` folders) |
| `exec` | `code`, `quantize: "now" \| "bar"` | On an error `error: {type, message, line, traceback}`; `line` counts within the block, the IDE adds the block's first line. The code may hold empty lines. The reply comes after the code ran, with `"bar"` at the next bar; syntax errors come at once. If `stop_all` or `panic` clears the clock before that, the reply is `error.type: "Cancelled"` |
| `cancel_exec` | `exec` (the `id` of an `exec` with `"bar"`) | `cancelled`: true if the block was still waiting. It does not run then, and its own `exec` is answered with `"Cancelled"`. Too late changes nothing |
| `list_synths` | – | `synths: [{name, args: {name: default}, file?, params?}]`, sorted by name, from `SynthDefs`. `file`: the synth's `.scd`, if there is one; `params: [[name, default or null]]`: the arguments in that file, in order. `play` is listed too (a function in Renardo, not a SynthDef) |
| `list_attributes` | – | `attributes` (`Player.get_attributes()`), `names` (Renardo's own names from `renardo_lib.runtime`, for the linter; without two-letter players, modules and names starting with `_`), `effects: {name: {param: default}}`, and where they exist `effect_files: {name: path}` (the `.scd` Renardo writes from its Python definition) and `effects_source` (the Python file with all effects) |
| `list_samples` | – | `samples`, by character of a play string: `{description, own, files: [{index, pack, name, path, own}]}`; `index` is the value for `sample=`, `pack` the one for `spack=`, `own` means not Renardo's. The folders `loop()` searches come as keys ending in `/`, with `folder: true` and in each file `loop`, the name that plays it. The IDE reads the waveform from `path` itself |
| `list_scales` | – | `scales: {name: [semitones]}` |
| `inspect` | `code` (an expression), `count` (default 16, at most 64) | `kind` (type name), `values` (the first values; chords as lists, sample characters as text), `length` (`null` for random patterns), for a TimeVar also `dur`. Lists, tuples and strings count as the pattern Renardo makes of them. An expression with `>>` is refused (`ValueError`), as it would start a player |
| `play_sample` | `char`, `index`, `pack` (its `spack`, 0 is Renardo's) | Plays the sample once as a preview |
| `play_file` | `path`; optional `pos` (the beat it starts from), `sus` (beats, default 8), `tempo` (the file's; 0: the clock's), `stretch` (the whole file over `sus` beats, pitch kept), `back` (backwards, ending at `pos`) | `at`: when it starts to sound (Unix time). Plays a file once as `loop(path, pos, sus=…, tempo=…)` or `stretch(path, sus=…)` would in a set (sample editor) |
| `find_sample` | `name` (as in `loop("…")`) | `path`: the file `loop(name)` plays, found by Renardo's own search; `""` for none |
| `play_synth` | `synth`, `args: {name: number}` | Plays one note of the synth as a preview. All previews use the hidden player `_ide_preview`, which stops by itself |
| `stop_preview` | – | Fades out the preview that sounds now (50 ms); a new preview does the same |
| `players` | – | `players: [{name, synth, playing, line_number, attrs: {name: repr}}]` (each `repr` cut at 80 characters) |
| `set_value` | `target` (slider id), `value` (number) | Moves the variable behind `slider(…)`. The IDE adds `_id="…"` to every `slider(value, min, max)` it runs; the same id gives the same variable again |
| `set_attr` | `player`, `attr`, `value` (number) | As `p1.lpf = 300`, without running code |
| `player_values` | `player`, `attrs: [name]` (at most 32) | `values: {attr: number or null}`: what the attributes are now (`Player.now`: the note being scheduled, a `var` at this beat), for knobs that follow a `var` or a pattern. `LookupError` if there is no such player |
| `player_action` | `player`, `action: "stop" \| "stop_at_bar" \| "mute" \| "mute_on" \| "mute_off" \| "solo"` | `mute` and `solo` toggle, `mute_on` and `mute_off` set. A mute puts `amplify` to 0 and keeps the value before. To start a player, the IDE runs its line |
| `stop_all` | – | `Clock.clear()` |
| `panic` | – | `Clock.clear()` and `Server.freeAllNodes()` |
| `restart_players` | – | `players: [name]`: starts the players again that played before the last `stop_all` or `panic`, with their last `>>`, at the next bar as any `>>`. One that plays already stays as it is. What was set on its own after the `>>` (`p1.lpf = …`, `p1.every(…)` on a line of its own) does not come back |
| `cue` | `players: [name]`, `on: true \| false \| null` (`null`: each the other way). Besides players: `"@keyboard"` (the live keyboard), `"@input"` (the monitor of the looper's input), `"@preview"` (the browser's previews) | A cued player plays to the cue output instead of 1/2. If it plays already, it changes at the next bar (the same player, no restart), else at once. A cued player that stops is no longer cued; `@preview` stays |
| `cue_stop` | – | `stopped: [name]`: stops all cued players |
| `cue_config` | `out` (first channel of the cue pair, **0-based**, default 2 = channels 3/4), `volume` (0–2) | Volume and limiter of the cue pair |
| `load_synth` | `name`, `code` (a SynthDef of exactly that name) | `message`, once the server has the def. `error.type: "SynthError"` if the name does not fit or is Renardo's (`pluck`), or if the def is not there after 8 seconds (sclang's error is in the log then). Registers the synth as Renardo's `LiveSynthDef`: `p1 >> name()` plays it |
| `load_synths` | `folder` | `names`: loads every `.scd` in it in the background; each result comes as an event `synth_loaded`. The IDE sends it for JamCoder's own synths and for the user's folder |
| `load_table` | `buf`, `values`, `offset`, `total` | Puts numbers into buffer `buf` of the server (made new for `total` numbers at `offset` 0; the parts come in order). The result comes as the event `table_loaded` |
| `record` | `path` | `recording`, `time` (wall clock at start or stop, to lay the sound under a video). With a `path`, SuperCollider records the sum (bus 0, two channels) there as a 32-bit float WAV; `""` stops |
| `shutdown` | – | `released`: whether a `keepalive_fd` was closed. Renardo then ends by itself |
| `subscribe` | `events: [name]`, `spectrum: [player]`, `scope: [player]` (whose sound the events of the same names bring; nobody else's is measured; `"d1+d2"` is the sum of these players), `level: [sum]` (sums whose level comes with `levels`) | `events`: the choice now; it replaces the one before. Without a `subscribe`, all events come except `notes`, `osc`, `levels`, `spectrum` and `scope`. The IDE asks for `osc` only while the OSC stream is shown, for `spectrum` and `scope` only while a tab shows such a picture, for `levels` only while a view with meters is |
| `midi_ports` | – | `ports`: names of the MIDI inputs, without JamCoder's own ports (python-rtmidi, sclang); empty without mido. Nothing is opened |
| `midi_roles` | `roles: {port name in lower case, without ALSA's numbers: role}`. A role is `keyboard`, `midi` (its controls only in code, `jcmidi.cc(n)`), or the modes of a device with a device file, joined by `+` in this order: `Mixer`, `Player`, `Controls`, `Launcher` (`"Mixer + Player + Controls"`) | The agent starts the devices itself once they are plugged in, unless code reads that port already. If a role changes, the device JamCoder started for it closes. `keyboard` sets the keyboard's port. Every connected device then tells its mode (event `nav`, action `device`), also to an IDE that has just connected. Device files: [devices.md](devices.md) |
| `midi_monitor` | `on` | While on, the agent opens every MIDI input a second time, beside the device that reads it, and tells what it sends as `midi_heard`. The IDE turns it on while the settings are open |
| `midi_out` | – | Loads the routing that `midi_out(…)` gave last in the set (else SuperCollider's own output, as Renardo has it); sent after every start. sclang loads a file for it that replaces Renardo's `OSCFunc` for `/foxdot_midi` with an `OSCdef` of its own: per channel an output found by a part of its name (only letters and digits count), no note twice. A name that does not exist is logged with the outputs there are; its channels stay silent |
| `keyboard_port` | `name` (part of a port name; empty: a Keystation, else the first other input) | A running `LivePlay` connects to it at once. `port_name=` in live code goes first |
| `keyboard_note` | `note` (MIDI), `velocity` (1–127), `on` (true: key down) | Answered in the reader thread, so it is fast. Plays at once through `LivePlay`, without the clock; if there is none, the agent makes one |
| `keyboard_synth` | `synth` | The sound of the `LivePlay`, as `jckey.synth(…)` |
| `keyboard_fx` | `fx` (code: `lpf=800, room=0.4`; `""` for none) | Live effects on the keyboard's sound, as `jckey.set_fx(…)`. Those no longer named go back to the synth's values |
| `keyboard_hold` | `hold` | `true`: a note sounds while its key is down, then fades out within `jckey.release` seconds; `false`: the synth's own length (`sus`) |
| `keyboard_arp` | All optional. `settings`: `on`, `pattern` (`up`, `down`, `up-down`, `random`, `played`, `chord`, or a riff: `disco`, `alberti`, `ballad`, `tresillo`, `pedal`, `zigzag`, `trance`, `acid`), `rate` (`1/4`, `1/4T`, `1/8`, `1/8T`, `1/16`, `1/16T`, `1/32`), `octaves` (1–4), `gate` (0.05–1 of the step), `swing` (0–1: every second step later by up to half a step), `velocity` (`played`, `fixed`), `latch`. `sources`: `{"rate" \| "gate": code of a control; "" lets go}`. `handover`: the name of a player just started | With `handover` also `beat`, the player's first beat. Held keys play as an arpeggio on the clock's grid; the first key waits 30 ms for the rest of its chord, then for the next step (one just passed still plays). With a handover the arpeggiator plays up to `beat`, then the player; keys still held stay silent until pressed again |
| `keyboard_record` | `action: "start" \| "stop" \| "cancel" \| "toggle"`, optional `click` (default true: a `blip` on every beat of the count-in, higher on the one) | `start`: `start` (beat), `beats_per_bar`; it records from the next bar (one more if less than half a bar is left), before that is the count-in. `stop`: `notes: [{beat, note, velocity, length}]` in beats from the start, `bars` (whole bars), `beats_per_bar`, after an arpeggio also `arp`. Beats are the ones heard |
| `loop_record` | `action: "start" \| "stop" \| "cancel"`. For `start` optional `bars` (default 4, at most 64; 0: open until `stop`, at most 32), `channel` (input, 1 is the first as for `audioin`), `stereo` (this one and the next), `click` (count-in), `offset` (ms the recording starts later: the sound card's round trip) | `start`: `sample` (such as `rec/take3`, for `loop()`), `path`, `beats`; `loop_record` events tell how it goes. With `click` the take starts after one whole bar of count-in. Without it, it starts at the bar line before (at the next one if that is less than half a beat away); what was played before the recording could begin comes out of a ring buffer of the input's last seconds, which runs while the input is on. `stop`: `stopped`; the take ends at the bar line nearest the stop, after at least one bar. `cancel`: `cancelled` (false once the take's code runs). See `looper.py` |
| `loop_input` | `on`, `channel`, `stereo`, `gain` (factor), `monitor` (audible), `fx` (effects as code) | `ready`: it runs already. A synth reads the input times `gain` onto a bus pair of its own, where the looper records, and reports its level as `@input` in `levels`. With `monitor` it also goes to the output; with `monitor` and `fx` it is heard through the effects instead (a hidden player of `audioin`), and recorded dry. An error in `fx` comes back as the error of the request |
| `launcher` | `columns: [player]`, `lights: [[column, row, state, colour]]`; optional `device`, `members: {group column: [player]}` (a group's players as the text has them; they stand in until its line has run), `buttons: {tracks: {column: ["playing", "muted", "solo", "focus", "armed"]}, scenes: [row]}` (what stop and scene buttons with a light show), `dim` (light of a waiting clip: `dark`, `dim`, `medium`, `bright`) | The launcher's grid for a grid controller (`launch_grid.py`). `state` is `off`, `clip`, `starting`, `playing`, `partly`, `stopping` or `error`. Without such a controller it does nothing |
| `mixer_columns` | `columns: [player]`, optional `members` as for `launcher` | The launcher's columns as strips of the mixer view (`controllers/jcmix.py`), shared with every device that mixes. A strip leaves its player alone until it is moved |
| `mixer_levels` | `levels: {name: [fader place 0…1, pan −1…1]}` | The mix of a set from its line `jcmix.levels(…)`, by player or group. A name without a column gets its level once the column comes |
| `mixer_input` | `strip`, `kind`, `value`. Kinds: `vol` (fader place 0…1), `pan` (−1…1), `S` (stop or start now), `R` (the same at the bar), `master` (fader place 0…1), `master_pan` (−1…1). `S` and `R` need no value; for the master the strip does not count | Volume goes through `amplify`, pan through `pan`, nothing into the code. The master scales the whole output and shifts its balance (`meters.py`) |
| `master_source` | `code` (the control as live code names it: `jckey.cc(7)`, `jcmidi.cc(21)`, `apf[1]`; `""` for none) | The agent follows the control with the master. A name the set has not made yet is looked for again every second; a syntax error is an error |
| `device_steps` | `launcher`, `mixer` (`page` or `column` each) | What the arrows of a grid controller (`launcher`) and the bank buttons of a device with controls (`mixer`) move by. The IDE sends it on a change, and again every few seconds for devices plugged in later |
| `instrument_page` | `player` (the one shown, `""` for none), `values: {fader: […], knob: […]}` (0…1 or `null`, slot 1 first), `mode` (`player`: the page of the player view, slot 1 the volume and pan; `controls`: the page of the controls), `page` | What the controls of the devices stand for in this mode now, for soft takeover. Another player or page starts the takeover anew; the same page again leaves a control that has caught its value caught, as the values are the echo of its own move |
| `controller_control` | `kind: "fader"`, `strip`, `value` (0…1), optional `device` (its `name`; default: the one shown) | Moves a fader of a grid controller, as on the device. `LookupError` without a controller |
| `controller_button` | `button` (`"pad 3 2"`: column and row, `"track 3"`, `"scene 2"`, `"shift"`), `pressed` (default true), optional `device` | As the button on the grid controller |
| `controller_learn` | optional `cancel: true`, optional `device` | Every device that can learn listens, the keyboard too; the first one moved answers, the others stop. The reply comes only then: `kind` (`"cc"`, `"note"` or `"fader"`), `number`, `control`: its name in live code, such as `"apf[2]"`, `"jckey.cc(7)"`, `'jcmidi.cc(21, "nanoKONTROL2", ch=2)'` or `"jcmidi.note(36)"` (with the device if several are there, with the channel if it is not 1 or the number came on several). After 20 seconds `error.type: "Timeout"`; a new request or `cancel` answers the old one with `"Cancelled"` |

## Events

From the agent to the IDE.

| event | Fields | When |
| --- | --- | --- |
| `notes` | `items: [{player, synth, n, sec, pitch, beat, parts, file}]`, `latency`. `n`: the player's event counter (`event_n`); in a pattern, element `n` modulo its length sounds. `sec`: how long the note sounds, in seconds. `pitch`: MIDI notes (several for a chord); missing for sample players (`play`, `loop`). `beat`: where it is on Renardo's clock. `parts`: what went to SuperCollider for it, after random values and vars, `[[beats after the note, length in beats, what]]`, empty when silent; `what` is a MIDI note, a character of the play string, or for `loop` and `stretch` `[from second, rate]` of the `file` (rate 0: all of it). Of the hidden players only those in `protocol.NOTED_HIDDEN` send notes (`_jcbeat`, `_jcroll`: the previews of the beat editor and the piano roll, for their playheads) | Collected, at most every 30 ms or so; only when subscribed |
| `osc` | `items: [{t, ahead, lines}]`, `dropped`. What Renardo sends to scsynth, a line per OSC message (bundles unpacked, numbers to 4 digits), such as `/s_new pluck 1001 0 1 freq 261.6`. `t`: when it was sent (`time.time()`); `ahead`: how far ahead the bundle is scheduled, else `null`; `dropped`: messages beyond 2000 per packet | Collected, every 100 ms or so; only when subscribed |
| `levels` | `levels: {player: [peak, rms]}`, the loudest values since the last time; also `"@master"` (the sum after the master; its third value says how alike left and right are: 1 the same, 0 unrelated, −1 opposite, missing in silence) and `"@input"` (the looper's input). Only names with new values | About 20 times a second; only when subscribed. While subscribed, every note is tapped onto a bus of its player, which a synth measures (`meters.py`) |
| `spectrum` | `spectra: {player: [0..100, …]}`: how loud each of 24 bands is now, 40 Hz to 16 kHz, the lowest first, evenly spaced in pitch; 0 is -72 dB, 100 is -12 dB. Only the players named in `subscribe`, and only those with new values | About 20 times a second; only when subscribed. Measured as `levels`, by a synth of its own per player |
| `scope` | `waves: {player: [-100..100, …]}`: two periods of the sound now as 128 values, from the same place in the wave each time, scaled to its own peak; silence is all 0. Only the players named in `subscribe`, and only those with new values | Up to 20 times a second; only when subscribed. Measured as `spectrum` |
| `clock` | `bpm`, `beat` (**0-based** in the bar), `bar` (1-based), `beats_per_bar`, `latency`, `scale` (name of `Scale.default`, `""` without one), `scale_steps` (its semitones), `root` (`Root.default` in semitones). The three scale fields are missing when they cannot be read (another tuning) | At every beat; the clock runs `latency` seconds ahead of the sound |
| `players` | `players: [{name, synth, stopping, muted, solo, cued}]`, only those that play; `muted: [name]`: muted players that do not play now (a mute lasts over stopping and running again); `cued: [name]`: all that is cued, `"@keyboard"`, `"@input"` and `"@preview"` included | On a change (looked at every 200 ms) |
| `server` | `avg_cpu`, `peak_cpu`, `synths`, `ugens` | About every second (scsynth's `/status.reply`) |
| `log` | `level`, `text` | When there is something to say; only the agent's own messages. Without an IDE they go to stdout as `[caw-agent] …` |
| `synth_loaded` | `name`, `ok`, `message` | After every `.scd` of `load_synths` |
| `table_loaded` | `buf`, `ok`, `message` | When the last part of a `load_table` is in the buffer, or on an error |
| `keyboard` | `present`, and while there is a `LivePlay`: `port`, `connected`, `synth`, `hold`, `transpose`, `pressed` (keys down now, MIDI and IDE), `recent` (the last notes), `played` (how many), `recording` (`""`, `"armed"` during the count-in, `"on"`), `recorded` (notes of the recording so far), `fx` (`{name: value}`), `dock` (as for `controller`), `arp`: the settings of `keyboard_arp` and `steps: [[notes], [velocities]]` (what the held chord gives), `phase` (step `i` sounds on grid step `i - phase`, counted in `rate` from beat 0), `sources` | On a change, at most every 60 ms or so |
| `recorded` | `notes`, `bars`, `beats_per_bar` as for `keyboard_record`; after an arpeggio also `arp: {rate, swing}` (`rate` in beats per step) | Whenever a keyboard recording ends; the IDE puts it into the code as a player |
| `midi_heard` | `port` (the input's key as in the roles), `name` (its full name), `text` (`"cc 74 = 64"`, `"note 36 ch 10"`, `"note 36 off ch 10"`, `"pitch wheel 512"`, `"program 3"`, `"pressure"`, `"in use"`; the channel only if it is not 1) | Only while `midi_monitor` is on; at most every 0.1 s per input, without clock and active sensing |
| `loop_record` | `state` (`armed`, `recording`, `last_bar`, `done`, `failed`, `cancelled`), `sample`, `path`; except for `failed` and `cancelled` also `beats`, `start`, `end` (beats as heard), `bar` (beats per bar); for `last_bar`, `late: true` if the end has passed already (the loop joins at the next bar); for `failed`, `message` | `last_bar` comes at the start of the take's last bar: now the IDE puts `l1 >> loop("rec/take3", dur=16)` into the code and runs it, so that the player starts on the first beat after the take. It plays from the recording's buffer; the file is written afterwards (`done`) |
| `launch` | `pad: [column, row]`, `track: column`, `scene: row` (row 1 at the top) or `stop_all: true`; `other` (shift held), `device` (its `name`, `""` from code), `action` (for a track button of a device with soft keys: `stop`, `solo`, `mute`, `arm` or `select`; `arm` arms the column for the looper) | At every press of a pad, stop or scene button of a grid controller, and from `jclaunch` in code. The IDE runs the clip, stops the column or starts the row |
| `controller` | `present`, `name` (unique, such as "APC mini mk2", "… 2" for a second one). With `present: true` also `device`, `kind` (`"grid"`), `connected`, `port`, `dock` (`true` docked, `false` a window of its own, `null` as the IDE likes: `dock=` in code), `faders` (0…1), `shift` (held), `columns` (the players of the columns), `offset` (`[first column, first row]` shown, **0-based**), `layout` (`columns`, `rows`, `tracks`, `tracks_at` `"bottom"` or `"top"`, `scenes`, `shift`, `faders`, `master`), `bound` (`{column: name}` bound in code), `mixer` (false: its faders mix nothing and are free, `apf[1]` …), `mode` (`mixer`, `player`, `controls` or `launcher`: what its faders do) | One per grid controller (APC mini, Launchpads, device files with a `launcher` part), on a change and once after every new connection, the one made last at the end; `present: false` when it goes. Devices without pads send none: the mixer, player and controls views show them |
| `mixer` | `columns: [{strip, name, players, vol, pan, playing, stopping, pending, device}]` (only columns with a name; `device`: the device strip that mixes the player, else `""`), `bound: {"3": "drums"}` (what `jcmix` binds in code; the other strips follow the text), `master: {level, pan, source}` | On a change, once the IDE has sent columns |
| `instrument` | `mode` (`player` or `controls`), `control` (`fader`, `knob`), `slot` (1–8, up to 16 on a device with 16 columns), `value` (0…1), `device` | A control of a device in this mode moved, after its takeover. The IDE writes the value into the line of the player shown, or of the player the control belongs to (`jcctl.page(…)`) |
| `pickup` | `mode` (`player`, `controls`, `mixer`), `control` (`fader`, `knob`, `pan`), `slot` (in the mixer the number of the strip), `device` | A control caught its value in soft takeover; the IDE lights it up for a moment |
| `nav` | `action`, `mode` (`mixer`, `player`, `controls`, `launcher` or `""`), `column` (the player or column, else `""`), `device` (`"code"` from live code), `width` (only for `bank` and `width`). The actions are listed [below](#actions-of-nav) | A button of a device, a change of its mode or bank, or `jcpar` in code |

Notes are reported `latency` seconds before they sound. The IDE delays its highlights by that time.

## Actions of `nav`

| Action | Meaning |
| --- | --- |
| `mode` | The device changed its mode; the IDE shows that view |
| `device` | The device names its mode without changing the view: when it connects, when it goes (`mode` `""`), and after `midi_roles`. The IDE shows with it where the device works |
| `track_prev`, `track_next`, `page_prev`, `page_next` | Another player or page. In the mixer mode the device turns its banks itself |
| `bank` | In the mixer mode the device reaches the strips from `column` (**0-based**) on, `width` wide; the IDE shows that bank or a frame around it |
| `width` | Outside the mixer mode: the pages of the player view become `width` columns wide |
| `start`, `start_at_bar`, `mute`, `solo` | For the player in `column` |
| `record` | Starts or stops the keyboard recording |
| `loop` | Starts or stops a take of the looper |
| `focus` | From code, `jcpar.focus(b1)`: shows the player in `column` |
| `page_to` | From code, `jcpar.page(2)`: shows the page in `column` (1-based) |

## Security

- The server listens on `127.0.0.1` only. The token keeps other local programs from sending code.
- In a session over the network it is **not** the agent that talks to the network but the host's IDE. It decides which of the guests' requests it passes on.
