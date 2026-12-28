<p align="center"><img src="docs/images/banner.png" width="260" alt="JamCoder – live coding audio workstation"></p>

# JamCoder

**The live coding audio workstation.** What a DAW is to recorded music, JamCoder is to music made with code: editor, mixer, clip launcher, sampler, sounds and stage in one window. You write [Renardo](https://renardo.org/), a Python library that turns short lines into beats, basslines and melodies.

![A set in JamCoder: the code above, its launcher below](docs/images/launcher_scenes.png)

## Install

One command brings everything: JamCoder, Renardo, Python and, where it can, SuperCollider.

**macOS and Linux**, in a terminal:

```bash
curl -LsSf https://raw.githubusercontent.com/tuxintrouble/jamcoder/main/packaging/get-jamcoder.sh | sh
```

**Windows**, in PowerShell:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/tuxintrouble/jamcoder/main/packaging/get-jamcoder.ps1 | iex"
```

Then start JamCoder from your start menu, type a line and press `Ctrl+Enter`:

```python
d1 >> play("x-o-")
```

Linux and Windows are in use; macOS is untested, reports are welcome. On Linux, SuperCollider plays through PipeWire or JACK ([what it needs](docs/install.md#linux-the-sound-server)). [PyPI, zip file, git, updating and removing](docs/install.md)

## What it is for

- **Learn fast.** Hear every sound before you use it, get help on every word, start from lessons instead of an empty page.
- **Play live.** Every action is one key, one click or one pad, and changes land on the beat.
- **Stay in the code.** Faders, knobs, recordings and arpeggios become lines you can read, change and share.

## Highlights

### See what you hear

![Notes, wave, spectrum and level, right in the code](docs/images/visuals.png)

Playing notes light up in the code. Add a comment such as `# [punchcard]` or `# [spectrum]` and the music is drawn below its line.

### Write fast, without mistakes

![Completion offers the synths that fit](docs/images/completion.png)

- **Completion** knows Renardo's synths, samples, effects, scales and parameters.
- **The linter** underlines mistakes while you type, such as an unknown synth or parameter, and the status line says what is wrong.
- **Macros and snippets** turn a few letters into code: `:lin200-4000/16` and `Tab` becomes `linvar([200, 4000], 16)`, `Ctrl+K` inserts building blocks such as `after(…)`, `# [scene …]` or `bounce(…)`. Add your own.

### Mix and shape

![The mixer below the code](docs/images/view_mixer.png)

Every player has a channel with fader, pan, meter, mute and solo, and a knob for each of its parameters. Use the mouse or your own MIDI controller.

### Launch clips and scenes

Your code is also a grid, as in the picture at the top: a column per player, a row per scene. Start them with the mouse, the keyboard or a grid controller, always on the bar.

### Arrange the piece

![The sequence view: scenes in a row, each with its players and its length](docs/images/view_sequence.png)

Add `after(times=4, scene="drop")` to a scene's block. When you play the arrangement (`▶` in the sequence view), the scene "drop" takes over by itself once that block has played four times. The sequence view shows the whole piece as a timeline, plays and pauses it, and jumps to the scene you click. By hand, with `Ctrl+Enter` and the launcher, you stay free. The arrangement is plain code in your set.

### Play it in

Play a MIDI keyboard, an arpeggio, a loop from your microphone or a sliced sample. JamCoder keeps it in time and writes it into your set as code. A take can loop on at once, without a gap, as on a looper; draw and fix melodies in the piano roll; switch on the metronome with `F12`.

### Take it to the stage

![The projection: code, messages and camera](docs/images/projection_video.png)

Show your code with camera, video and messages on the projector, record the show as a video, or write one set together with friends over the network.

## The book

**Live Coding Music with Renardo and JamCoder** is a complete, free handbook, suitable for beginners: from the first beat through sound design, harmony and recipes for techno, ambient, trance, jungle and synthwave to your own set on stage. No knowledge of programming or music theory needed.

<p align="center"><a href="docs/pdf/Learn-Live-Coding-3.0.pdf"><img src="docs/images/cover_en.png" width="240" alt="Cover: Live Coding Music with Renardo and JamCoder"></a>&nbsp;&nbsp;&nbsp;<a href="docs/pdf/Lerne-Live-Coding-3.0.pdf"><img src="docs/images/cover_de.png" width="240" alt="Cover of the German edition"></a></p>

**[Read it in English (PDF)](docs/pdf/Learn-Live-Coding-3.0.pdf)** · **[Auf Deutsch lesen (PDF)](docs/pdf/Lerne-Live-Coding-3.0.pdf)**

Also: [user manual](docs/manual.md) · [short tutorial](docs/tutorial.md) · [connect your own controller](docs/devices.md) · lessons in the program under Help > Tutorials

## Development

Python and Tkinter; Renardo runs in a process of its own. [How to build and test](docs/development.md) · [protocol](docs/agent-protocol.md) · [issues](https://github.com/tuxintrouble/jamcoder/issues)

## Licence

[GPL-3.0-or-later](LICENSE), © 2026 Sebastian Stetter. Book, manual and tutorial: [CC BY-SA 4.0](docs/LICENSE-CC-BY-SA-4.0.txt), the code in them CC0. Built on Renardo by Elie Gavoty and contributors, FoxDot by Ryan Kirkbride, and SuperCollider.
