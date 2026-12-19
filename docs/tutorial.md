# Live Coding Music with Renardo in JamCoder

This tutorial explains the ideas behind live coding with Renardo and shows how the pieces fit together, from the first note to a jam with friends. It is a companion to the [user manual](manual.md), which describes every key and window of JamCoder. The short lessons under Help > Tutorials cover the same ground hands-on, inside the editor.

All code here can be typed into JamCoder and run with `Ctrl+Enter`. JamCoder itself is at [github.com/tuxintrouble/jamcoder](https://github.com/tuxintrouble/jamcoder); the manual's first section explains the installation.

## Contents

1. [What live coding is](#1-what-live-coding-is)
2. [Three programs, three jobs](#2-three-programs-three-jobs)
3. [Running code: blocks and lines](#3-running-code-blocks-and-lines)
4. [Players](#4-players)
5. [Notes, scales and octaves](#5-notes-scales-and-octaves)
6. [Rhythm and durations](#6-rhythm-and-durations)
7. [Patterns](#7-patterns)
8. [Chords](#8-chords)
9. [Drums and samples](#9-drums-and-samples)
10. [Synths](#10-synths)
11. [Parameters and effects](#11-parameters-and-effects)
12. [Values that change over time](#12-values-that-change-over-time)
13. [Variations](#13-variations)
14. [It is all Python](#14-it-is-all-python)
15. [Writing faster: presets, macros, snippets](#15-writing-faster-presets-macros-snippets)
16. [How a live set file is built](#16-how-a-live-set-file-is-built)
17. [Playing a set](#17-playing-a-set)
18. [Jamming together](#18-jamming-together)
19. [Where to go from here](#19-where-to-go-from-here)

## 1. What live coding is

In live coding you make music by writing and changing code while it plays. The code is the instrument. You start a drum pattern with one line, add a bass with a second, and then keep editing: another note here, a filter there. Every change is heard at once, and the audience can read along on the projector.

Two things make this different from programming as you may know it:

- **Nothing is ever finished.** A program normally runs from top to bottom and ends. A live set is a collection of small pieces that you run one at a time, in any order, again and again.
- **The music keeps going.** Running a line does not restart anything. It changes what a running player does from the next step on.

## 2. Three programs, three jobs

| Program | Job | You deal with it |
| --- | --- | --- |
| **SuperCollider** | Makes the sound. It runs the synthesizers, plays the samples and applies the effects. | almost never |
| **Renardo** | Knows about music and time. It turns your Python code into a stream of timed messages ("play this synth at this pitch now") and sends them to SuperCollider. | through the code you write |
| **JamCoder** | The live coding workstation. It sends your code to Renardo, shows what is playing, and gives you the tools around it: completion, sliders, a mixer, a launcher, a projection, sessions. | all the time |

Renardo is a Python library, the successor of FoxDot. So everything you write is Python, with a few names added for music: players, patterns, a clock.

A useful picture: SuperCollider is the band, Renardo is the conductor with the score, and JamCoder is your desk with the pencil.

One consequence is worth knowing early. Renardo plans notes a quarter of a second ahead so that the timing is exact. A change you make is therefore heard a moment later, never in the middle of a note.

## 3. Running code: blocks and lines

A **block** is a run of lines with a blank line above and below. Blocks are the unit you work in.

```python
Clock.bpm = 110

d1 >> play("x-o-")

b1 >> bass([0, 0, 3, 4], dur=1/2, amp=0.2)
```

These are three blocks. Put the cursor in one of them and press:

| Key | What it does |
| --- | --- |
| `Ctrl+Enter` | runs the block |
| `Alt+Enter` | runs only the line with the cursor |
| `Ctrl+Alt+Enter` | runs the block at the start of the next bar |
| `Ctrl+↓` / `Ctrl+↑` | moves to the next or the previous block |
| `Ctrl+.` | stops all players |

Running a block a second time is how you change the music. Edit a number, press `Ctrl+Enter`, and the player takes the new value without missing a beat.

Use blank lines on purpose. What belongs together (a player and the line that sets its filter, say) stays in one block and runs together. What you want to start separately gets a blank line in between.

## 4. Players

A player is one voice of the music. You create it with `>>`:

```python
p1 >> pluck([0, 2, 4, 7])
```

Read it as "player `p1` plays the synth `pluck` with these notes". The name on the left can be any one or two characters (`p1`, `d1`, `b2`, `xx`). The name is the handle you keep using:

```python
p1 >> pluck([0, 2, 4, 7], dur=1/2)   # the same player, now faster

p1.stop()                            # stop this one

p1.solo()                            # only this one is heard
p1.solo(0)                           # the others come back

Clock.clear()                        # stop all players
```

A convention helps reading a set at a glance: `d` for drums, `b` for bass, `p` for pads or plucks, `l` for leads, `k` for keys. JamCoder's completion suggests the next free name of each kind.

In JamCoder every player line gets three switches in the margin: `S` stops or starts it, `B` stops or starts it at the next bar, `M` mutes it.

## 5. Notes, scales and octaves

Notes are written as **steps of the scale**, not as note names. `0` is the first note of the scale, `1` the second, `7` the first note one octave up. Negative numbers go down.

```python
p1 >> pluck([0, 1, 2, 3, 4, 5, 6, 7])    # up the scale
```

This has a pleasant effect: whatever numbers you type, they are in key. Change the scale, and the same numbers give a different mood.

```python
Scale.default = Scale.minor     # all players, from now on
Root.default = 2                # the scale starts two semitones higher (D)

p1 >> pluck([0, 2, 4], scale=Scale.majorPentatonic)   # only this player
```

`oct` moves a player by octaves. `5` is the middle. The bass synths (`bass`, `sawbass`, `jbass`) already sound two octaves lower by themselves, so they stay at `5`. `bass` is also loud: `amp=0.2` is usually enough.

```python
p1 >> pluck([0, 2, 4], oct=6)    # an octave higher

b1 >> bass([0, 3, 4], oct=5, amp=0.2)
```

## 6. Rhythm and durations

`dur` is the length of a step in beats. One number applies to every step, a list is stepped through.

```python
p1 >> pluck([0, 2, 4, 7], dur=1/2)            # eighth notes

p1 >> pluck([0, 2, 4, 7], dur=[1, 1/2, 1/2])  # long, short, short
```

Notes and durations are two separate lists, each repeating on its own. Four notes against three durations take twelve steps to line up again. Much of the life in a pattern comes from such lists of different lengths.

`sus` is how long a note sounds, in beats and independent of the step (the length of the note, not the sustain level of a synth's envelope). `dur=1, sus=1/4` gives short notes with gaps; `sus=2` lets notes overlap.

A rest is a note that is not played. `rest(1)` in the list of durations waits for a beat:

```python
p1 >> pluck([0, 2, 4], dur=[1, 1/2, rest(1/2)])
```

The tempo is set on the clock:

```python
Clock.bpm = 124
```

## 7. Patterns

Lists are patterns. Renardo gives them a few extra abilities.

**Nesting.** A list inside a list alternates: each time round, the next one is taken.

```python
p1 >> pluck([0, 2, [4, 7]])     # 0 2 4, then 0 2 7, then again
```

**Calculating.** `P[...]` is a pattern you can do arithmetic with.

```python
p1 >> pluck(P[0, 2, 4] + [0, 1])     # 0 3 4 1 2 5: the lists combine

p1 >> pluck(P[0, 2, 4] * 2)          # 0 4 8
```

**Ready-made patterns.** A few of the most useful:

| Pattern | Gives |
| --- | --- |
| `PRange(8)` | 0 to 7 |
| `PRand([0, 2, 4])` | one of them at random, every step |
| `PWhite(0, 1)` | a random number between 0 and 1 |
| `PDur(3, 8)` | durations that spread 3 hits evenly over 8 steps (a euclidean rhythm) |
| `PStep(4, 7, 0)` | 0 0 0 7: every fourth step is the 7 |

**Changing a pattern.** Patterns have methods such as `.reverse()`, `.shuffle()`, `.rotate()`, `.stutter(2)` and `.mirror()`.

In JamCoder, `Alt+I` on a pattern shows its first values, so you can check what it does before it plays.

## 8. Chords

A tuple (round brackets) plays its notes together.

```python
p1 >> pads([(0, 2, 4), (3, 5, 7)], dur=4)    # two chords, four beats each
```

Since patterns can be added, a chord shape can be laid over a line of root notes:

```python
p1 >> pads(P[0, 3, 4, 3] + (0, 2, 4), dur=4)   # the triad on each root
```

A tuple for `delay` plays the notes of a chord one after the other, like a strum: `delay=(0, 0.1, 0.2)` holds each note back by that many beats.

## 9. Drums and samples

The `play` synth takes a string instead of notes. Every character stands for a sample:

| Character | Sample |
| --- | --- |
| `x` | kick |
| `o` | snare |
| `-` | closed hi-hat |
| `*` | clap |
| space | a rest |

```python
d1 >> play("x-o-")

d1 >> play("x-o[--]")       # square brackets: two hits in one step

d1 >> play("x-o(-*)")       # round brackets: alternate each time round

d1 >> play("x-o-", sample=2)    # another file of the same sound
```

Every character has a folder of files; `sample` picks one of them. There are many more characters than the four above. `F2` opens the browser, where you can hear every sample and insert it at the cursor.

Layer several drum players rather than writing one long string. It keeps each of them easy to mute and to change:

```python
d1 >> play("x   x   ")
d2 >> play("  o   o ", amp=0.8)
d3 >> play("-", dur=1/4, amp=0.5)
```

Whole files, a drum loop or a vocal, play with `loop`: its name and how many beats it lasts. A second argument says from which beat it starts; a list plays slices of it:

```python
l1 >> loop("foxdot", dur=8)

l1 >> loop("foxdot", P[0, 2, 4, 6], dur=2, sus=1)
```

`Shift+F8` shows a loop in the sample editor, with its beats, to cut and slice it. JamCoder brings a sample pack of its own beside Renardo's: `spack=1` plays the characters from it, `spack=[0, 1]` takes turns. `once(l1)` plays a loop or a sample a single time instead of again and again.

Your own samples: add their folders in the settings (`Ctrl+,`, page *Samples & recording*).

## 10. Synths

A synth is an instrument in SuperCollider. Renardo comes with many: `pluck`, `bass`, `pads`, `keys`, `saw`, `bell` and more. The synth tab of the browser (`F2`) lists them all, plays a short preview and shows their parameters.

Every synth understands the same basic parameters:

| Parameter | Meaning | Typical values |
| --- | --- | --- |
| `dur` | step length in beats | `1`, `1/2`, `1/4` |
| `sus` | how long a note sounds | like `dur`, or longer |
| `amp` | volume | `0` to `1` |
| `oct` | octave | `3` to `6` |
| `pan` | left to right | `-1` to `1` |

Change the synth of a running player by running the line again with another one. The player keeps its place in time.

## 11. Parameters and effects

Effects are just more keywords on a player. They cost nothing while they are 0 and switch on when you give them a value.

| Effect | Keyword | What it does |
| --- | --- | --- |
| low-pass filter | `lpf=800` | cuts everything above 800 Hz: darker |
| high-pass filter | `hpf=400` | cuts everything below: thinner |
| reverb | `room=0.5, mix=0.3` | room size and how much of it |
| echo | `echo=0.5` | repeats after half a beat |
| chop | `chop=4` | cuts each note into 4 pieces |
| distortion | `drive=0.3` | overdrive |
| bitcrush | `crush=8` | lowers the sample rate: gritty |
| vibrato | `vib=4` | pitch wobble |

```python
p1 >> pluck([0, 2, 4, 7], dur=1/4, lpf=1200, room=0.4, mix=0.2)
```

Like notes, every parameter can be a pattern:

```python
p1 >> pluck([0, 2, 4, 7], dur=1/4, amp=[1, 0.5, 0.7, 0.5], pan=[-1, 1])
```

You can also set a parameter on a running player, without touching its line:

```python
p1.lpf = 600
```

JamCoder's completion lists the effects with their parameters, and `F1` on a keyword explains it. To find a value by ear, put the cursor on the number and press `Alt+↑` / `Alt+↓`, or press `Ctrl+E` for a slider.

## 12. Values that change over time

A pattern moves one step per note. A **time variable** changes with the clock, whatever the player does.

`var` steps through values, each held for a number of beats:

```python
chords = var([0, 3, 4, 2], 4)          # a new root every 4 beats

b1 >> bass(chords, dur=PDur(3, 8), amp=0.2)
p1 >> pads(chords + (0, 2, 4), dur=4)  # both follow the same progression
```

This is the usual way to give a set a chord progression: one `var`, and every player refers to it.

`linvar` glides between values instead of stepping:

```python
p1 >> pluck([0, 2, 4], dur=1/4, lpf=linvar([400, 4000], 16))   # opens and closes over 16 beats
```

`sinvar` does the same along a sine curve, `expvar` along an exponential one.

## 13. Variations

A set lives from change. These are the common tools, from small to large:

- **Run the line again** with a number changed. This is the main move of live coding.
- **`every`** applies a change at regular intervals:

  ```python
  p1 >> pluck([0, 1, 2, 3], dur=1/2).every(4, "reverse")   # backwards every 4 beats

  d1 >> play("x-o-").every(8, "stutter", 4)                # a roll every 8 beats
  ```

- **`follow`** makes one player play what another plays:

  ```python
  b1 >> bass([0, 3, 4, 2], dur=4, amp=0.2)
  p1 >> pluck(dur=1/2).follow(b1) + [0, 2, 4]
  ```

- **Random choice** with `PRand` keeps a line from repeating exactly.
- **A copy of the block.** `Ctrl+D` duplicates the block below itself. Change the copy and run it, and the original stays as the way back. `Alt+PgUp` and `Alt+PgDn` also step through the versions of a block you have run.
- **Mute and solo** (`Ctrl+M`, `Ctrl+Shift+M`) are variations too: taking the drums out for four bars is often the strongest change you can make.

## 14. It is all Python

Everything in a set is ordinary Python, and you can use all of it.

**Variables** keep things you use in several places:

```python
riff = P[0, 2, 4, 7, 4, 2]

p1 >> pluck(riff, dur=1/4)
p2 >> bell(riff + 2, dur=1/2, amp=0.4)
```

**Functions** bundle moves you make often:

```python
def drop():
    d1.stop()
    b1.lpf = 300

def back():
    d1 >> play("x-o-")
    b1.lpf = 0
```

Run the block with the definitions once. After that a line with `drop()` is all you need when you play live.

**Loops and lists** build patterns:

```python
steps = [n * 2 for n in range(8)]
```

**Groups** address several players at once:

```python
drums = Group(d1, d2, d3)

drums.amp = 0.6
drums.stop()
```

**The clock** can call a function later:

```python
Clock.future(16, drop)      # in 16 beats
```

Two things to keep in mind. A player name such as `p1` exists from the start, so do not use these names for your own variables. And `print()` output appears in JamCoder's console (`F4`), which is handy for checking what a function did.

## 15. Writing faster: presets, macros, snippets

When you play live, every keystroke counts. JamCoder turns a few letters into whole lines; `Tab` does it, `Ctrl+Z` takes it back in one step.

**Presets** are sounds by name, the `:` right after the synth. `p1 >> pluck:soft` and `Tab` becomes the player with the preset's keywords written out, the notes to fill in first:

```python
# pluck:soft
p1 >> pluck([0, 2, 4, 7], dur=1/2, amp=0.8, sus=2, lpf=1500, room=0.4, mix=0.3)
```

The drum patterns are the presets of `play`: `d1 >> play:house`. A sound you made yourself becomes one with a right click on its line, *Save preset…*.

**Macros** start with `:` where a value goes, where Python can have no colon. Typing the `:` there lists those that fit:

| You type | It becomes |
| --- | --- |
| `p1 >> pads([:C, :Am7` | the chords as degrees of the line's scale: `[(0, 2, 4), (5, 7, 9, 11)` |
| `p1 >> pluck([0, 2], :dub` | effects for any synth: `echo=0.5, room=0.6, …` (also `:space`, `:lofi`, `:dirt`, `:dry`) |
| `p2 >> :p1` | the call of `p1`, to change into a second player |
| `p1 >> pluck([0, 2]):rev4` | `.every(4, "reverse")` (also `:shuf`, `:rot`, `:mirror`, `:stut`, `:jump`) |
| `:harm2` under a player | a second voice that follows it two steps higher: `p2 >> pluck(p1.pitch) + 2` |
| `lpf=:lin400-4000/16`, `dur=:e3/8` | `linvar([400, 4000], 16)`, `PDur(3, 8)` |
| `lpf=:knob` | with a controller: move a knob, and it is written there |

Your own macros are small files with a trigger (Code > Macros > *New macro…*).

**Snippets** are templates for whole lines: `Ctrl+K` lists them (drums, a bass line, a chord progression, `every`, `follow`, a MIDI synth …), `Tab` goes from value to value. Select a few lines and `Ctrl+Alt+N`, and they are one of your own.

While you type a note list, a small stroke at each number shows how high the note sounds, as on a piano roll. For more than a few notes there are two editors: `Ctrl+Alt+D` on a `play("…")` line opens the **beat editor**, a grid of steps, one row per sample; `Ctrl+Alt+I` opens the **piano roll** for the notes of a line. Both play what you set while the set runs and write it back with *apply*.

## 16. How a live set file is built

A set is one Python file that you play from top to bottom, more or less. Most sets settle into the same shape:

```python
# ---- setup: run once at the start ----
Clock.bpm = 120
Scale.default = Scale.minor
Root.default = 0

# ---- material: patterns and progressions ----
chords = var([0, 3, 4, 2], 4)
riff = P[0, 2, 4, 7, 4, 2]

# ---- helpers ----
def drop():
    d1.stop()
    b1.lpf = 300

# ---- drums ----
d1 >> play("x   x   ")

d2 >> play("  o   o ", amp=0.8)

d3 >> play("-", dur=1/4, amp=0.5)

# ---- bass ----
b1 >> bass(chords, dur=PDur(3, 8), oct=5, amp=0.2)

# ---- chords and lead ----
p1 >> pads(chords + (0, 2, 4), dur=4, room=0.5, mix=0.3)

l1 >> pluck(riff, dur=1/4, amp=0.6, lpf=linvar([600, 3000], 16))

# ---- transitions ----
drop()

Clock.clear()
```

What makes this shape work:

- **Setup and material come first**, because the players below depend on them. Run these blocks before anything else.
- **One player per block.** You start, change and stop each voice on its own.
- **Headings as comments** let you find your way under pressure. Code > Insert banner makes large ones, and bookmarks (`Ctrl+B`, `F3`) jump between sections.
- **Prepared variations** sit next to their player, commented out or as a second block, ready to run.
- **The end is in the file too:** a block that brings the set down and a `Clock.clear()`.

JamCoder can start every new file with a header of your own (settings, page *Editor*, *new file*), for example the setup block.

Lines with a comment that begins with `#!` are private: they do not appear in the projection. Use that for notes to yourself.

## 17. Playing a set

A few habits that make playing live calmer:

- **Start with one thing** and let it run. A kick alone for eight bars is fine.
- **Change one thing at a time**, and listen before the next.
- **Land changes on the bar** with `Ctrl+Alt+Enter` when they should hit the one.
- **Take things away** as often as you add them.
- **Know the two exits.** `Ctrl+.` stops all players. `Ctrl+Shift+.` (panic) also silences notes that hang.
- **Save a scene** (`Ctrl+Alt+S`) before a risky rebuild. It is a snapshot of the whole text that you can bring back.
- **A typo does no harm.** The line with the error is marked, and the music goes on as it was.
- **Listen first.** With headphones on a second output, `Alt+Shift+Enter` runs a block into the cue: only you hear it. `Ctrl+Shift+H` then puts the player into the hall.
- **Get back.** After a stop or panic, `Ctrl+F10` starts again what played, at the next bar.

For hands-on control, the mixer (`F6`), Player (`F7`) and the controls (`Shift+F7`) put volume, mute and every parameter on faders and knobs, with the mouse or a MIDI fader box (the built-in lessons "Mixer, Player and Controls" and "Controllers"). Any other controller with knobs, faders, buttons or pads gets the same with a small device file (lesson "Controllers"). A keyboard can be played and recorded into the set (lesson "Keyboard"), the launcher (`F8`, or the pads of a grid controller) starts your blocks as clips and whole scenes (lesson "Launcher"), a `MidiOut` player plays a hardware synth (lesson "Playing MIDI instruments"), and several devices work together (lesson "Controllers"). The looper (`Shift+F11`) records your audio input as a loop in time, and the sample editor (`Shift+F8`) cuts and slices it; `a1 >> audioin(dur=4)` plays the input live, with effects. `Shift+F12` records your set, sound or video, and `F5` shows the code big for the audience (lines with a `#!` comment stay private). Lessons 14 and 15 go through writing fast and playing the set.

## 18. Jamming together

In a session several people write in the same text. Everyone sees the cursors and edits of the others, and anyone can run a block.

**The sound comes from one machine,** the host's. Guests need JamCoder but neither Renardo nor SuperCollider: their code is sent to the host and played there.

To set it up:

1. The host chooses Session > Host session. The status line shows a line with address, port and token.
2. Each guest chooses Session > Join session and enters that line. The host is asked for each and lets them in.
3. Session > Leave session ends it for the one who leaves.

All machines must reach each other over the network, so the same Wi-Fi or cable network is the simple case. A guest runs code on the host's machine, so let in only people you trust.

Some agreements make a jam work musically:

- **Share the names.** Decide who has the drums (`d1`, `d2` …), the bass (`b1`), the leads (`l1`). Two people changing the same player overwrite each other.
- **Share the material.** Put the tempo, the scale and the chord `var` at the top and let everyone refer to them. Then one person can change the progression for all.
- **Leave room.** With four people, not everyone plays all the time.
- **Talk in comments.** A line like `# drop in 8 bars?` is seen by everyone at once.

In the projection, every participant gets an area of their own, so the audience sees who is writing what.

## 19. Where to go from here

- **Help > Tutorials** in JamCoder: short lessons to play through.
- **Help > Examples**: complete small pieces to take apart, among them seven styles with scenes for the launcher.
- **Help > Cheat sheet**: keys and the most used code on one page.
- **The browser** (`F2`): listen through the synths and samples; much of a personal sound comes from knowing them.
- **The [user manual](manual.md)** for everything about JamCoder itself.
- **[renardo.org](https://renardo.org/)** for Renardo's own documentation.

The best next step is to play: start a beat, change one number, and listen.

## Licence

© 2026 Sebastian Stetter. This text and its pictures are licensed under [Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)](https://creativecommons.org/licenses/by-sa/4.0/) ([licence text](LICENSE-CC-BY-SA-4.0.txt)). The code examples are also released under [CC0](https://creativecommons.org/publicdomain/zero/1.0/): use them without any conditions.
