# JamCoder – User Manual

JamCoder is a live coding music editor. It plays [Renardo](https://renardo.org/). You write code, start it with one key and see in the text what is sounding. This manual walks through the main moves. Every key is also in the menus; `Ctrl+P` opens the list of all commands, Help > Keys the list of all keys.

The pictures are made offline, dressed as a session with Renardo and the devices plugged in. `scripts/headless.sh .venv/bin/python scripts/manual_shots.py` takes them again.

## Contents

1. [Install and start](#1-install-and-start)
2. [The window](#2-the-window)
3. [Playing code](#3-playing-code)
4. [Controlling players](#4-controlling-players)
5. [Help while writing](#5-help-while-writing)
6. [Changing numbers live](#6-changing-numbers-live)
7. [Browser for samples, synths, effects, scales](#7-browser-for-samples-synths-effects-scales)
8. [Controller and keyboard](#8-controller-and-keyboard)
9. [Projection](#9-projection)
10. [Files, scenes and versions](#10-files-scenes-and-versions)
11. [Playing together](#11-playing-together)
12. [Settings](#12-settings)
13. [When something does not work](#13-when-something-does-not-work)
14. [Keys at a glance](#14-keys-at-a-glance)

## 1. Install and start

**Renardo first.** JamCoder makes no sound by itself: it needs Renardo and SuperCollider. [renardo.org](https://renardo.org/) explains their installation step by step for every system. With Renardo you also have the Python that JamCoder needs (3.11 or newer, with tkinter).

**SuperCollider's extra UGens (sc3-plugins).** Some of Renardo's synths, such as `radio`, use UGens from the sc3-plugins. Without them those synths stay silent; the log names them after the start ("still missing: …"). The server part must be installed, not only the classes: on Debian and Ubuntu the package `sc3-plugins-server`, on other systems the sc3-plugins release for your SuperCollider version. Then quit JamCoder with Engine > Keep running on quit switched off, so that Renardo ends too, and start it again: the server loads plugins only when it starts.

**Then JamCoder.** Download the zip file `jamcoder-<version>.zip` from [github.com/tuxintrouble/jamcoder](https://github.com/tuxintrouble/jamcoder/releases) (Releases), unpack it where the folder can stay, and start the install script in it:

| System | Start |
| --- | --- |
| Windows | double-click `install.bat` |
| macOS | double-click `install.command` |
| Linux | `./install.sh` |

The script creates a private Python environment inside the folder, downloads what JamCoder needs (this takes an internet connection once), says what is still missing, and adds JamCoder to the start menu. After that, start JamCoder from the start menu or, on Linux, with `jamcoder` in a terminal.

**If JamCoder does not find Renardo.** JamCoder looks for the program `renardo` on the PATH and in the folders where pipx, pip and uv usually put it. If it is somewhere else, or was installed only after the terminal was opened, enter its full path in the settings (`Ctrl+,`, page *engine*, field *Renardo*) and choose Engine > Restart. To find it, type `where renardo` (Windows) or `which renardo` (macOS, Linux) in a new terminal. If that finds nothing on Windows, `dir /s /b %USERPROFILE%\renardo.exe` searches all your folders (it takes a while). Usual places:

| System, installed with | Renardo is in |
| --- | --- |
| Windows, pipx | `C:\Users\<you>\.local\bin\renardo.exe` |
| Windows, pip | `C:\Users\<you>\AppData\Local\Programs\Python\Python313\Scripts\renardo.exe` |
| Windows, pip --user | `C:\Users\<you>\AppData\Roaming\Python\Python313\Scripts\renardo.exe` |
| Windows, Python install manager (`py install`) | `C:\Users\<you>\AppData\Local\Python\pythoncore-3.15-64\Scripts\renardo.exe` |
| macOS, Linux | `~/.local/bin/renardo` |

Enter the program itself, not its folder. The arguments (settings, page *engine*, *advanced*) stay `--pipe`: `-m renardo --pipe` is only for when the path is a `python.exe`.

On Windows, pipx adds its folder to the PATH only for windows opened after `pipx ensurepath`; logging out and in again helps too.

To update, unpack the new version over the folder and run the script again. `python3 scripts/install.py --remove` takes the start menu entry out again; `--check` only looks and changes nothing.

| Command | What it does |
| --- | --- |
| `jamcoder` | starts JamCoder and Renardo |
| `jamcoder my_set.py` | opens a file right away |
| `jamcoder --offline` | without Renardo and without sound, for trying things out and writing |
| `jamcoder --theme retro --projection` | picks a theme and opens the projection window |

**Linux: crackles and latency.** If the sound crackles, or a MIDI keyboard answers late, see "Linux: crackles and latency" in section 13.

On start JamCoder looks for a Renardo still running from the last session and connects to it again. If there is none, it starts Renardo itself. The state is at the bottom right of the status line.

For the newest fixes and features before they are released: `git clone https://github.com/tuxintrouble/jamcoder.git`, then `python3 scripts/install.py` in that folder (Windows: `py scripts\install.py`). `git pull` updates it; restart JamCoder, and Renardo too (Engine › Restart). If an update needs a new library, run the script again.

## 2. The window

![The main window](images/window.png)

- **At the top** are the menus and the tabs with the open files.
- **Left of the text** is the player strip: channel number, state and the switches `S`, `M`, `B` for each player (section 4).
- **In the middle** is the editor. What is sounding is highlighted in the text.
- **At the bottom** (or at the right, View > Arrange) is the console with Renardo's messages (`F4` shows and hides it; in the picture it is hidden), with a `clear` button, and, if you want it, the OSC stream (`Shift+F4`), at first at the right.
- **Below**, when it is shown, is the controller panel: the nanoKONTROL2, a pad controller such as the APC mini, or your own controller, mirrored on screen (section 8). With several devices docked there, each has a tab. `F6` (or View > Controller) shows and hides it; it does not appear by itself when your code imports or creates a controller, and JamCoder remembers your choice for the next start.
- **At the very bottom** is the status line, in two lines. At the left CPU and RAM (below them SuperCollider's load), MIDI and the keyboard: a click on *midi* shows or hides the controller, a click on *keys* opens the keyboard. At the right tempo and bar, the `panic` switch, and the state of the connection with the last message below it. In a narrow window MIDI and keyboard give way first.

View > Arrange sets where the console and the OSC stream sit: at the bottom, at the right or in a window of their own. *Controller in a window* and *Keyboard in a window* there take a device out of the dock or put it back.

An empty editor shows the most important keys until you type the first letter.

## 3. Playing code

A **block** is everything between two blank lines. Put the cursor into it and press a key:

| Key | What it does |
| --- | --- |
| `Ctrl+Enter` | run the block |
| `Alt+Enter` | run only the line |
| `Ctrl+Alt+Enter` | run the block at the next bar |
| `Ctrl+↓` / `Ctrl+↑` | to the next / previous block |
| `Ctrl+.` | stop everything |
| `Ctrl+Shift+.` | panic: stop and end all sounds at once |

The block flashes when it runs. On an error its line is marked, and the message appears in the status line and in the console.

**Slots.** A comment `# [1]` anywhere in a block puts the block on slot 1; `# [3 chorus]` gives it a name too. `Alt+1` … `Alt+9` and `Alt+0` (slot 10) run that block from wherever the cursor is. A block with players runs at the next bar, so blocks pressed one after the other start and change together; a block without players (`Clock.bpm = 140`) runs at once. The editor goes to the block and it flashes, as if you had pressed `Ctrl+Enter` there.

```python
# [1 drums]
d1 >> play("x-o-")
d2 >> play("--[--]-", amp=0.6)

b1 >> bass([0, 0, 3, 4], dur=1/2)  # [2]
```

While a player runs, the step that is sounding lights up in the text. That shows where the music is, even in long patterns.

New to Renardo? The [tutorial](tutorial.md) explains the ideas, from players and patterns to a jam with others. Help > Tutorials leads in short lessons from the first sound to the clip launcher and your own MIDI controllers. Help > Examples has finished pieces, Help > Cheat sheet an overview. Help > JamCoder on GitHub opens the project's page in your browser: new versions, the source and a place for questions.

## 4. Controlling players

Every line that starts a player gets three switches at the left:

| Switch | Key | What it does |
| --- | --- | --- |
| `S` | `F8` | stop or start the player |
| `M` | `Ctrl+M` | mute and unmute |
| `B` | `Shift+F8` | stop or start at the next bar |
| – | `Ctrl+Shift+M` | solo |

The dot in front shows whether the player runs. The number is its channel on the controller.

`once(p1)` below a player line plays the player's next event one time, then stops it; the sound rings out. For a sample or loop that should not repeat, also as a launcher pad (snippet `once`). `once(p1, now=True)` does not wait for the bar (a pad with it fires at once) and ends what `p1` still sounds from its last `once`, as a sampler's pad retriggers; `cut=False` lets the sounds overlap.

`Ctrl+/` comments the lines out or back in. Players of these lines stop when you do. To work on the text only, turn that off in the settings (editor page, "comment out").

## 5. Help while writing

![Completion](images/completion.png)

- **Completion:** The list opens by itself at the first letter you type (Settings: after 1–3 letters, or off). `Ctrl+Space` opens it any time, a blank closes it. It knows synths, parameters, effects, scales and free player names. `Tab` or `Enter` takes the highlighted entry (`Enter` on a word that is already complete starts a new line), `Esc` closes the list.
- **Help for a word:** `F1` explains the word under the cursor. Resting the mouse on it does the same.
- **Inspect a pattern:** `Alt+I` shows the first values of a pattern without playing anything.
- **Snippets:** `Ctrl+K` inserts building blocks; below the list you see the code of the one chosen. `Tab` jumps through their gaps. Code > Snippets > New snippet makes your own.
- **Banner:** Code > Insert banner puts a large heading into a comment, to structure long sets.
- **Find and replace:** `Ctrl+F` and `Ctrl+H`, on with `Ctrl+G`. `Alt+G` goes to a line.
- **Bookmarks:** `Ctrl+B` sets or removes one, `F7` jumps to the next.
- **Duplicate a block:** `Ctrl+D`. Indent selected lines with `Tab` or `Ctrl+I`, back with `Shift+Tab` or `Ctrl+Shift+I`.

The status line warns when something is wrong, for example an unknown synth.

## 6. Changing numbers live

![A slider at a number](images/slider.png)

- **In steps:** Put the cursor on a number and press `Alt+↑` or `Alt+↓`. If the player runs, you hear the change at once.
- **Slider:** `Ctrl+E` or `Ctrl`+click opens a slider at a parameter such as `lpf=800`, also on a number in its list or pattern: `lpf=[400, 1200]`, `amp=var([0.5, 1], 4)`, `pan=P[-1, 1]`. Drag it with the mouse or use the arrow keys.
- **MIDI learn:** Press `Ctrl+L`, then move a knob or fader on any controller that can learn: the nanoKONTROL2 (`nkp`, `nkf`), the free faders of an APC mini without its mixer (`apf[1]` … `apf[9]`), or a knob of the MIDI keyboard (`kb.cc(7)` for the Keystation's volume). That control replaces the number in the code. Where a device came from its role and has no name in your code, JamCoder gives it these names, as long as your set does not use them.

## 7. Browser for samples, synths, effects, scales

![The sample browser](images/browser.png)

`F2` opens the browser at the tab it showed last: samples, synths, effects or scales. The Tools menu opens each one directly. Inside it, `Ctrl+Tab` and `Ctrl+Shift+Tab` (or `Ctrl+PageDown` and `Ctrl+PageUp`) step through the tabs, `Ctrl+1` to `Ctrl+4` go to one directly. Every tab has the same row at the top: a search, `favourites` (show only those), `★` (mark or unmark the one chosen), `play` (listen first; also the space bar; a new one ends the last), `stop` (ends what plays; closing the browser does too) and `insert` (at the cursor). Choosing an entry, with the mouse or the arrow keys, shows it but plays nothing; the space bar plays it, `Enter` inserts it, a double click too. The list has the keys as soon as a tab opens; from the search, `↓` or `Enter` goes into it, and in the samples tab `→` and `←` go between characters and files. Effects and scales have nothing to play. Synths are found by name or parameter, effects also by what they do, scales by name or semitones. A synth goes in as a new player, an effect as `name=default`, a scale as `Scale.default = Scale.name`.

The samples tab lists the characters of a play string first, then the folders `loop()` plays from: Renardo's loops, the sample folders set in the settings, and the JamCoder sample pack with its subfolders. Your own samples (bounced ones, those of your own folders) stand out in the accent colour and in italics, under their character too. The search finds characters, descriptions, folders and, from two letters on, file names. `insert` puts in `play("x", sample=n)` for a character and `loop("folder/name")` for a file of a folder; on an empty line a new player `l1 >> loop(…)`. A right click on a character or a file and *open folder* opens your file manager in the sample's folder, with the file selected where the system can do that.

**Sample packs.** Renardo's samples are pack 0, the JamCoder pack is pack 1; `spack` picks the pack and `sample` counts from 0 in each: `play("x", spack=1, sample=0)`, also as a pattern (`spack=[0, 1]`). A pack has a folder per character as Renardo's does (`x/lower`, `x/upper`, `_/hyphen`); a character it lacks plays from Renardo's. More packs are folders `2_name`, `3_name` … next to Renardo's `0_foxdot_default` (`~/.config/renardo/samples` on Linux), as Renardo names them; should Renardo have a pack 1, the JamCoder pack takes the next free number. Renardo knows `spack` but does not act on it; JamCoder does, so a set with `spack` runs in Renardo alone too, with Renardo's pack. The browser numbers a pack's files `1·0`, `1·1` …, and `insert` writes `spack=` with `sample=`. Before packs, the JamCoder pack's files counted on after Renardo's; an old set's number past Renardo's files gets a hint in the log.

In the synths tab, a right click on a synth offers *open file* and *open folder*: the SuperCollider file (`.scd`) it is built from, in the program your system has for it, or its folder. Only look, do not change it there: the file belongs to Renardo's installation. Synths without a file (`play`, synths made in Python) have the entries greyed out. The effects tab has the same menu: *open file* shows the `.scd` Renardo writes for the effect at every start (so changes there do not last), *open definition* the Python file in which Renardo defines all its effects.

### Bouncing players into samples

`bounce(p1, dur=4, filename="loop.wav", path="x")` records what `p1` plays into a sample of exactly `dur` beats. Several players or a `Group` work too: `bounce(d1, d2, dur=8)`. The recording starts at the bar after next, so the tails of the bar before ring in. It always starts on the first beat of a bar, on a beat `dur` divides (`loop(name, dur=…)` starts its file on exactly those beats, so the loop lines up with what it was taken from), and, if the patterns come round within 32 beats, where they begin: a pad of four chords is recorded from its first chord. A player that is not playing is not bounced, and a bounce in which nothing played writes no file: a good file is never replaced by silence. It runs inaudibly beside the music: the audience hears everything as before, and the file holds only the players named. The log says when it starts and when the file is written.

A loop only joins up if what is bounced comes round in `dur` beats. A bass of three sixteenths (`[0, 2, 4]`, `dur=1/4`) repeats every 0.75 beats; four beats of it end in the middle and the loop jumps at its seam. The log then says so and which `dur` fits: `bounce: p1 repeats every 0.75 beats, not in 4: dur=3 loops seamlessly, dur=12 with the bar too`. Random patterns have no such cycle and get no hint. If a loop stumbles at its seam all the same, give `loop` a larger `dur` than the file, such as `loop("loops/beat", dur=32)` for 8 beats: the loop synth repeats the file by itself without a gap, and Renardo starts it again only every 32 beats (each start is a little off in time, see docs/renardo-internals.md).

The file goes to the JamCoder sample pack, `JamCoder/samples` in your music folder (`~/Music`, or as your desktop names it, such as `~/Musik`; without one `~/JamCoder/samples`; the variable `JAMCODER_SAMPLES` sets another folder). `path` says where inside it:

- A single character of a play string, such as `"x"` or `"-"`: the sample joins that character in the JamCoder pack, sample pack 1: `play("x", spack=1, sample=n)`.
- A folder name such as `"loops"`: `loop("loops/loop")` plays it.
- An absolute folder: the file goes there.

Without `filename` the file is named after the players and the time. The snippet `bounce` and the completion inside `bounce(` help with the arguments.

### Live input

`a1 >> audioin(dur=4, channel=1)` plays the first input of your audio interface as a player, with effects as on any other (`channel=(1, 2), pan=(-1, 1)` for two inputs). Each note is a stretch of the input. JamCoder crossfades the notes over 50 ms and sends them out in step with the input, so it sounds through; in Renardo alone it dips by up to 5 dB where two notes meet. Short notes get softer edges that way: for hard cuts, as in `dur=1/4`, set `fade=0.01`. With a microphone use headphones, or it rings. The input comes back late by two audio buffers (section 13, *Linux: crackles and latency*). The snippet `audioin` and Help > Examples > *Live input* help to start.

## 8. Controller and keyboard

![The controller below the editor](images/controller.png)

**nanoKONTROL2.** `F6` shows the controller at the bottom of the window, with or without the device; without one you work it with the mouse. Importing or creating the controller in code does not open it. In mixer mode every player has a channel with volume, pan and the buttons S, M, R. In parameter mode there are freely assignable controls on several pages. Which MIDI input is the nanoKONTROL2 is set on the settings' page *devices* (its role). Lesson 6 of the tutorials shows the setup in code.

**Any other controller.** For a controller with knobs, faders, buttons or pads, say in your code which number each control sends:

```python
mc = Controller("MiniLab")                 # part of the MIDI port's name
knobs = mc.knobs([74, 71, 76, 77])         # CC numbers, in the order of the device
hits = mc.pads(range(36, 40), channel=10)  # note numbers
l1 >> saw([0, 2, 4], lpf=knobs[1].hz(200, 8000), room=knobs[2].f(0, 1))
hits[1].press(lambda: d1.stop())           # something to do; .mute(b1) mutes and unmutes
```

The controller panel then shows a row for each group, with what each control drives; the mouse works its controls too. Knobs and faders are read like the nanoKONTROL2's: `.f(lo, hi)`, `.i()`, `.hz()`, `.amp()`, `.pan()`, `.oct()`, `.deg()`, `.choice([...])`, `.on_change(function)`. `mc.learn()` names in the log what you move (`cc 74 (channel 1)`), `mc.learn("knobs", 8)` takes the next 8 controls you move as `knobs` and shows the line to keep. `mc.save("my minilab")` keeps the groups as a profile in `JamCoder/controllers` in your music folder; `Controller(profile="my minilab")` loads it, and `Controller()` alone finds the device that has one. JamCoder brings a profile for the nanoKONTROL2 (its plain numbers, without mixer and pages); profiles of other devices are welcome. Lesson 8 of the tutorials goes through it. Lines you need in every set, such as `mc = Controller("MiniLab")`, can go into the startup code (settings, page *engine*).

**Akai APC mini mk2.** A grid of 8 × 8 pads that launches your blocks like clips:

```python
from apc_mini import ApcMini
apc = ApcMini()
```

![The APC mini on screen: a column per player, the clips that play lit](images/grid_window.png)

Every player gets a column, in the order the players first appear in the text, and its blocks fill the column from the top, one per row. Write the variations of a player one below the other, each a block of its own (a blank line between them), and they lie one below the other on the pads. A pad runs its block, as `Ctrl+Enter` would, at the next bar; the pad of the variation a player plays lights up, also when you ran it in the editor, and a pad that waits for the bar blinks. A block with several players spans their columns. A block without players joins only when it is marked, in the column *code*. A block with `once(p1, now=True)` does not wait for the bar: a pad for a sound effect. A mark is a comment in brackets in the block, every part optional: `# [fill orange @2]` gives a label, a colour (`red`, `orange`, `yellow`, `green`, `cyan`, `blue`, `purple`, `pink`, `white`) and a fixed row (`@2`, or column and row: `@3,2`). The buttons below the pads stop a column's player at the bar, with *shift* the first four mute it; the buttons on the right start a whole row together. *Shift* with a pad stops its player. Faders 1 to 8 set the volume of the column's player, fader 9 that of all of them. **More than 8 players or variations:** *shift* with the four right buttons below the pads (printed ▲ ▼ ◀ ▶) turns to the next 8 columns or rows, up to 4 pages each way; the faders then act on the columns shown, and the panel says which (`columns 9-16`). In code the columns count on across pages: `apc[9]` is column 1 of the second page. On a Launchpad the first four round buttons at the top are the arrows. Without the device `F6` shows it on screen, to be worked with the mouse (`Shift`+click is *shift* held).

**Which player goes where.** Every controller with strips, the APC mini, a Launchpad, the nanoKONTROL2, is told the same way:

```python
apc[3].bind(drums)          # strip 3 is the group drums (a player works the same)
apc.strips(d1, b1, drums)   # strips 1, 2 and 3 at once; None leaves one free
nk[1].bind(d1)              # the nanoKONTROL2, as always
nk.strips(d1, d2, b1)
```

What is not bound follows the text by itself (`auto`): the players in the order they first appear. A pad controller does that unless you say `ApcMini(auto=False)`; the nanoKONTROL2 only with `NanoKontrol2(auto=True)` (its channels then take the players of the text, bank by bank). What stays off the controller is marked in the text: `# [-]` in a block leaves out that block, `# [- d3 p9]` anywhere leaves out these players, `# [- begin]` … `# [- end]` everything in between. A group becomes one strip when bound, or when its line is marked: `drums = Group(d1, d2, d3)  # [strip]`. Its stop button and fader then act on all its players, and the blocks of its players lie in its column.

**Other pad controllers (experimental).** Novation's Launchpad X and Launchpad Mini MK3 work the same: `from launchpad import LaunchpadX, LaunchpadMini`, then `lp = LaunchpadX()` or `lp = LaunchpadMini()`. Their round buttons above the pads stop a column, those on the right start a row, the lowest one on the right is *shift*. They have no faders. Both are written from Novation's documentation and not yet tried on a device; the on-screen copy works without one.

**Your own pad controller.** Any device with pads that sends notes or CCs can launch clips. Write a class in your set that says how big it is and which message each pad sends; JamCoder does the rest (finding and reconnecting the port, shift, faders, lights, the copy on screen):

```python
from launch_grid import GridController

class MyPads(GridController):
    device, port = "my pads", "MyPads"      # its name, part of its port's name
    columns, rows = 4, 4
    tracks, scenes = 0, 0                   # stop and scene buttons: none

    def pad(self, column, row):             # row 1 at the top
        return ("note", 36 + (4 - row) * 4 + column - 1)

mp = MyPads()
```

The methods `track(column)`, `scene(row)`, `fader(number)` and `shift_button()` give the messages of the buttons and faders, `("note", n)` or `("cc", n)`; `tracks_at = "top"` puts the stop buttons above the pads, `faders` and `master` say how many faders there are and whether the last one is for all. `light(state, colour)` turns a pad's state into the velocity and channel that light it (by default the palette of the APC mini and the Launchpads), and `start_device()` runs when the device is connected, e.g. `self.sysex(...)` for a mode. `mc.learn()` of lesson 8 tells you which numbers your device sends.

**Pad controllers on real devices.** Tried on a device so far: none (the APC mini mk2 will be first). If you own one of them, or write a class for another one, this is what to check, with the log open (`F4`):

1. The log says `connected: …` when you plug it in, and the copy in the panel says so too.
2. Each pad starts the clip at its place: bottom left is column 1, row 8. If pads are mirrored or shifted, `pad(column, row)` is wrong.
3. The buttons above or below stop their column, those on the right start their row, *shift* with a pad stops its player.
4. The pads light up in the clip's colour while it plays, flash while it waits for the bar, and go dim when it stops. If colours or blinking are wrong, `light(state, colour)` is.
5. Faders (if any) change the volume of their column's player, the last one (`master`) of all.
6. Unplug it and plug it in again: it comes back with its lights.

Then tell us which model, which system, and what you changed.

**Several devices at once.** Every controller your code makes stays on: a nanoKONTROL2, an APC mini and a keyboard can play together. Each has its panel (`F6` shows and hides them all): those in a window of their own get one each, the docked ones share the panel below the editor with a tab each. Clicking a tab chooses its device; the device made last is chosen by itself. View > Arrange and learning (`Ctrl+L`) are about the device chosen. The status line says `midi: 2 devices` when more than one is connected. Each pad controller has its own grid, with its own strips (`apc[3].bind(…)`, `lp.strips(…)`). The lesson *Several devices at once* (Help > Tutorials) goes through it with a nanoKONTROL2, an APC mini and a keyboard.

**Docked or in a window.** The nanoKONTROL2 and controllers of your own are docked below the editor; pad controllers (APC mini, Launchpads) and the keyboard get a window of their own. View > Arrange > *Controller in a window* and *Keyboard in a window* change that for the device shown, and JamCoder keeps it for that device. In code, `dock=True` or `dock=False` decides: `ApcMini(dock=True)` (docked, its faders right of the pads), `NanoKontrol2(dock=False)`, `Controller("MiniLab", dock=False)`, `LivePlay("pluck", dock=True)`. A docked keyboard plays the letter keys while it has the focus (click it); `Escape` or its `×` closes it.

**MIDI instruments.** `m1 >> MidiOut([0, 2, 4], channel=0)` plays a hardware synth, a drum machine or a DAW instead of a synth of Renardo's, on the same clock. Renardo sends through SuperCollider's first MIDI output; on Linux connect it to the device once, e.g. `aconnect SuperCollider:0 "MySynth"` (`aconnect -o` lists the outputs). `channel` counts from 0, `amp` is the velocity, `Clock.midi_nudge` moves all MIDI notes in time (seconds). Fixed note numbers, for a drum machine, need the chromatic scale: `scale=Scale.chromatic, oct=3, root=0` makes degree 0 note 36. Lesson 10 shows it step by step.

**Keyboard.** `F9` opens a piano; docked, `F9` hides it again.

![The keyboard](images/keyboard.png)

You play with the letter keys, the mouse or a MIDI keyboard. A key you hold shows its number as you would write it in Renardo. The numbers count in `Scale.default` from `Root.default`, as your code sets them: in C major C4 is `0`, D4 `1`, and a key between two steps lies halfway, so C#4 is `0.5`. Keys outside the scale fade, a mark on top shows the root. `Shift+F9` and `Ctrl+Shift+F9` step to the next and the previous synth, with the window open or not; the status line shows which one plays. In the lists for *synth*, *scale* and *root* a letter jumps to the entries that start with it (again: the next one). *scale* and *root* in the window choose another one; it holds until your code changes `Scale.default` or `Root.default`. `←` and `→` move the letter keys by an octave; the keys shown move along. *length* says how long a note sounds: *key* (the default) as long as you hold the key; *fixed* the synth's own length, as in a pattern. With *key*, `pads`, `keys`, `saw`, `bass`, `ambi` and `viola` hold their sound until you let go and then end as they would in a pattern; `pluck`, `blip`, `piano`, `epiano` and `sinepad` die away by themselves, and letting go fades out what is left in 0.2 s; most other synths are drawn out while you hold and fade out in 0.2 s. Synths that a long note would distort (such as `bbass`, `dbass`, `squish`, or those whose attack grows with the length) play their own length instead, like `pluck`. Synths without a pitch (noise, `audioin`, `loop`) are not in the list. The keyboard's volume fader sets how loud the keyboard plays (with the curve of `.amp()`; full until it is moved). It can steer something else instead, like a knob of the nanoKONTROL2: `kb.own_volume = False`, then `amp=kb.volume.amp()`, `room=kb.volume.f(0, 1)`. `kb.volume` is CC 7, the fader of the Keystation and most keyboards; any other knob is `kb.cc(number)`, e.g. `lpf=kb.cc(74).hz(400, 6000)`. Until it is moved a mapping gives its middle (or its `default=`). A sustain pedal (CC 64) on a MIDI keyboard keeps let go keys sounding until it comes up. The pitch wheel bends all notes of the keyboard, sounding and new, by up to 2 semitones (`kb.bend_range = 12` for an octave, with `kb = LivePlay(…)` in your code); the mod wheel adds a vibrato of up to half a semitone. Both need a moment after Renardo starts, and a recording does not keep them. The space bar starts a recording with a count-in. The recording arrives in the editor as a new player and runs in time after `Ctrl+Enter`.

**Any MIDI keyboard.** `LivePlay` is not made for one model: it plays from any keyboard that sends notes. Without a name it takes the keyboard chosen in the settings, else a Keystation, else the first input that is no controller; in code, part of the port's name chooses one: `kb = LivePlay(pluck, port_name="MiniLab")`. It understands what keyboards have in common: notes with their velocity, the sustain pedal (CC 64), the mod wheel (CC 1), the pitch wheel, *all notes off* (CC 120, 123), and every other knob or fader through `kb.cc(number)` (`kb.volume` is CC 7). There is nothing more to set up, so no profile as for controllers. Pads and buttons of a keyboard (as on a MiniLab or a Launchkey) are a controller of their own: `Controller("MiniLab")` beside it (lesson 8).

**Plugging in and out.** Every device may be plugged in or out while JamCoder runs. A MIDI keyboard with the role *keyboard* in the settings starts playing (with `pluck`) a moment after it is plugged in; pulled out and plugged in again, it carries on. A controller with a role there starts the same way; without one, it is found as soon as your code has created it. A device your code makes takes the place of the one JamCoder started, so a set still runs with Renardo alone. One started by JamCoder maps the players by itself, as in the launcher; for `nkp[1]` or `apc[3].bind(…)` in code, make it in code. The settings remember a device by its name, not by the numbers the system puts behind it, so it is found again after a restart.

**One device mixes, another plays the effects.** A nanoKONTROL2 or an APC mini can have its role *without the mixer*: *nanoKONTROL2 (no mixer)*, *APC mini (no mixer)*. Its faders and knobs then touch no player's volume or pan, and none are mapped by themselves; they are free for what you give them with MIDI learn. So the APC mini mixes the launcher's columns while every control of the nanoKONTROL2 drives effects and synths. The nanoKONTROL2 stays in its parameter mode (`CYCLE` does nothing), the APC mini's faders are `apf[1]` to `apf[9]`. A device made in code follows the setting too; `NanoKontrol2(mixer=False)` or `ApcMini(mixer=True)` in code decides for itself.

## 9. Projection

![The projection window: code, the OSC stream and a video behind them](images/projection_video.png)

`F5` opens a second window for a projector or a stream. It shows the code in large letters over a wallpaper, a camera or a video, with tempo and bar.

| Key in the projection window | What it does |
| --- | --- |
| `f`, `F11`, `Shift+F5` or a double click | fullscreen |
| `m` | code / the picture alone |
| `+` `-` | larger, smaller letters |
| `F12` / `Shift+F12` | record sound / video |
| `Esc` | out of fullscreen, then close |

Lines with a comment that starts with `#!` stay private and do not appear in the projection.

Settings > Projection settings sets the look:

![Projection settings](images/projection_settings.png)

The dialog shows only the fields that the choices made so far use.

- **layout:** The window can be split into areas. Each area shows code, the log, the OSC stream, a picture, a Markdown file, the camera or nothing, and next to its kind where the content comes from: a code area shows the current tab or a tab you choose (code in one tab, messages to the audience in another), a picture or Markdown area its file. A folder in a picture area is a slideshow, timed like the wallpaper's (background page). Every code area follows its tab as it is scrolled in the editor; the cursor stays in view while it is on screen. `first column` and `first row` say how much of the width and height the first part takes, in per cent (pick a value or type one, 10–90); the other parts share the rest, `even` splits evenly. They apply to every split of their direction. Below are the panels' style (`dots` lays a dot pattern over the picture), opacity, corners, frosted-glass blur, and how pictures fill their panels: `cover` fills the whole panel, cut to its round corners, `contain` shows the whole picture with a margin. The camera's `fit` does the same for a camera area.
- **background:** The wallpaper. JamCoder brings six of its own: dark sandpaper with the JamCoder mark (`pressed`, `printed`, `pressed orange`, `neon`, `edge`, `wave`). `default` is `pressed` on dark themes; light themes stay plain. `pressed` and `edge` carry name and mark in a corner, behind the panels (`logo`: the corner, top right unless chosen otherwise; `logo size` in per cent of the height). `logo in front` puts the logo over everything, panels included, on any background. `own picture` takes any picture (JPEG and others need Pillow). `slideshow` shows the pictures of a folder in turn, in time with the music: a new one every few bars, fading over a number of beats (0 is a cut; fades need Pillow). Without Renardo's clock a bar counts as two seconds. A slideshow costs far less than a video: only the fade itself mixes pictures. `camera / video` puts the camera or a video behind the panels. `none` shows only the background colour. `dim` darkens the wallpaper so the code stays readable.
- **camera / video:** The webcam, or a **video file** in its place. It shows in one place only: as the wallpaper (background page) or in the first `camera` area of the layout. A video plays at its own pace, without sound, in a loop or once (then its last picture stays). For both: turn (some cameras are mounted on their side), mirror, fill the place (`cover`) or show it whole (`contain`), zoom into the middle, tint in shades of one colour, dim. Fewer pictures per second spare the computer. The camera is only on while the projection shows it. It needs OpenCV, which the install script adds; on macOS the system asks once for permission to use the camera. Decoding a video costs more than the camera: every frame of a video must be decoded at its full size, a Full HD video at 30 frames a second takes about half of one processor core for that alone. So JamCoder makes a light copy with ffmpeg in the background, at the size the video is shown in and at the pictures per second set here, and plays that once it is ready (in a 640×360 panel at 15 pictures a second: about a tenth of the cost). The copies are kept in `~/.cache/jamcoder/video`. Without ffmpeg the original plays.
- **text:** Font, size and colours (`syntax` as in the editor, `mono` one colour, `cycle` round the colour wheel), the notes that light up, the cursor (its line, a caret and what is selected, as in the editor; on by default), the clock.

Changes apply at once. At the bottom, on every page: the window's opacity (needs a compositor), and **saved looks**, which keep the whole look under a name (`save…`); picking a name loads it again, `delete` forgets it.

## 10. Files, scenes and versions

- **Files:** `Ctrl+N`, `Ctrl+O`, `Ctrl+S` and `Ctrl+Shift+S` (save as) as usual. File > Open recent lists the last ten files. JamCoder also saves automatically in the background. Quitting asks first while players are running, unless Engine > Keep running on quit is on. After a crash, File > Restore autosave brings the text back.
- **Scenes:** `Ctrl+Alt+S` saves the whole tab as a snapshot, without asking. File > Scenes shows the list. `Enter` opens a scene as a new tab, `F2` renames it, `Del` deletes it.

  ![The list of scenes](images/scenes.png)

- **Versions of a block:** Every version of a block you ran is kept until you quit. `Alt+PgUp` brings back the older one, `Alt+PgDn` the newer one.
- **Text files:** File > New text file (`Ctrl+Shift+N`) opens one; a tab saved as `.txt` or `.md` is one too. It is plain text: no colours, no completion, and nothing runs. Use one for messages to the audience in a projection panel.
- **Header for new files:** In the settings you set a text that every new file starts with.
- **Recording:** File > Record sound (`F12`) records what is heard, File > Record video (`Shift+F12`) records the projection window with the sound (it opens the projection if needed). While it records, a red **■ stop** button with the time sits at the bottom left of the main window; click it, or press the same key again (in the main window or the projection), to stop. While a video records, its picture and sound are written to a hidden folder `.parts`; when it stops they become one `.mp4`, and only that is kept. SuperCollider writes the sound itself, without any loss; with ffmpeg installed it is then kept as FLAC (or MP3, or WAV: settings, page *samples & recording*). Video needs ffmpeg and works on Linux (also under Wayland) and Windows, not yet on macOS. To install ffmpeg: `winget install ffmpeg` (Windows), `brew install ffmpeg` (macOS), `sudo apt install ffmpeg` (Debian, Ubuntu); JamCoder finds it there even when the PATH does not have it yet. The install script says whether it found it. Set the projection's size or fullscreen before you start; the video keeps the size it started with. Files go to `JamCoder` in your music folder (`~/Music`, or `~/Musik` and the like, as your desktop names it) unless you choose another folder; the log says where each one went.

## 11. Playing together

![Two JamCoders in one session](images/session.png)

One person hosts a session, the others join over the network. Everyone edits the same code at the same time, and the sound comes from the host's computer.

1. The host chooses Session > Host session. The status line and the console show one line with address, port and token.
2. The others choose Session > Join session and enter that line.
3. Session > Leave session ends taking part.

Everyone sees the others' cursors, each in their own colour. In the projection everyone gets an area of their own. Without a token anyone in the network can join and run code, which is why the token is on in the settings.

A session is made for one stage or one room: the sound comes from one machine. From different places, the host passes the sound on with a tool such as [SonoBus](https://sonobus.net/), and a private network such as [Tailscale](https://tailscale.com/) or WireGuard connects the machines. Every guest runs code on the host's machine: play like this only with people you trust.

## 12. Settings

![Settings](images/settings.png)

`Ctrl+,` opens the settings. Their pages:

- **editor:** theme, where the console and the OSC stream are, which edges hide their panels (they come up when the pointer rests at the edge; at the right, the editor's scrollbar does not count, so you can scroll without them), when completion opens, what commenting out does, and the text every new file starts with.
- **engine:** where Renardo is (shown when it is not found), whether it boots SuperCollider, sc3-plugins, the *startup code*, and whether Renardo keeps running when JamCoder quits. The startup code runs once Renardo is ready, each time JamCoder starts it: lines every set needs, such as `from nanokontrol2 import NanoKontrol2` or your controller's `mc = Controller("MiniLab")`, can live there instead of in each file. It does not run again when JamCoder connects to a Renardo that kept running; an error in it shows in the log with its line. Under *advanced* are its start arguments. What is marked `*` applies when Renardo starts again; once you change one, **restart now** saves and starts it again (the music stops).
- **samples & recording:** more sample folders (add, remove), the JamCoder pack that `bounce()` fills, and where and how recordings are saved.
- **devices:** every MIDI input with its role: *keyboard*, *nanoKONTROL2*, *APC mini*, *Launchpad X*, *Launchpad Mini*, *controller* (a device with a profile) or *not used*. *nanoKONTROL2 (no mixer)* and *APC mini (no mixer)* leave their faders free for MIDI learn (see *One device mixes, another plays the effects*). JamCoder starts a device with a role itself once it is plugged in, without a line in your set. A device with a panel of its own (keyboard, nanoKONTROL2, APC mini, Launchpads) has a second choice beside it: *docked* or *window*, the same as View > Arrange; `dock=` in code still wins. Next to an input not used yet it says what it looks like; a click there takes it. *look again* finds a device plugged in later.
- **session:** your name, the port and the token for playing together.

![Settings, devices: the APC mini mixes, the nanoKONTROL2 has no mixer, the Keystation plays](images/settings_devices.png)

Console, OSC stream and auto-hide change at once, *cancel* (or `Esc`) puts them back. Everything else applies when you save; the theme then builds the window again. The menus View › Arrange and Engine › Keep running on quit change the same settings.

Themes of your own are JSON files in the folder `themes` of the configuration folder. On Linux that is `~/.config/jamcoder/themes`.

## 13. When something does not work

| What you see | What helps |
| --- | --- |
| The status line says "offline · no sound" | Renardo was not found, or JamCoder runs with `--offline`. See "If JamCoder does not find Renardo" in section 1. |
| No sound, but no error | Is SuperCollider running? The console (`F4`) shows Renardo's messages. |
| Notes that hang | `Ctrl+Shift+.` (panic). |
| A synth is silent, in patterns too | Renardo loses synths while starting, and a few of its synth files are broken. JamCoder checks for them after the start and loads them again (mending the broken ones where it can); what is still missing is named in the log, often for want of the sc3-plugins (section 1). |
| "agent code changed: Engine > Restart" | JamCoder was updated (or its files changed) while Renardo kept running: Renardo still runs the old part of JamCoder that lives inside it. Engine > Restart starts Renardo again with the new one. |
| "midi off" | No MIDI device found. Check that the device has its role on the settings' page *devices* (and is plugged in; *look again* finds it). The on-screen controller works all the same. |
| Pictures or blur are missing in the projection | The library Pillow is missing: run the install script again. |
| A dialog does not fit on the screen | It is never taller than the main window and scrolls (mouse wheel, PgUp, PgDn). |

Renardo's full output is in `~/.cache/jamcoder/renardo.log`.

### Linux: crackles and latency

Patterns are planned a quarter of a second ahead and do not suffer from a busy computer; crackles and the lag of a MIDI keyboard depend on the audio buffer. PipeWire calls its size the *quantum*: 1024 samples at 48 kHz (21 ms) is safe for code, 256 (5 ms) suits playing a keyboard, 128 (2.7 ms) needs a fast computer.

- **Look:** `pw-top` while Renardo runs. In the line *SuperCollider*, `QUANT` is the quantum and `ERR` counts dropouts; if it climbs, the quantum is too small.
- **Try:** `pw-metadata -n settings 0 clock.force-quantum 256` (until you log out; `… 0` gives the choice back).
- **Keep:** SuperCollider asks as a JACK program. A file `~/.config/pipewire/jack.conf.d/latency.conf` with `jack.properties = { node.latency = 256/48000 }`, then Engine › Restart. On Ubuntu Studio set it in *Ubuntu Studio Audio Configuration*, whose file wins.
- **Realtime rights:** `ulimit -r` should print a number such as 95, not 0. Debian and Ubuntu: `/etc/security/limits.d/audio.conf` with `@audio - rtprio 95` and `@audio - memlock unlimited`, then `sudo usermod -aG audio $USER` and log in again; Arch: the package `realtime-privileges`.
- **Kernel:** no realtime kernel needed; `preempt=full threadirqs` on the kernel command line switches Ubuntu's kernel to low latency (Ubuntu Studio sets it in `/etc/default/grub.d/ubuntustudio.cfg`, active after `sudo update-grub` and a restart; check with `cat /proc/cmdline`).
- **Power:** on mains, `powerprofilesctl set performance`; no Bluetooth headphones for playing (100–200 ms).

`kb.stats()` shows JamCoder's own part, from the key to SuperCollider: usually under 10 ms. The handbook explains all of this step by step (Appendix F).

## 14. Keys at a glance

| Area | Key | What it does |
| --- | --- | --- |
| Playing | `Ctrl+Enter` | run the block |
| | `Alt+Enter` | run the line |
| | `Ctrl+Alt+Enter` | run the block at the next bar |
| | `Ctrl+↓` / `Ctrl+↑` | next / previous block |
| | `Alt+1` … `Alt+0` | run the block marked `# [1]` … `# [10]` |
| | `Ctrl+.` | stop everything |
| | `Ctrl+Shift+.` | panic |
| Players | `F8` / `Shift+F8` | stop, start / at the bar |
| | `Ctrl+M` / `Ctrl+Shift+M` | mute / solo |
| | `Ctrl+/` | comment lines out and in |
| Writing | `Ctrl+Space` | completion |
| | `Ctrl+K` | snippets |
| | `F1` / `Alt+I` | help for a word / inspect a pattern |
| | `Ctrl+D` | duplicate the block |
| | `Ctrl+F` / `Ctrl+H` / `Ctrl+G` | find / replace / next |
| | `Alt+G` | go to a line |
| | `Ctrl+Shift+G` | find previous |
| | `Ctrl+I` / `Ctrl+Shift+I` | indent / unindent |
| | `Ctrl+Z` / `Ctrl+Shift+Z` (or `Ctrl+Y`) | undo / redo |
| | `Ctrl+B` / `F7` / `Shift+F7` | set a bookmark / next / previous bookmark |
| Numbers | `Alt+↑` / `Alt+↓` | number up, down |
| | `Alt+Shift+↑` / `Alt+Shift+↓` | the same in finer steps |
| | `Ctrl+E` | slider |
| | `Ctrl+L` | MIDI learn |
| View | `F2` | browser |
| | `F4` / `Shift+F4` | console / OSC stream |
| | `F5` / `Shift+F5` | projection / its fullscreen |
| | `F6` | controller |
| | `F9` | keyboard (docked: show / hide) |
| | `Shift+F9` / `Ctrl+Shift+F9` | next / previous synth for the keyboard |
| | `Ctrl+P` | all commands |
| | `Ctrl+Tab` / `Ctrl+Shift+Tab` (or `Ctrl+PgDn` / `Ctrl+PgUp`) | next / previous tab |
| | `Ctrl+1` … `Ctrl+9` | tab 1 to 8, `Ctrl+9` the last |
| Files | `Ctrl+N` / `Ctrl+O` / `Ctrl+S` | new / open / save |
| | `Ctrl+Shift+N` | new text file |
| | `Ctrl+Shift+S` | save as |
| | `Ctrl+Alt+S` | save a scene |
| | `Alt+PgUp` / `Alt+PgDn` | older / newer version of the block |
| | `F12` / `Shift+F12` | record sound / video |
| | `Ctrl+W` | close the tab |
| | `Ctrl+,` | settings |
| | `Ctrl+Q` | quit |

## Licence

© 2026 Sebastian Stetter. This text and its pictures are licensed under [Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)](https://creativecommons.org/licenses/by-sa/4.0/) ([licence text](LICENSE-CC-BY-SA-4.0.txt)). The code examples are also released under [CC0](https://creativecommons.org/publicdomain/zero/1.0/): use them without any conditions.
