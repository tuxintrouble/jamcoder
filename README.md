<p align="center"><img src="docs/images/banner.png" width="260" alt="JamCoder – live coding for Renardo"></p>

<p align="center">
  <a href="#install"><b>Install</b></a> ·
  <a href="#a-tour">A tour</a> ·
  <a href="#documentation">Documentation</a> ·
  <a href="#development">Development</a> ·
  <a href="#licence">Licence</a>
</p>

# JamCoder

A live coding editor for [Renardo](https://renardo.org/), the Python environment for making music with code (successor of FoxDot). JamCoder is built to make Renardo easy to learn, quick to play on stage, and fun to jam with others.

> **New to live coding?** The book *Live Coding Music with Renardo and JamCoder* takes you from the first line of code to the stage: [Learn-Live-Coding.pdf](docs/pdf/Learn-Live-Coding.pdf) (English) · [Lerne-Live-Coding.pdf](docs/pdf/Lerne-Live-Coding.pdf) (Deutsch)

![The JamCoder window](docs/images/window.png)

## A tour

### Play code, see what sounds

Write a line, press `Ctrl+Enter`, and it plays. Change it, press again, and the music changes on the next beat. A block, a single line, or a block that waits for the next bar: each is one key.

The notes that sound light up in the code. Beside every line that starts a player are three switches: stop or start, mute, and restart on the bar.

### Help while you write

![Completion](docs/images/completion.png)

Completion knows Renardo: synths, parameters with their ranges, effects, samples and scales. `F1` explains the word under the cursor, errors are marked in their line and explained, and `Ctrl+P` finds every command by name.

![The command list](docs/images/commands.png)

### Change numbers while they play

![A slider on a number](docs/images/slider.png)

Nudge the number under the cursor with `Alt+Up` and `Alt+Down`, or put a slider on it, right in the code. What you hear follows at once.

### Browse and listen

![The browser](docs/images/browser.png)

A browser for samples, synths, effects and scales: listen first, then insert.

### Learn

Built-in tutorials lead in short lessons from the first sound onwards; finished examples and a cheat sheet are one menu away (Help).

### Scenes

![Scenes](docs/images/scenes.png)

`Ctrl+Alt+S` saves the whole tab as a scene, without asking. Come back to it later, on stage or while trying things out.

### Show it

![The projection window](docs/images/projection_2.png)

A second window for a projector or a stream shows the code in large letters, in panels over a wallpaper, a slideshow, the camera or a video.

### Play together

![Two JamCoders in one session](docs/images/session.png)

Share a tab over the network: everyone writes in the same text and hears the same music. You see what the others have selected, each in their colour, with a name tag at their cursor.

### Hardware, if you have it

![The controller view](docs/images/controller.png)

A Korg nanoKONTROL2 becomes mixer and parameter control; `F6` shows it on screen, where it also works with the mouse and without the hardware. What you play on a MIDI keyboard (or on the piano window, `F9`) can be recorded and arrives in the editor as a new player.

### Without sound, too

JamCoder starts without Renardo and SuperCollider (offline mode), to look around or to work on the editor.

## Install

**Renardo first.** JamCoder makes no sound by itself: it needs Renardo and SuperCollider. [renardo.org](https://renardo.org/) explains their installation step by step for every system. With Renardo you also have the Python that JamCoder needs (3.11 or newer, with tkinter).

**Then JamCoder.** Download the zip file `jamcoder-<version>.zip` from the [latest release](https://github.com/tuxintrouble/jamcoder/releases/latest) (under "Assets"; not "Source code", which lacks the starters below), unpack it where the folder can stay, and start the install script in it:

| System | Start |
| --- | --- |
| Windows | double-click `install.bat` |
| macOS | double-click `install.command` |
| Linux | `./install.sh` |

The script creates a private Python environment inside the folder, downloads what JamCoder needs (an internet connection is required once), says what is still missing, and adds JamCoder to the start menu:

| System | Starter |
| --- | --- |
| Linux | start menu entry, command `jamcoder` in `~/.local/bin` |
| macOS | `~/Applications/JamCoder.command` (double-click) |
| Windows | "JamCoder" in the start menu |

### The newest version, straight from git

A release comes now and then; fixes and new features are in this repository first. To have them right away, install from a clone instead of the zip file. You need [git](https://git-scm.com/) besides Renardo:

```bash
git clone https://github.com/tuxintrouble/jamcoder.git
cd jamcoder
python3 scripts/install.py        # Windows: py scripts\install.py
```

This is the same script the zip file starts, with the same private environment and starter. JamCoder runs from the clone itself, so updating is one command in the folder:

```bash
git pull
```

Restart JamCoder afterwards; for changes to the part that runs inside Renardo, start Renardo again too (Engine › Start again). If an update needs a new library, run `python3 scripts/install.py` once more: it only adds what is missing. The newest version may have rough edges a release has not; `git checkout v<version>` (the tags of the releases) goes back to a tested one.

The script's options: `--check` only looks and changes nothing, `--no-starter` leaves the starter out, `--remove` takes it out again.

The installation is tested on Linux. The ways for macOS and Windows are written, but not yet tried on those systems: reports are welcome.

## Documentation

| | |
| --- | --- |
| [Learn-Live-Coding.pdf](docs/pdf/Learn-Live-Coding.pdf) | **the book**: *Live Coding Music with Renardo and JamCoder*, from the first line of code to the stage, for beginners from about 15. Concepts, sound synthesis, recipes for techno, ambient, trance, jungle and synthwave, practising and performing |
| [Lerne-Live-Coding.pdf](docs/pdf/Lerne-Live-Coding.pdf) | the same book in German, the original |
| [User manual](docs/manual.md) ([PDF](docs/pdf/JamCoder-Manual.pdf)) | every part of the program, with all keys |
| [Short tutorial](docs/tutorial.md) | the ideas on a few pages, from the concepts to a shared session |

In the program: Help > Tutorials, and `F1` on any word.

## Development

JamCoder is written in Python with Tkinter. It starts Renardo as a subprocess and talks to a small agent inside the Renardo process over a local socket.

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/python -m jamcoder --offline examples/demo_set.py    # without Renardo
.venv/bin/python -m pytest
.venv/bin/ruff check src tests
python3 scripts/make_release.py                                # dist/jamcoder-<version>.zip
```

The GUI tests open windows and run on a virtual screen: `scripts/headless.sh .venv/bin/python -m pytest -m gui`.

How the editor and the agent inside Renardo talk to each other is written down in [`docs/agent-protocol.md`](docs/agent-protocol.md) (in German).

## Licence

JamCoder is free software under the [GNU General Public License](LICENSE), version 3 or later (GPL-3.0-or-later). © 2026 Sebastian Stetter.

Manual, tutorial and handbook with their pictures are licensed under [Creative Commons BY-SA 4.0](docs/LICENSE-CC-BY-SA-4.0.txt); the code examples in them are also released under CC0.

Renardo is the work of Elie Gavoty and contributors, FoxDot of Ryan Kirkbride; SuperCollider of its own community. JamCoder is an independent project.
