<p align="center"><img src="docs/images/banner.png" width="260" alt="JamCoder – live coding audio workstation"></p>

<p align="center">
  <a href="#install"><b>Install</b></a> ·
  <a href="#what-it-does">What it does</a> ·
  <a href="#documentation">Documentation</a> ·
  <a href="#development">Development</a> ·
  <a href="#licence">Licence</a>
</p>

# JamCoder

**A live coding audio workstation.** It plays [Renardo](https://renardo.org/), the Python library for making music with code (the successor of FoxDot). JamCoder helps you learn Renardo, play it on stage and jam with friends.

> **New to live coding?** The free book *Live Coding Music with Renardo and JamCoder* takes you from your first line of code to the stage: [Learn-Live-Coding-2.4.pdf](docs/pdf/Learn-Live-Coding-2.4.pdf) (English) · [Lerne-Live-Coding-2.4.pdf](docs/pdf/Lerne-Live-Coding-2.4.pdf) (Deutsch)

![The JamCoder window](docs/images/window.png)

<table>
<tr>
<td width="33%" valign="top"><b>Learn</b><br>Short lessons, ready-made building blocks, and a browser where you can hear every sound before you use it.</td>
<td width="33%" valign="top"><b>Perform</b><br>Every action is a single key, and any MIDI controller can take over. The notes that are playing light up in your code.</td>
<td width="33%" valign="top"><b>Share</b><br>Put your code, camera and video on the projector, record the jam, or write a piece together with others.</td>
</tr>
</table>

## What it does

### Write code, hear it

Type a line and press `Ctrl+Enter`: it plays. Change it, press again, and the music changes on the next beat. The notes light up in the code as they sound, and next to each player are switches to stop, mute or restart it.

### See what plays

![Notes, wave, spectrum and level of four players, right in the code](docs/images/visuals.png)

A comment such as `# [punchcard p1]` draws the notes of a player below its line, as they are really sent, random ones included. `# [spectrum p1]` shows how it sounds, from low to high, so you see at a glance which sounds are in each other's way; `level` and `scope` draw how loud it is and its wave. When the sound needs the computer, the pictures pause. The projection shows the pictures too, and `Ctrl+Alt+U` switches them all on or off.

### Learn as you go

Help > Tutorials walks you through seventeen short lessons, from the basics (first sound, patterns, sound, visuals) through samples and writing fast to playing (mixer, groups, clip launcher, the stage, jamming together), and then to keyboard, controllers, MIDI instruments and synths of your own. Examples (*Showcase*, a whole set, and seven styles as launcher sets: house, techno, trance, drum & bass, synthwave, lo-fi, ambient) and a cheat sheet are in the same menu.

![Snippets](docs/images/snippets.png)

`Ctrl+K` offers ready-made building blocks: a drum beat, a bassline, a value that changes over time. You see the code before it goes in, then fill in the gaps with `Tab`. You can add your own.

![The browser](docs/images/browser.png)

`F2` opens a browser for samples, synths, effects and scales. Press `Space` to hear a sample or a synth, `Enter` to put it into your code. Synths come with presets (some 2,700 for the analogue-style `jc_amsyn` alone, DX7 sounds for `jc_fmsyn`, kicks, snares and cymbals for `jc_drum`), and three dots say how hard each synth works your computer. On stage you will know your favourite sounds by heart; while you prepare a set, the browser is the quickest way to discover new ones.

### Help while you type

![Completion](docs/images/completion.png)

Completion knows Renardo's synths, parameters, effects, samples and scales. While you type notes, small strokes show how high each one sounds. `F1` explains the word under the cursor, and mistakes are marked and explained right in their line.

### Tweak numbers while they play

![A slider on a number](docs/images/slider.png)

`Alt+Up` and `Alt+Down` change the number under the cursor, or you put a slider on it. You hear the change at once.

### On stage

`Ctrl+Alt+S` saves the whole tab as a scene that you can go back to later. `Ctrl+P` finds any command by name, panic (`Ctrl+Shift+.`) silences everything at once, and `Shift+F12` opens a window that records what you play.

### Show your code, record the jam

![The projection window: code, a Markdown text and the camera in panels over the wallpaper](docs/images/projection_video.png)

`F5` opens a second window for the projector on stage or for a stream. You decide what it shows: split it into panels with your code, a second tab with messages for the audience, a set list, pictures, the camera or a video, over a wallpaper or a slideshow that changes in time with the music. Save a look under a name and bring it back with one click.

The same window records this one together with the sound as a video, ready to share your session (Linux and Windows for now).

### Jam together

![Two JamCoders in one session](docs/images/session.png)

One person hosts a session and lets the others in over the network. Everyone edits the same code at the same time, and each person's cursor shows up in their own colour. The music plays on the host's computer, so sessions are made for one room or one stage. To play from different places, the host can send the sound to the others with a tool like [SonoBus](https://sonobus.net/) (see the [manual](docs/manual.md#11-playing-together)).

### MIDI controllers and keyboards

![The mixer](docs/images/view_mixer.png)

The mixer (`F6`) gives every player a strip with fader, pan, level meter and mute; Player (`F7`) puts the parameters your code gives the player at the cursor on knobs, and turning one writes the number into the line; the controls (`Shift+F7`) keep the parameters you choose in place. The mix and the controls are saved in the set itself, as lines of code. They all work with the mouse, and with a MIDI fader box (a Korg nanoKONTROL2 out of the box, others with a small device file); the views say which device works which of them.

**Bring your own controller.** Any other MIDI controller with knobs, faders, buttons or pads works too: a small device file says which numbers it sends and what they do ([Describe your own controller](docs/devices.md)).

Play a MIDI keyboard (or the on-screen piano, `F9`) and record what you play straight into your code, on a grid of your choice, also after the take. The arpeggiator (`Alt+F9`) plays held chords in step with the clock and turns the arpeggio into a player with one key.

**Play your hardware.** `m1 >> MidiOut([0, 2, 4], channel=0)` plays a hardware synth, a drum machine or a DAW on the same clock; `midi_out(amsynth=0, helm=1)` in the set says which channel goes where.

**Several devices at once.** A fader box, a grid controller and a keyboard can play together. In the settings every MIDI input gets a role, and JamCoder starts the device as soon as it is plugged in, without a line of code. Each device gets the modes it is there for (mixer, player, controls, launcher), and picks up a value only when it reaches it, so nothing jumps. `Ctrl+L` learns any knob for any parameter.

### Launch clips

![The launcher: scenes as headings in the code, the groove playing](docs/images/launcher_scenes.png)

The launcher (`F8`) shows your set as a grid: every player is a column, every variation a row, lit while it plays. A click runs the block at the next bar; `# [scene chorus]` headings make rows into scenes. Mark a block with `# [1]` and `Alt+1` runs it too. A grid controller launches the same grid from its pads: an Akai APC mini mk2 out of the box, a Novation Launchpad X or Mini MK3 experimentally, others with a device file. The lesson "Launcher" (Help > Tutorials) starts with it.

### Loop and cut audio

![The sample editor](docs/images/sample_editor.png)

The looper (`Shift+F11`) records your audio input in time with the music and plays the take back as a loop, started and stopped on the bar. The sample editor (`Shift+F8`) cuts a loop: set start and end, slice it, reorder the slices, and stretch it to the tempo. The file stays as it is; the cut is a line of code. `audioin` plays a live input as a player, and `bounce()` records players into a new sample.

## Install

**One command** installs JamCoder with everything around it: [uv](https://docs.astral.sh/uv/) (it brings its own Python), Renardo 0.9.13, JamCoder itself, SuperCollider where it can, then it checks the rest (Renardo's SuperCollider classes, the samples, MIDI, sc3-plugins) and adds JamCoder to your start menu.

Windows, in PowerShell:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/tuxintrouble/jamcoder/main/packaging/get-jamcoder.ps1 | iex"
```

macOS and Linux, in a terminal:

```bash
curl -LsSf https://raw.githubusercontent.com/tuxintrouble/jamcoder/main/packaging/get-jamcoder.sh | sh
```

Nothing needs administrator rights, except SuperCollider: on Windows `winget` asks once; on Linux the script asks whether to install it with `sudo` (`apt install supercollider sc3-plugins-server`, Arch: `pacman -S supercollider sc3-plugins`; on other systems use your package manager first). On macOS SuperCollider comes with [Homebrew](https://brew.sh/) if you have it. What is there already stays: a Renardo or SuperCollider you installed before, Renardo's classes, the samples.

**Update and removal.** Run the same command again to update JamCoder; Renardo and SuperCollider stay as they are. `jamcoder --uninstall` takes out the start menu entry and JamCoder, and asks before it removes a Renardo the script installed. `jamcoder --uninstall --all` also offers, one by one and with their size, JamCoder's settings, Renardo's settings with its samples, Renardo's SuperCollider classes and the sc3-plugins JamCoder unpacked. Your sets and the JamCoder sample pack in your music folder always stay, and so does SuperCollider (`winget uninstall SuperCollider.SuperCollider`, `brew uninstall --cask supercollider`). You can read the scripts first: [get-jamcoder.ps1](packaging/get-jamcoder.ps1), [get-jamcoder.sh](packaging/get-jamcoder.sh).

Later, Help › Check setup (or `jamcoder --setup` in a terminal) shows the same list and puts right what is missing.

### From PyPI

JamCoder is a Python package too: `uv tool install jamcoder` or `pipx install jamcoder` (with extras: `"jamcoder[collab,images,camera,banners]"` for sessions, pictures, the camera in the projection and more banner fonts). Renardo and SuperCollider you install yourself then; `jamcoder --setup` checks the rest and `jamcoder --install-starter` adds the start menu entry. The one-command install takes JamCoder from PyPI as well.

### From the zip file

If you would rather keep Renardo and SuperCollider as [renardo.org](https://renardo.org/) installs them (JamCoder needs Python 3.11 or newer, with tkinter): download `jamcoder-<version>.zip` from the [newest release](https://github.com/tuxintrouble/jamcoder/releases) (under "Assets", not "Source code", which lacks the install starters). Unzip it somewhere it can stay and run the install script:

| System | Start |
| --- | --- |
| Windows | double-click `install.bat` |
| macOS | double-click `install.command` |
| Linux | `./install.sh` |

The script sets up its own Python environment in the folder, downloads what JamCoder needs (you need to be online once), tells you if anything is still missing, and adds JamCoder to your start menu:

| System | Starter |
| --- | --- |
| Linux | start menu entry, command `jamcoder` in `~/.local/bin` |
| macOS | `~/Applications/JamCoder.command` (double-click) |
| Windows | "JamCoder" in the start menu |

### The newest version, straight from git

Fixes and new features land in this repository before they make it into a release. To get them right away, install from a clone instead of the zip file. Besides Renardo you need [git](https://git-scm.com/):

```bash
git clone https://github.com/tuxintrouble/jamcoder.git
cd jamcoder
python3 scripts/install.py        # Windows: py scripts\install.py
```

It is the same install script as in the zip file. JamCoder runs straight from the clone, so updating takes one command in that folder:

```bash
git pull
```

Then restart JamCoder, and Renardo too (Run › Restart engine). If an update needs a new library, run `python3 scripts/install.py` again; it only adds what is missing. The newest version can have rough edges; `git checkout v<version>` takes you back to a release.

Options of the install script: `--check` only checks and changes nothing, `--no-starter` skips the start menu entry, `--remove` removes it again.

On Linux, crackles or a MIDI keyboard that answers late usually come from the audio buffer: see "Linux: crackles and latency" in the [manual](docs/manual.md) (section 13).

JamCoder is developed on Linux and runs on Windows. macOS has not been tried yet: reports are welcome.

## Documentation

| | |
| --- | --- |
| [Learn-Live-Coding-2.4.pdf](docs/pdf/Learn-Live-Coding-2.4.pdf) | **the book** *Live Coding Music with Renardo and JamCoder*, for beginners from about 15: the basics, sound design, recipes for techno, ambient, trance, jungle and synthwave, practising and performing |
| [Lerne-Live-Coding-2.4.pdf](docs/pdf/Lerne-Live-Coding-2.4.pdf) | the same book in German (the original) |
| [User manual](docs/manual.md) ([PDF](docs/pdf/JamCoder-Manual.pdf)) | every part of the program and all its keys |
| [Short tutorial](docs/tutorial.md) | the main ideas on a few pages |

Inside the program: Help > Tutorials, and `F1` on any word.

## Development

JamCoder is written in Python with Tkinter. It starts Renardo as a subprocess and talks to a small agent inside the Renardo process over a local socket.

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/python -m jamcoder --offline src/jamcoder/learn/examples/demo_set.py    # without Renardo
.venv/bin/python -m pytest
.venv/bin/ruff check src tests
python3 scripts/make_release.py                                # dist/jamcoder-<version>.zip
```

The GUI tests open windows and run on a virtual screen: `scripts/headless.sh .venv/bin/python -m pytest -m gui`.

The protocol between the editor and the agent is described in [`docs/agent-protocol.md`](docs/agent-protocol.md).

## Licence

JamCoder is free software under the [GNU General Public License](LICENSE), version 3 or later (GPL-3.0-or-later). © 2026 Sebastian Stetter.

Manual, tutorial and handbook with their pictures are licensed under [Creative Commons BY-SA 4.0](docs/LICENSE-CC-BY-SA-4.0.txt); the code examples in them are also released under CC0.

Renardo is the work of Elie Gavoty and contributors, FoxDot of Ryan Kirkbride; SuperCollider of its own community. JamCoder is an independent project.
