# Describe your own controller

JamCoder knows a controller from a **device file**: one small file that says which message each knob, fader, button and pad sends, and what it should do: mix, play Player or the controls, launch clips. You write it once, and you can give it to anyone with the same device. No settings dialog, no programming needed (Python is there if you want it).

This page walks you from an empty file to a controller that mixes, plays Player and launches clips. Every step works on its own: save the file, move a control, see what happens. At the end there is a reference of every field.

**What you need:** your controller plugged in, JamCoder running with sound, and a text editor (JamCoder itself will do).

## Where device files live

Put your files in the folder **`JamCoder/devices`** in your music folder (`~/Music/JamCoder/devices`, or `~/JamCoder/devices` without a music folder). Create the folder if it is not there. One device per file, named as you like, ending in `.json` or `.py`.

JamCoder brings files for the nanoKONTROL2, the APC mini mk2 and the Launchpad X and Mini MK3. Yours come first: a file of yours for the same device wins over JamCoder's.

**JamCoder reads the folder while it runs.** When you save a file, the devices that come from device files start anew within a few seconds, and the log (`F4`) says `[devices] a device file changed`. If the file has a mistake, the log says what and where, in plain words, and the device waits until you fix it.

Two files to start from are in `examples/devices/`: `my_controller.json`, a template for a mixer-like device with 8 columns, and `fader_box_16.json`, a home-made box with 16 columns.

## Step 1: give it a name and find its port

Start with the smallest file there is:

```json
{
  "device": "Fader Box",
  "port": "FaderBox",
  "controls": {}
}
```

- **`device`** is the name JamCoder shows.
- **`port`** is part of the name of the device's MIDI input. Open the settings, page *Devices*: every input plugged in is listed there with its name, for example `FaderBox:FaderBox MIDI 1 20:0`. Any part of it that no other device has is enough, often the device's name. Leave out the numbers at the end, they change.

Save it as `JamCoder/devices/fader_box.json`. On the settings page *Devices*, set the input to **device**, tick **player** and press *save*. Nothing moves yet, because the file says nothing about the controls. But the log should say `midi: FaderBox… as Instrument`. If it does not, `port` does not match the input's name.

## Step 2: find out what each control sends

Every knob and fader of a MIDI controller sends a *control change* (CC) with a number, 0 to 127. Buttons send a CC too, or a note. You need these numbers. The manual of the device often has a table. If not, ask the device itself.

The quickest way: open the settings, page *Devices*, and move a control. Beside your input's line it shows what came last, such as `cc 16 = 127` or `note 36 ch 10`: the kind, the number and, if it is not 1, the MIDI channel. Go through the controls one by one and write the numbers down.

Or let JamCoder write a control into your code:

1. Open Player (`F7`) with a player at the cursor.
2. Right-click any knob on screen (or press `Ctrl+L`).
3. Move the first knob on your device.

The line of the player now has `jcmidi.cc(16)` in it: your knob sends CC 16. It drives that parameter already, so you can stop here if all you want is a few knobs in code: `lpf=jcmidi.cc(16).hz(200, 8000)` works with any device set on the settings page *Devices*. (With a second device plugged in, learn writes `jcmidi.cc(16, "My Controller")`, the name from your file; a control on another MIDI channel than 1 gets `ch=` too.) Undo the line (`Ctrl+Z`) and go on.

Do the same with the second knob. Usually the numbers count up: 16, 17, 18 … Then the first fader, the first button of each row. Write them down.

A pad that sends notes is learned the same way and becomes `jcmidi.note(36)`. `jcmidi.learn()`, run in the editor, names in the log for 30 seconds everything you move, such as `note 60 (channel 1)` or `cc 74 (channel 1)`.

**MIDI channel.** If a row of controls sends on another channel than 1, add `"channel": 2` (1 to 16) to that row.

## Step 3: the controls

Now describe the controls, **row by row**. A row is a line of controls of one kind that go across the device: the knobs on top, the faders, the buttons below. Give each row a name of your choice:

```json
{
  "device": "Fader Box",
  "port": "FaderBox",
  "columns": 8,
  "controls": {
    "knob":  {"type": "knob",   "cc": [16, 17, 18, 19, 20, 21, 22, 23]},
    "fader": {"type": "fader",  "cc": {"first": 0, "count": 8}},
    "s":     {"type": "button", "cc": {"first": 32, "count": 8}}
  }
}
```

- **`columns`** is how many controls a row has across the device, usually the number of faders. It also sets how wide a page is in the mixer and Player (see below). Without it, 8.
- **`type`** is `knob`, `fader` or `button`.
- The numbers come as a list (`[16, 17, …]`), or, when they count up, as `{"first": 0, "count": 8}`. For steps other than 1 add `"step"`, for example `{"first": 0, "count": 8, "step": 2}` for 0, 2, 4 …
- `"cc"` for control changes, `"note"` for notes.

Save. The log stays quiet: the device now knows its controls, but none has a job yet.

## Step 4: Player

Player (`F7`) shows the player at the cursor: on the left its strip, then its parameters, a row of effects over a row of the synth's own. Tell JamCoder which of your rows work it:

```json
  "player": {"rows": ["knob", "fader"]}
```

The first row works the upper row of the view, the second the lower one. Each row must have as many controls as `columns` says.

Save, open Player, move a knob: the parameter on screen moves with it, and the value goes into your code.

The same rows work the **controls** (`Shift+F7`) when you tick **controls** too: the first row the knobs, the second the faders. A page there has 8 places per row; with `"columns": 16`, controls 9 to 16 work the next page. A control *picks up* a value only when it reaches it, so nothing jumps (soft takeover); the knob on screen flashes when it does.

**The page is as wide as your device.** With `"columns": 8`, column 1 is the player's strip and columns 2 to 8 are seven parameters; with `"columns": 16`, fifteen. On the page your device works, each control has a mark in its colour: K2 for knob 2, F2 for fader 2.

## Step 5: the mixer

In the mixer (`F6`) every player has a strip: pan, volume and buttons. Say which of your rows does what:

```json
  "mixer": {"fader": "fader", "pan": "knob", "start": "s"}
```

The jobs a row can have:

| Job | What it does |
| --- | --- |
| `fader` | the volume of the strip |
| `pan` | left and right |
| `start` | stops or starts the player now (`S` on screen) |
| `start_at_bar` | the same at the next bar (`B`) |
| `mute` | mutes and unmutes (`M`) |
| `solo` | solo (`◎`) |

Tick **mixer** for the input on the settings page *Devices*. Now your faders move the strips. With 8 columns, 8 strips are a **bank**; with 16, 16. The mixer shows the bank your device works; its dot in the page bar has the device's colour.

Ticked more than one mode? A button goes round them, which brings us to the next step.

## Step 6: buttons to move around

Some buttons don't belong to a column: they switch the mode, choose another player, turn a page or record. They go into `nav`:

```json
  "nav": {"mode": 46, "track_prev": 58, "track_next": 59, "page_prev": 61, "page_next": 62, "record": 45}
```

| Button | In the mixer | In Player | In the controls |
| --- | --- | --- | --- |
| `mode` | the next mode | the next mode | the next mode |
| `track_prev`, `track_next` | the previous or next bank | the previous or next player | |
| `page_prev`, `page_next` | | the previous or next page of parameters | the previous or next page |
| `record` | records the keyboard (as its space bar), lit while it records | the same | the same |
| `loop` | starts or stops a take of the looper (as `Shift+F11`) | the same | the same |

`mode` goes round the ticked modes in the order mixer, player, controls, launcher, and JamCoder shows that view. In *launcher* the controls mix if *mixer* is ticked, else they do nothing.

A plain number is a CC. For another channel write `{"cc": 46, "channel": 2}`.

**`focus`**: in Player, three buttons can act on the player shown, as the strip's buttons do. Give the number of the button to use:

```json
  "focus": {"start": 32, "mute": 48, "start_at_bar": 64}
```

**Lights.** If your device's buttons light up when they receive their own CC (the nanoKONTROL2 does, with *LED mode: external*), add `"lights": "cc"` and JamCoder lights the buttons of playing, muted and waiting players.

## Step 7: pads that launch clips

A grid of pads can launch the launcher's clips (`F8`): a column per player, a row per variation. This part is called `launcher`:

```json
  "launcher": {
    "rows": 8,
    "pads": {"note": {"first": 56, "column": 1, "row": -8}},
    "stops": {"note": {"first": 100, "count": 8}},
    "scenes": {"note": {"first": 112, "count": 8}},
    "shift": {"note": 122}
  }
```

- **`rows`**: how many rows of pads; `columns` (at the top of the file) says how many across.
- **`pads`**: the number of the pad at the **top left**, then how much it grows one pad to the right (`column`) and one pad down (`row`). On the APC mini the top left pad is note 56, the one right of it 57 (`column: 1`), the one below it 48 (`row: -8`). If your pads don't follow a rule, list them row by row from the top: `{"note": [[56, 57, …], [48, 49, …], …]}`.
- **`stops`**: a button per column that stops its player at the bar. `"stops_at": "top"` if they are above the pads (default `bottom`).
- **`scenes`**: a button per row, from the top, that launches the whole row.
- **`shift`**: held down, pads stop their player and the stop buttons mute (those that do not turn pages or choose a mode).
- **`faders`** with **`master`**: faders for the column's volume; `"master": true` makes the last one the master. **`free_name`**: what they are called in code when the device mixes nothing (`apf` gives `apf[1]` …).
- **`pages`** and **`page_buttons`**: more columns and rows than pads. With shift, stop button 5 can turn up, 6 down and so on: `{"5": "up", "6": "down", "7": "left", "8": "right"}`.
- **`channel`** (1–16): only messages on this channel count. The APC mini sends its own drum mode on channel 10; with `"channel": 1` those pads start no clips. Without it, every channel counts.
- **`mode_buttons`**: with shift, stop buttons that choose the mode: `{"1": "mixer", "2": "pan", "3": "controls", "4": "player"}` (`pan`: the mode *mixer*, the faders on the strips' pan, the master fader on the master's). A mode that is not ticked is left alone. A stop button cannot both turn pages and choose a mode.
- **`soft_keys`**: with shift, scene buttons that say what the stop buttons do from then on: `{"1": "stop", "2": "solo", "3": "mute", "4": "arm", "5": "select"}`. In `arm` a free pad records a loop into its place. **`stop_all`**: the scene button that, with shift, stops every column (`8`). **`device_keys`**: scene buttons the device uses itself with shift (the APC's drum and note mode: `[6, 7]`). **`button_lights`**: `true` when the stop and scene buttons light up with note-on, velocity 0 off and 1 on. **`mode_sysex`** and **`own_modes`**: when the device says by sysex that it left its clip mode (the APC's drum mode), JamCoder logs it and asks the device back with the same message ending in 0; when it is back, all lights go out again.

Tick **launcher** for the input. The pads always launch, whatever the mode. The faders follow it: in *mixer* and *launcher* they mix (only if *mixer* is ticked; without it they are free in code as `free_name`), in *player* they are Player's fader row (fader 1 is the volume, as in Player), in *controls* the controls' fader row. A `master` fader stays the master. The pads light up in the clips' colours: green while a clip plays, blinking while it waits for the bar. The colours are those of the palette that Akai's and Novation's pads share. If yours light differently, step 8 helps.

Pads and their buttons may send notes or CCs. The rows for the mixer, Player and `nav` read **CCs only** for now; if your buttons send notes, the log tells you so.

## Step 8: Python, for what numbers can't say

Some devices need more: a message that puts them into the right mode, or their own way of lighting a pad. Write the file in Python then: a `.py` file with the same description as a dict called `DEVICE`, and up to three functions next to it.

```python
DEVICE = {
    "device": "My Pads",
    "port": "MyPads",
    "columns": 4,
    "launcher": {"rows": 4, "pads": {"note": {"first": 60, "row": -4}}},
}

def light(state, colour):
    """How to light a pad: (velocity, MIDI channel 0-15)."""
    if state == "playing":
        return (127, 0)
    if state == "starting":
        return (127, 1)     # this device blinks on channel 2
    return (0, 0)

def start(device):
    """Once it is connected."""
    device.sysex(0x00, 0x20, 0x29, 0x02, 0x0C, 0x0E, 0x01)

def pad(column, row):
    """The message of a pad, row 1 at the top, as ("note", n) or ("cc", n)."""
    return ("note", 48 + (4 - row) * 4 + column - 1)
```

`light` gets one of the states `off`, `playing`, `partly` (only some of its players play), `starting`, `stopping`, `clip` (there, not playing) and `error`, and the clip's colour name (`red`, `orange`, `yellow`, `lime`, `green`, `mint`, `cyan`, `sky`, `blue`, `purple`, `magenta`, `pink`, `white`). `start` can send a sysex (`device.sysex(...)`, without `F0` and `F7`). `pad` replaces the rule in `pads`.

JamCoder's files for the Launchpads are written this way; `src/jamcoder_agent/controllers/devices/launchpad_x.py` is a whole one.

## When something does not work

| You see | It means |
| --- | --- |
| no `midi: … as …` in the log | `port` matches no input, or the input is not set to *device* |
| `[devices] fader_box.json: not JSON (…)` | a comma or a quote is missing; the message says the line |
| `… mixer fader: fader has 7, columns says 8` | a row is shorter or longer than `columns` |
| `… no control row 'faders' (rows: knob, fader, s)` | a job names a row that is not under `controls` |
| `… sends notes; … CCs only` | a button row that sends notes is used for the mixer, Player or `nav` |
| controls move nothing on screen | the mode is not ticked: *player* for Player, *controls* for the controls, *mixer* for the mixer |
| values jump nowhere until you move far | soft takeover: the control catches the value when it gets there |

## Share it

A device file holds nothing from your computer. Put a line into `about` saying what the device is and how it has to be set up (a mode, a preset), and pass the file on. Someone with the same device copies it into their `JamCoder/devices` and sets the input to *device* with its modes. Files for new devices are welcome in JamCoder itself.

## Reference

### The whole file

| Field | Required | What it is |
| --- | --- | --- |
| `device` | yes | the name JamCoder shows |
| `port` | | part of the MIDI input's name; without it, `device` |
| `about` | | free text for whoever gets the file |
| `columns` | | controls across, the width of a bank and a page, 1 to 64; default 8 |
| `controls` | | the rows of controls, by name |
| `player` | | `{"rows": [row, row]}`: the rows that work Player and the controls |
| `mixer` | | job → row: `fader`, `pan`, `start`, `start_at_bar`, `mute`, `solo` |
| `nav` | | button → number: `mode`, `track_prev`, `track_next`, `page_prev`, `page_next`, `record`, `loop` |
| `focus` | | button → number: `start`, `mute`, `start_at_bar` for the player shown |
| `lights` | | `"cc"`: the buttons light when they receive their CC |
| `launcher` | | pads, see below |

### A row of controls

| Field | What it is |
| --- | --- |
| `type` | `knob`, `fader` or `button` |
| `cc` or `note` | a list `[16, 17, …]`, a number, or `{"first": 16, "count": 8, "step": 1}` |
| `channel` | 1 to 16; default 1 |

### `launcher`

| Field | What it is |
| --- | --- |
| `rows` | rows of pads; default 8 |
| `pads` | `{"note" or "cc": {"first": top left, "column": to the right, "row": down}}`, or a list of rows from the top |
| `stops`, `stops_at` | a button per column, `bottom` or `top` |
| `scenes` | a button per row, from the top |
| `shift` | one button |
| `faders`, `master` | faders from the left; `true`: the last one is the master |
| `free_name` | the faders' name in code when the device does not mix; default `fader` |
| `pages`, `page_buttons` | pages each way (default 4); stop button number → `up`, `down`, `left`, `right` |
| `mode_buttons` | stop button number → `mixer`, `pan`, `player`, `controls`, `launcher` (with shift) |
| `soft_keys` | scene button number → `stop`, `solo`, `mute`, `arm`, `select` (with shift) |
| `stop_all` | scene button that stops all (with shift) |
| `device_keys` | scene buttons the device uses itself (with shift) |
| `button_lights` | `true`: stop and scene buttons light (velocity 0 / 1) |
| `channel` | 1–16: only this MIDI channel counts |
| `mode_sysex` | the sysex bytes (without `F0`) a device sends when it changes its own mode; the byte after them is the mode, 0 its clip mode |
| `own_modes` | the names of those modes, by that byte: `{"0": "clip", "2": "drum"}` |
| `leave_modes` | those modes JamCoder asks the device out of at once (`[2]`) |
| `lights`, `colours` | state → `[velocity, channel]`; colour name → velocity, to change the palette |

### Python files

`DEVICE` as above, and optionally `light(state, colour)`, `start(device)` and `pad(column, row)`.

### A whole example with 16 columns

```json
{
  "device": "Fader Box 16",
  "port": "FaderBox",
  "about": "A home-made box: 16 knobs over 16 faders, 16 buttons below, 4 buttons to move around. Everything on MIDI channel 1.",
  "columns": 16,
  "controls": {
    "knob":   {"type": "knob",   "cc": {"first": 20, "count": 16}},
    "fader":  {"type": "fader",  "cc": {"first": 40, "count": 16}},
    "button": {"type": "button", "cc": {"first": 60, "count": 16}}
  },
  "mixer": {"fader": "fader", "pan": "knob", "start": "button"},
  "player": {"rows": ["knob", "fader"]},
  "nav": {"mode": 100, "track_prev": 101, "track_next": 102, "page_next": 103}
}
```

With the modes *mixer*, *player* and *controls*: 16 strips per bank in the mixer, 15 parameters per row in Player, two pages of the controls at once; button 100 goes round them.
