# JamCoder – User Manual

JamCoder is a live coding audio workstation. It plays [Renardo](https://renardo.org/). You write code, start it with one key and see in the text what is sounding. This manual walks through the main moves. Every key is also in the menus; `Ctrl+P` opens the list of all commands, Help > Keys the list of all keys.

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

**SuperCollider's extra UGens (sc3-plugins).** Some of Renardo's synths, such as `radio`, use UGens from the sc3-plugins. Without them those synths stay silent; the log names them after the start ("still missing: …"). The server part must be installed, not only the classes: on Debian and Ubuntu the package `sc3-plugins-server`, on other systems the sc3-plugins release for your SuperCollider version. Then quit JamCoder with Run > Keep engine running on quit switched off, so that Renardo ends too, and start it again: the server loads plugins only when it starts.

**Then JamCoder.** Download the zip file `jamcoder-<version>.zip` from [github.com/tuxintrouble/jamcoder](https://github.com/tuxintrouble/jamcoder/releases) (Releases), unpack it where the folder can stay, and start the install script in it:

| System | Start |
| --- | --- |
| Windows | double-click `install.bat` |
| macOS | double-click `install.command` |
| Linux | `./install.sh` |

The script creates a private Python environment inside the folder, downloads what JamCoder needs (this takes an internet connection once), says what is still missing, and adds JamCoder to the start menu. After that, start JamCoder from the start menu or, on Linux, with `jamcoder` in a terminal.

**If JamCoder does not find Renardo.** JamCoder looks for the program `renardo` on the PATH and in the folders where pipx, pip and uv usually put it. If it is somewhere else, or was installed only after the terminal was opened, enter its full path in the settings (`Ctrl+,`, page *engine*, field *Renardo*) and choose Run > Restart engine. To find it, type `where renardo` (Windows) or `which renardo` (macOS, Linux) in a new terminal. If that finds nothing on Windows, `dir /s /b %USERPROFILE%\renardo.exe` searches all your folders (it takes a while). Usual places:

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

For the newest fixes and features before they are released: `git clone https://github.com/tuxintrouble/jamcoder.git`, then `python3 scripts/install.py` in that folder (Windows: `py scripts\install.py`). `git pull` updates it; restart JamCoder, and Renardo too (Run › Restart engine). If an update needs a new library, run the script again.

## 2. The window

![The main window](images/window.png)

- **At the top** are the menus and the tabs with the open files; at the right of the tabs the load of CPU, RAM and SuperCollider as thin bars (the tooltip has the numbers), and the `panic` switch.
- **Left of the text** is the player strip: channel number, state and the switches `S`, `M`, `B` for each player (section 4). It takes room only when the text has players.
- **In the middle** is the editor. What is sounding is highlighted in the text.
- **At the right** (or at the bottom, View > Arrange) is the console with Renardo's messages (`F4` shows and hides it; in the picture it is hidden; while empty it says what it is for), with a `clear` button, and, if you want it, the OSC stream (`Shift+F4`, off at first), also at the right.
- **Below**, when it is shown, is one of four views in one place: the mixer (`F6`), a strip per launcher column; the player view (`F7`), the mixer strip and all parameters of the player at the cursor; the fixed controls (`Shift+F7`), pages of parameters you chose from any player; the launcher (`F8`), the grid of clips. The same key again hides it, `Shift+F6` goes on to the next view. A pad controller such as the APC mini can show its own picture there too (View > Pad controller).
- **At the very bottom** is the status line. At the left MIDI and the keyboard: a click on *midi* shows or hides the controller, a click on *keys* opens the keyboard. At the right the last message, tempo and bar, and the state of the connection. In a narrow window MIDI and keyboard give way first.

View > Arrange sets where the console and the OSC stream sit: at the bottom, at the right or in a window of their own. *Controller in a window* and *Keyboard in a window* there take a device out of the dock or put it back.

An empty editor shows the most important keys until you type the first letter.

## 3. Playing code

A **block** is everything between two blank lines. Put the cursor into it and press a key:

| Key | What it does |
| --- | --- |
| `Ctrl+Enter` | run the block |
| `Alt+Enter` | run only the line |
| `Ctrl+Shift+Enter` | run all of the tab |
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
| `S` | `F10` | stop or start the player |
| `M` | `Ctrl+M` | mute and unmute |
| `B` | `Shift+F10` | stop or start at the next bar |
| – | `Ctrl+Shift+M` | solo |

The dot in front shows whether the player runs. The number is its channel on the controller. When a player appears in several blocks, only the lines of the block it plays from are lit; on its other lines the dot shows dimmed (the switches work the same everywhere). View > Player buttons hides the switches (the keys still work); the line numbers go in the settings (page *editor*, *left of the code*).

`once(p1)` below a player line plays the player's next event one time, then stops it; the sound rings out. For a sample or loop that should not repeat, also as a launcher pad (snippet `once`). `once(p1, now=True)` does not wait for the bar (a pad with it fires at once) and ends what `p1` still sounds from its last `once`, as a sampler's pad retriggers; `cut=False` lets the sounds overlap.

`Ctrl+/` comments the lines out or back in. Players of these lines stop when you do. To work on the text only, turn that off in the settings (editor page, "comment out").

## 5. Help while writing

![Completion](images/completion.png)

- **Completion:** The list opens by itself at the first letter you type (Settings: after 1–3 letters, or off). `Ctrl+Space` opens it any time, a blank closes it. It knows synths, parameters, effects, scales and free player names. `Tab` or `Enter` takes the highlighted entry (`Enter` on a word that is already complete starts a new line), `Esc` closes the list.
- **Help for a word:** `F1` explains the word under the cursor. Resting the mouse on it does the same.
- **Inspect a pattern:** `Alt+I` shows the first values of a pattern without playing anything.
- **Snippets:** `Ctrl+K` inserts building blocks; below the list you see the code of the one chosen. `Tab` jumps through their gaps. Code > Snippets > New snippet makes your own.
- **Banner:** Code > Insert banner puts a large heading into a comment, to structure long sets.
- **Find and replace:** `Ctrl+F` and `Ctrl+H`, on with `Ctrl+G`; *word* finds `d1` but not `d12`. `Alt+G` goes to a line, `Ctrl+Shift+O` to a player from a list of all of them.
- **Bookmarks:** `Ctrl+B` sets or removes one, `F3` jumps to the next.
- **Duplicate a block:** `Ctrl+D`. Indent selected lines with `Tab` or `Ctrl+I`, back with `Shift+Tab` or `Ctrl+Shift+I`.
- **Lines:** `Ctrl+Shift+↑` / `Ctrl+Shift+↓` move the selected lines (or the cursor's), `Ctrl+Shift+D` doubles them, `Ctrl+Shift+K` deletes them. Pasted lines take the indentation of the cursor's line. `Ctrl+Z` takes back a word at a time. `Ctrl+Backspace` and `Ctrl+Delete` delete a word. `Home` goes to the start of the code, a second time to the start of the line.
- **Brackets:** `(`, `[`, `{` and quotes come with their partner; typing the closing one steps over it, `Backspace` in an empty pair deletes both, and a selection goes inside. Turn it off in the settings (editor page, "typing"). The bracket at the cursor and its partner are marked, and so are the other places of the name the cursor is in, for example every `d1`. A thin line after 80 characters marks how long a line should get (settings, editor page, "typing": another width or off).
- **Signature:** right inside a synth's brackets, `pluck(`, the status line names what it takes.

The status line warns when something is wrong, for example an unknown synth.

## 6. Changing numbers live

![A slider at a number](images/slider.png)

- **In steps:** Put the cursor on a number and press `Alt+↑` or `Alt+↓`. If the player runs, you hear the change at once.
- **Slider:** `Ctrl+E` or `Ctrl`+click opens a slider at a parameter such as `lpf=800`, also on a number in its list or pattern: `lpf=[400, 1200]`, `amp=var([0.5, 1], 4)`, `pan=P[-1, 1]`. Drag it with the mouse or use the arrow keys.
- **MIDI learn:** Press `Ctrl+L`, then move a knob or fader on any device you use (settings, page *devices*). That control replaces the number in the code: `jcmidi.cc(16)` for a controller (`jcmidi.cc(16, "nanoKONTROL2")` when another device runs too, `ch=2` when the control sends on another MIDI channel than 1), `jckey.cc(7)` for a knob of the keyboard (the Keystation's volume), `apf[1]` … `apf[9]` for the free faders of an APC mini without the mode *mixer*.

## 7. Browser for samples, synths, effects, scales

![The sample browser](images/browser.png)

`F2` opens the browser at the tab it showed last: samples, synths, effects or scales. The Tools menu opens each one directly. Inside it, `Ctrl+Tab` and `Ctrl+Shift+Tab` (or `Ctrl+PageDown` and `Ctrl+PageUp`) step through the tabs, `Ctrl+1` to `Ctrl+4` go to one directly. Every tab has the same row at the top: a search, `favourites` (show only those), `★` (mark or unmark the one chosen), `play` (listen first; also the space bar; a new one ends the last), `stop` (ends what plays; closing the browser does too) and `insert` (at the cursor). Choosing an entry, with the mouse or the arrow keys, shows it but plays nothing; the space bar plays it, `Enter` inserts it, a double click too. The list has the keys as soon as a tab opens; from the search, `↓` or `Enter` goes into it, and in the samples tab `→` and `←` go between characters and files. Effects and scales have nothing to play. Synths are found by name or parameter, effects also by what they do, scales by name or semitones. A synth goes in as a new player, an effect as `name=default`, a scale as `Scale.default = Scale.name`.

The samples tab lists the characters of a play string first, then the folders `loop()` plays from: Renardo's loops, the sample folders set in the settings, and the JamCoder sample pack with its subfolders. Your own samples (bounced ones, those of your own folders) stand out in the accent colour and in italics, under their character too. The search finds characters, descriptions, folders and, from two letters on, file names. `insert` puts in `play("x", sample=n)` for a character and `loop("folder/name")` for a file of a folder; on an empty line a new player `l1 >> loop(…)`. A right click on a character or a file and *open folder* opens your file manager in the sample's folder, with the file selected where the system can do that.

**Sample packs.** Renardo's samples are pack 0, the JamCoder pack is pack 1; `spack` picks the pack and `sample` counts from 0 in each: `play("x", spack=1, sample=0)`, also as a pattern (`spack=[0, 1]`). A pack has a folder per character as Renardo's does (`x/lower`, `x/upper`, `_/hyphen`); a character it lacks plays from Renardo's. More packs are folders `2_name`, `3_name` … next to Renardo's `0_foxdot_default` (`~/.config/renardo/samples` on Linux), as Renardo names them; should Renardo have a pack 1, the JamCoder pack takes the next free number. Renardo knows `spack` but does not act on it; JamCoder does, so a set with `spack` runs in Renardo alone too, with Renardo's pack. The browser numbers a pack's files `1·0`, `1·1` …, and `insert` writes `spack=` with `sample=`.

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

### Cutting a sample: the sample editor

Put the cursor on a `loop(…)` line and press `Shift+F8` (View > Sample editor). A window shows the waveform of the file Renardo plays for that line, with its beats and bars. The highlighted stretch is the cut: what the line plays. Anywhere else `Shift+F8` asks for a sound file; *open…* in the window opens another one.

![The sample editor: a loop in four slices, played as 1 3 3 –](images/sample_editor.png)

- **Start and end:** drag the two markers. They snap to the grid (1/16 to a bar, or off); hold `Shift` to place them freely.
- **Slices:** cut the stretch into 2 to 16 equal slices. The row under the waveform says which slice plays at each step: click a step to choose its slice from a list, right-click to leave it out (and again to bring it back). Or type them into *order* at the bottom, a number for each step and `-` for one left out: `1 3 3 -`. *in order* undoes the shuffle. In the cut the waveform shows what plays at each step; the file as it is lies behind it as a shadow.
- **Listen:** a click in the cut plays the step there. *▶ cut* (or the space bar) plays the cut as the line will, slices in their order and the ones left out silent, round and round until *■*. A line moves over the waveform where it plays.
- **tempo:** the file's tempo. JamCoder guesses it from the length and `dur` (or the clock); if the bars do not sit on the beats, type the right one.

*apply* (`Ctrl+Enter`; *apply ●* while there are changes) writes the cut into the line, and a playing player hears it right away. A file opened from disk becomes a new player, `s1 >> loop(…)`, below the block at the cursor; *apply* writes into it from then on. The file itself is never changed; the cut is only code:

<!-- no-check -->
```python
l1 >> loop("rec/take1", 2, dur=4, tempo=120)                           # from beat 2, four beats
l1 >> loop("rec/take1", [0, 2, 1, 3], dur=1, tempo=120)                # four slices, shuffled
l1 >> loop("rec/take1", [0, 2, 1, 0], dur=[1, 1, 1, rest(1)], tempo=120)  # the last left out
```

**save…** writes the cut as it plays (slices in their order, the ones left out silent) into a WAV file of its own, by default next to the original as `…_cut.wav`. The window then shows that file, and *apply* puts it into the player in place of the original: `l1 >> loop("rec/take1_cut", 0, dur=6, tempo=120)`. **save trimmed…** keeps only the ends cut off, as `…_trim.wav`: the stretch between the markers as it is in the file, slices and order left aside. Use them to keep a trimmed take, or before *stretch*.

**stretch** fits the file to the tempo without changing its pitch: the line becomes `l1 >> stretch("rec/take1_cut", 0, dur=6, tempo=120)`, Renardo's `stretch` synth, which plays the whole file over `dur` beats (grain by grain, so it may sound a little grainy). Without it, `tempo=` follows the clock by playing faster or slower, which also moves the pitch. `stretch` plays a whole file only: for a part of one, *save…* the cut first. Untick it to go back to `loop`.

The second value of `loop` is where it starts, in beats of the file; `tempo=` tells Renardo the file's tempo, so the loop follows the clock when you change it. WAV files are read directly; FLAC, AIFF, MP3 and OGG need ffmpeg.

### Live looping: the looper

File > Looper (`Shift+F11`) opens the looper. It records your audio input in step and plays the take back as a loop, without a gap.

![The looper: input, gain, level and the last take over its bars](images/looper.png)

- **Before you record:** choose the *input* (1 is the first, as with `audioin`; *stereo* takes it and the next) and set the *gain* until the level moves well without turning red (double-click the slider: 0 dB). *hear it* sends the input to the speakers, also while it records. What is recorded is the input after the gain.
- **length:** *free* or 1 to 16 bars. A free take runs from ● rec to ■ stop (at most 32 bars): press both in time with your playing, JamCoder rounds them to bar lines and counts the bars from the tempo.
- **● rec** arms the take. With *count-in* the next bar clicks, one, two, three, four, and the take starts on the one after it: start playing there. Without it the take begins on the bar line nearest the press, also one just passed: while the window is open the looper keeps the input's last seconds, so what you played before you pressed is in the take. **■ stop** ends it on the bar line nearest the press, also a take with a length (it becomes shorter). If that line has passed already, the loop joins at the next bar. **✕** throws it away while it waits or records.
- **`Shift+F11`** opens the window, then works the take: it starts one, throws away the one still waiting, and stops the one recording.

In the take's last bar JamCoder writes a player below the block at the cursor and runs it. It plays from the first beat after the take, from memory; the file `rec/take1.wav` in the JamCoder pack is written afterwards.

<!-- no-check -->
```python
l1 >> loop("rec/take1", dur=16, tempo=120)
l2 >> loop("rec/take2", [4, 8, 0], dur=4, tempo=120)
```

Renardo starts a player only on a beat its whole `dur` divides. A take that does not fit the bar it ends on plays a bar at a time, from the right place (the second line: three bars ending on bar 6). It sounds the same.

Afterwards the window shows the take's waveform over its bars. If its notes come a little after the bar lines, your sound card adds that delay. Raise *later by* (often 5 to 20 ms) for the next takes. *edit* opens the sample editor on the take's line, to trim or slice it. The tempo should stay the same while it records.

## 8. Controller and keyboard

### Mixer, player view, fixed controls and launcher

Below the editor there is one place for four views. They work with the mouse, with or without a device; a device only moves what they show. `F6` shows the mixer, `F7` the player view, `Shift+F7` the fixed controls, `F8` the launcher; the same key again hides it, `Shift+F6` goes on to the next one (mixer, player view, fixed controls, launcher), and the tabs at the top right switch too. In the settings (page *general*, *in a window*: *views*) they get a window of their own instead, for a second screen; the keys work there too.

![The mixer (F6): a strip per launcher column](images/view_mixer.png)

**Mixer (`F6`).** A strip per column of the launcher: the players in the order they first appear in the text, or a group marked `# [strip]`. The strip's name is in the track's colour: full while the player sounds, dimmed when it is stopped or muted, blinking while it waits for the bar. Each strip has a pan knob, a volume fader and four buttons: `S` stops or starts the player now, `R` at the next bar (it blinks while it waits), `M` mutes it, `◎` solos it. The fader sets the player's `amplify`; it does not touch your code, so a new `Ctrl+Enter` keeps the level. Below it the value as you would write it (`amplify`, `1.00` as written) and the level in dB (`0.50` is `-6 dB`); a double click on the fader goes back to `0 dB`. Left of the fader a thin bar shows what the strip's players sound now: the average as a bar, the peak as a line that waits a moment before it falls. The bar is green up to -12 dB, yellow up to -3 dB and red above; the scale spreads its top, as DAW meters do. A small lamp above it lights red for two seconds when the peak reaches 0 dB. The bars run only while the mixer or the player view is shown. A mute stays until you lift it, also when the player stops and starts again; `M` is then dimmed. Banks of 8 strips lie side by side; the bank a device works is underlined, and the view scrolls to it. The strip of the player at the cursor has a frame.

**Master.** At the right of the mixer, always in view: the volume of everything that sounds, after every player (also those that have no strip). Its bar shows the sum, so red there means the output clips. A double click goes back to `0 dB`. The ninth fader of an APC mini moves it; for another control, right-click the master, choose *learn a control* and move the knob or fader, e.g. the volume fader of a keyboard (a keyboard's volume fader then moves the master only). JamCoder remembers that control; *forget* in the same menu lets it go. After a restart of the engine the master is back at `0 dB`.

![The player view (F7): the strip, then every parameter of the player at the cursor](images/view_player.png)

**Player view (`F7`).** The player at the cursor: on the left the same strip as in the mixer, then its parameters on pages of 14, side by side. **Your code sets the order:** page 1 holds the parameters the code gives the player, in the order they stand there (its calls, and lines such as `b1.room = 0.3`); one you type later goes to the end. The others follow from page 2 on, their line grey. A heading says where they begin: *in code* above page 1, *more* above the first page of the others. A control keeps its place while the player is there, also when turning it writes its parameter into the code; *sort* in the view's head (or *Code > Sort controls*) sorts them anew. The upper row holds the effects, the lower one the synth's own arguments, read from its SuperCollider file. The settings (page *player view*) change that: mixed in the code's order (row by row or column by column), no controls for parameters the code does not name, and parameters that never get a control (`dur, sus` at first). Turning a knob writes the value into the player's line, as if you had typed it, and the player plays it at once; a parameter not yet in the line is added, on a new line of its own (page *player view*, *new parameters*). A knob on a `var` or a pattern follows the value it plays and cannot be turned. The knob of the parameter at the cursor has a frame. The underlined page is the one a device works; `◀` and `▶` turn the pages. A right click on a knob, or `Ctrl+L`, learns it: the next control you move on any device drives it (`jcmidi.cc(n)` in the line).

**Fixed controls (`Shift+F7`).** Controls you choose yourself, each for one parameter of one player (`b1.lpf`), from all instruments and effects of the set. Unlike the player view they do **not** follow the cursor: you keep steering an instrument while the cursor is somewhere else. A page has two rows of 8, knobs above and faders below. Moving one writes the number into that player's line (the line of the block it ran last, else its first) and the running player hears it at once, as in the player view. A parameter that is a `var` or a pattern is locked and says *var* or *pattern*; a player without a line says *no line*. `◀` and `▶` turn the pages; after the last page there is always a free one. **To fill them,** right-click a control in the player view and choose *b1.lpf to fixed*: it goes into the first free place of its row on the page shown (effects to the knobs, the synth's own arguments to the faders; on a full page to the next). In the fixed controls a right click gives *learn b1.lpf* (MIDI learn, as in the player view) and *remove*. The pages are lines of your set, one per page, which JamCoder writes and reads itself, also before they ran:

```python
jcfix.page(1, knobs=["b1.lpf", "b1.room", "p1.echo"], faders=["b1.atk", None, "p1.rel"])
```

`None` leaves a place free. Running the line only checks it.

![The launcher (F8): a column per player, a row per variation](images/view_launcher.png)

**Launcher (`F8`).** The grid of your blocks, described below with the APC mini: a click on a pad runs its block at the next bar, `Shift`+click stops its player, `▶` starts a whole row. The `■` under a column stops its player at the bar (`Shift`: mutes it), the last `■` stops all of them. A pad that plays, pressed again, runs its block again, as a clip in Ableton (settings, page *devices*, *a playing pad*: *stops* makes it a switch). Until the bar a launched pad blinks; its column's `■`, `Shift` on the pad or `F10` on its line cancels the launch, and launching another block of the same player replaces it. The pads share the view's width; a label too long for its pad ends in `…`, the tooltip has all of it.

**Devices.** A device with a device file (JamCoder brings them for the nanoKONTROL2, the APC mini mk2 and the Launchpads) is a *device* in the settings, page *devices*, with a tick for each mode it is there for: *mixer* (its faders and knobs work the strips of the mixer), *instrument* (they work the page of the player view), *fixed* (they work the page of the fixed controls), *launcher* (the launcher is shown; a pad controller's pads launch the clips in every mode). Any combination works. Its mode button (`CYCLE` on the nanoKONTROL2) goes round the ticked modes in this order and shows that view. The file also says how wide a bank of the mixer and a page of the player view are: 8 columns for most devices, 16 for one with 16 faders; a device with 16 columns reaches the next page of the fixed controls with controls 9–16. **For your own controller, write such a file:** [Describe your own controller](devices.md) goes through it step by step. Its track buttons choose the player, in the mixer the bank; its page buttons (`MARKER`) turn the pages of the player view and of the fixed controls. A control picks a value up only when it reaches it (soft takeover); the knob or fader on screen flashes when it does.

**In code.** Seven names reach the views and devices from your set, with or without a device. They are longer than two characters, so they never hide one of Renardo's players (`d1`, `kb` …):

```python
drums = Group(d2, d3)         # a Group gets one strip
jcmix.strips(d1, b1, drums)   # strips 1, 2, 3 of the mixer, for the view and every device that mixes
jcmix[5].bind(p1)             # strip 5; jcmix[5].unbind() and jcmix.clear() free them again
jcpar.focus(b1)               # the player view shows b1; jcpar.page(2) turns to its second page
jcfix.page(1, knobs=["b1.lpf"], faders=["b1.atk"])  # a page of the fixed controls
jclaunch.scene(2)             # row 2 of the launcher at the next bar; .launch(column, row), .stop(3), .stop_all()
l1 >> pluck([0, 2], amp=jckey.volume.amp())   # jckey is the keyboard
p1 >> pluck([0, 2], lpf=jcmidi.cc(16).hz(200, 8000))  # CC 16 of any device
p1 >> pluck([0, 2], room=jcmidi.cc(16, "nano", ch=2).f(0, 1))  # of the device named so, channel 2
```

What `jcmix` does not bind follows the text.

### Launcher: marks, scenes and colours

![The launcher: a column per player, a row per variation, the clips that play lit](images/grid_window.png)

Every player gets a column, in the order the players first appear in the text, and its blocks fill the column from the top, one per row. Write the variations of a player one below the other, each a block of its own (a blank line between them), and they lie one below the other on the pads. A pad runs its block, as `Ctrl+Enter` would, at the next bar; the pad of the variation a player plays lights up, also when you ran it in the editor, and a pad that waits for the bar blinks. A block with several players spans their columns. A block without players joins only when it is marked, in the column *code*. A block with `once(p1, now=True)` does not wait for the bar: a pad for a sound effect.

**Marks.** A mark is a comment in brackets in the block, every part optional: `# [fill orange @2]` gives a label, a colour (`red`, `orange`, `yellow`, `lime`, `green`, `mint`, `cyan`, `sky`, `blue`, `purple`, `magenta`, `pink`, `white`) and a fixed row (`@2`, or column and row: `@3,2`). Snippets (`Ctrl+K`, for example `scene`) write marks for you.

**Scenes.** A heading `# [scene chorus]` on a line of its own puts every block below it, up to the next heading, into one row: the first heading's blocks into row 1, the next into row 2, and so on, whatever their players. So you write a scene as a group of blocks. As in Ableton, launching a scene stops (at the bar) the players it has no block for; `keep` lets them play on: `# [scene drop keep h1 b1]`, or a line `# [keep h1]` under the heading. Two blocks of the same player under one heading: the lower one gets the pad. Once there are headings, the blocks above the first one (setup such as `Clock.bpm`) get no pad, unless marked with `@row`. The scene button's tooltip and the status line say the scene's name. `examples/launcher_demo.py` is a whole set built this way: five scenes, `keep`, pad names and a one-shot pad.

**Off the launcher, and groups.** `# [-]` in a block leaves out that block, `# [- d3 p9]` anywhere leaves out these players, `# [- begin]` … `# [- end]` everything in between. A group becomes one column and one strip when its line is marked, `drums = Group(d1, d2, d3)  # [strip]`, or when `jcmix` binds it. Its stop button and fader then act on all its players, and the blocks of its players lie in its column.

**Track colours.** Every player has a colour, shown in the pads, the launcher's column heads, the mixer's strip names and the player view. The settings (page *colours*) give them by name, in Python, a colour and its names or patterns: `green = ["d[0-9]*", "drums", "hh*"]`, `blue = "lo*"` (patterns as in a shell: `*` any text, `?` one character, `[0-9]` one digit; the first rule a name matches wins). JamCoder starts with presets: drums green, loops blue, pads orange, leads magenta, basses yellow, sound effects white; *load presets* on that page brings them back. Players no rule names get a colour nobody has yet, in the order they come in the text, so the same set has the same colours each time. A block's colour mark wins for its pad, and a player shows the colour of the marked block it ran last. In the editor a thin line in the block's colour runs left of the code (settings, page *editor*, *left of the code*: *block colours*).

**More than 8 columns or rows.** The launcher shows pages as wide as the device that launches (8 on an APC mini). On the APC mini, *shift* with the four right buttons below the pads (printed ▲ ▼ ◀ ▶) turns to the next columns or rows, up to 4 pages each way; on a Launchpad the first four round buttons at the top do it. The faders act on the columns shown. In code the columns count on across pages: `jcmix[9]` is column 1 of the second page.

### Devices

A device needs no code: in the settings (page *devices*) you say what its MIDI input is, and JamCoder starts it when it is plugged in. Each input is *not used*, a *keyboard* (it plays the keyboard, `F9`), a *controller* (a device with a profile, see *Knobs in your code*) or a *device* (a device file). A *device* gets a tick for each mode it is there for, any combination:

| Mode | What the device does |
| --- | --- |
| *mixer* | its faders and knobs work the strips of the mixer |
| *instrument* | they work the page of the player view |
| *fixed* | they work the page of the fixed controls |
| *launcher* | JamCoder shows the launcher; the controls mix if *mixer* is ticked, else they do nothing |

The mode button (`CYCLE` on the nanoKONTROL2) goes round the ticked modes in this order, and JamCoder shows that view; a device starts in *instrument* if it has it. JamCoder suggests: nanoKONTROL2 *mixer* + *instrument* + *fixed*, APC mini *mixer* + *launcher*, Launchpads *launcher*, keyboards *keyboard*.

**Pad controllers** (APC mini, Launchpad, or a device file of yours with a launcher part): the pads, stop and scene buttons always launch, whatever the mode. The faders follow the mode: in *mixer* and *launcher* they mix (only if *mixer* is ticked); in *instrument* they are the player view's fader row (fader 1 is the volume, as in the player view); in *fixed* the fixed controls' fader row. The ninth fader of the APC mini stays the master. On the APC mini, *shift* with stop button 1, 2, 3 or 4 chooses *mixer*, *instrument*, *fixed* or *launcher*; *shift* with 5 to 8 turns the pages.

JamCoder knows the nanoKONTROL2, the APC mini mk2 and the Launchpad X and Mini MK3 (the Launchpads are written from Novation's documentation and not yet tried on a device). Any other device you describe in a **device file**: [Describe your own controller](devices.md) goes through it step by step, from finding the numbers to pads that light up. The file also says how many columns the device has, and the mixer, the player view and the launcher make their banks and pages that wide.

**Several devices at once.** A nanoKONTROL2 to mix, an APC mini to launch and a keyboard to play all run together. Every device that mixes moves the same strips. The status line says `midi: 2 devices` when more than one is connected. Lesson 11 of the tutorials goes through it.

**One device mixes, another plays the effects.** Leave *mixer* unticked and a device does not mix. A pad controller's faders then touch no player's volume in the modes *mixer* and *launcher*; they are free for what you give them with MIDI learn (`apf[1]` to `apf[9]` on the APC mini). A nanoKONTROL2 with only *instrument* and *fixed* plays the player view and the fixed controls.

**Plugging in and out.** Every device may be plugged in or out while JamCoder runs; plugged in again, it carries on. The settings remember a device by its name, not by the numbers the system puts behind it, so it is found again after a restart.

**Knobs in your code.** For knobs, faders or pads you want to use in your code rather than in the views, say which number each control sends:

```python
mc = Controller("MiniLab")                 # part of the MIDI port's name
knobs = mc.knobs([74, 71, 76, 77])         # CC numbers, in the order of the device
hits = mc.pads(range(36, 40), channel=10)  # note numbers
l1 >> saw([0, 2, 4], lpf=knobs[1].hz(200, 8000), room=knobs[2].f(0, 1))
hits[1].press(lambda: d1.stop())           # something to do; .mute(b1) mutes and unmutes
```

The controller panel then shows a row for each group, with what each control drives; the mouse works its controls too. Knobs and faders are read as `jcmidi.cc(n)` is: `.f(lo, hi)`, `.i()`, `.hz()`, `.amp()`, `.pan()`, `.oct()`, `.deg()`, `.choice([...])`, `.on_change(function)`. `mc.learn()` names in the log what you move (`cc 74 (channel 1)`), `mc.learn("knobs", 8)` takes the next 8 controls you move as `knobs` and shows the line to keep. `mc.save("my minilab")` keeps the groups as a profile in `JamCoder/controllers` in your music folder; `Controller(profile="my minilab")` loads it, and `Controller()` alone finds the device that has one. Lesson 8 of the tutorials goes through it. Lines you need in every set can go into the startup code (settings, page *engine*).

**Pad controllers on real devices.** Tried on a device so far: none (the APC mini mk2 will be first). If you own one, or write a device file for another one, this is what to check, with the log open (`F4`):

1. The log says `connected: …` when you plug it in.
2. Each pad starts the clip at its place: top left is column 1, row 1. If pads are mirrored or shifted, the `pads` rule of its device file is wrong.
3. The buttons above or below stop their column, those on the right start their row, *shift* with a pad stops its player.
4. The pads light up in the clip's colour while it plays, flash while it waits for the bar, and go dim when it stops. If colours or blinking are wrong, its `lights` or `light()` are.
5. Faders (if any) change the volume of their column's player, the last one (`master`) of all.
6. Unplug it and plug it in again: it comes back with its lights.

Then tell us which model, which system, and what you changed.

**Docked or in a window.** The panels of devices (View > Pad controller) and the keyboard can be docked below the editor or have a window of their own. The settings change that for each kind (page *general*, *in a window*: pad controller, keyboard, other controllers); View > Arrange > *Controller in a window* and *Keyboard in a window* change it for the device shown. A docked keyboard plays the letter keys while it has the focus (click it); `Escape` or its `×` closes it.

**MIDI instruments.** `m1 >> MidiOut([0, 2, 4], channel=0)` plays a hardware synth, a drum machine or a DAW instead of a synth of Renardo's, on the same clock. Renardo sends through SuperCollider's first MIDI output; on Linux connect it to the device once, e.g. `aconnect SuperCollider:0 "MySynth"` (`aconnect -o` lists the outputs). `channel` counts from 0, `amp` is the velocity, `Clock.midi_nudge` moves all MIDI notes in time (seconds). Fixed note numbers, for a drum machine, need the chromatic scale: `scale=Scale.chromatic, oct=3, root=0` makes degree 0 note 36. Lesson 10 shows it step by step.

**Keyboard.** `F9` opens a piano; docked, `F9` hides it again.

![The keyboard](images/keyboard.png)

You play with the letter keys, the mouse or a MIDI keyboard. A key you hold shows its number as you would write it in Renardo. The numbers count in `Scale.default` from `Root.default`, as your code sets them: in C major C4 is `0`, D4 `1`, and a key between two steps lies halfway, so C#4 is `0.5`. Keys outside the scale fade, a mark on top shows the root. `Shift+F9` and `Ctrl+Shift+F9` step to the next and the previous synth, with the window open or not; the status line shows which one plays. In the lists for *synth*, *scale* and *root* a letter jumps to the entries that start with it (again: the next one). *scale* and *root* in the window choose another one; it holds until your code changes `Scale.default` or `Root.default`. `←` and `→` move the letter keys by an octave; the keys shown move along. *length* says how long a note sounds: *key* (the default) as long as you hold the key; *fixed* the synth's own length, as in a pattern. With *key*, `pads`, `keys`, `saw`, `bass`, `ambi` and `viola` hold their sound until you let go and then end as they would in a pattern; `pluck`, `blip`, `piano`, `epiano` and `sinepad` die away by themselves, and letting go fades out what is left in 0.2 s; most other synths are drawn out while you hold and fade out in 0.2 s. Synths that a long note would distort (such as `bbass`, `dbass`, `squish`, or those whose attack grows with the length) play their own length instead, like `pluck`. Synths without a pitch (noise, `audioin`, `loop`) are not in the list. The keyboard's volume fader sets how loud the keyboard plays (with the curve of `.amp()`; full until it is moved). It can steer something else instead, like a knob of the nanoKONTROL2: `jckey.own_volume = False`, then `amp=jckey.volume.amp()`, `room=jckey.volume.f(0, 1)`. `jckey.volume` is CC 7, the fader of the Keystation and most keyboards; any other knob is `jckey.cc(number)`, e.g. `lpf=jckey.cc(74).hz(400, 6000)`. Until it is moved a mapping gives its middle (or its `default=`). A sustain pedal (CC 64) on a MIDI keyboard keeps let go keys sounding until it comes up. The pitch wheel bends all notes of the keyboard, sounding and new, by up to 2 semitones (`jckey.bend_range = 12` for an octave); the mod wheel adds a vibrato of up to half a semitone. Both need a moment after Renardo starts, and a recording does not keep them. The space bar starts a recording with a count-in. The recording arrives in the editor as a new player and runs in time after `Ctrl+Enter`.

**Any MIDI keyboard.** The keyboard is not made for one model: it plays from any keyboard that sends notes, the one set to *keyboard* in the settings. It understands what keyboards have in common: notes with their velocity, the sustain pedal (CC 64), the mod wheel (CC 1), the pitch wheel, *all notes off* (CC 120, 123), and every other knob or fader through `jckey.cc(number)` (`jckey.volume` is CC 7). There is nothing more to set up. Pads and buttons of a keyboard (as on a MiniLab or a Launchkey) are a device of their own, with a device file or `Controller("MiniLab")`.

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

Tools > Projection settings sets the look:

![Projection settings](images/projection_settings.png)

The dialog shows only the fields that the choices made so far use.

- **layout:** The window can be split into areas. Each area shows code, the log, the OSC stream, a picture, a Markdown file, the camera or nothing, and next to its kind where the content comes from: a code area shows the current tab or a tab you choose (code in one tab, messages to the audience in another), a picture or Markdown area its file. A folder in a picture area is a slideshow, timed like the wallpaper's (background page). Every code area follows its tab as it is scrolled in the editor; the cursor stays in view while it is on screen. `first column` and `first row` say how much of the width and height the first part takes, in per cent (pick a value or type one, 10–90); the other parts share the rest, `even` splits evenly. They apply to every split of their direction. Below are the panels' style (`dots` lays a dot pattern over the picture), opacity, corners, frosted-glass blur, and how pictures fill their panels: `cover` fills the whole panel, cut to its round corners, `contain` shows the whole picture with a margin. The camera's `fit` does the same for a camera area.
- **background:** The wallpaper. JamCoder brings six of its own: dark sandpaper with the JamCoder mark (`pressed`, `printed`, `pressed orange`, `neon`, `edge`, `wave`). `default` is `pressed` on dark themes; light themes stay plain. `pressed` and `edge` carry name and mark in a corner, behind the panels (`logo`: the corner, top right unless chosen otherwise; `logo size` in per cent of the height). `logo in front` puts the logo over everything, panels included, on any background. `own picture` takes any picture (JPEG and others need Pillow). `slideshow` shows the pictures of a folder in turn, in time with the music: a new one every few bars, fading over a number of beats (0 is a cut; fades need Pillow). Without Renardo's clock a bar counts as two seconds. A slideshow costs far less than a video: only the fade itself mixes pictures. `camera / video` puts the camera or a video behind the panels. `none` shows only the background colour. `dim` darkens the wallpaper so the code stays readable.
- **camera / video:** The webcam, or a **video file** in its place. It shows in one place only: as the wallpaper (background page) or in the first `camera` area of the layout. A video plays at its own pace, without sound, in a loop or once (then its last picture stays). For both: turn (some cameras are mounted on their side), mirror, fill the place (`cover`) or show it whole (`contain`), zoom into the middle, tint in shades of one colour, dim. Fewer pictures per second spare the computer. The camera is only on while the projection shows it. It needs OpenCV, which the install script adds; on macOS the system asks once for permission to use the camera. Decoding a video costs more than the camera: every frame of a video must be decoded at its full size, a Full HD video at 30 frames a second takes about half of one processor core for that alone. So JamCoder makes a light copy with ffmpeg in the background, at the size the video is shown in and at the pictures per second set here, and plays that once it is ready (in a 640×360 panel at 15 pictures a second: about a tenth of the cost). The copies are kept in `~/.cache/jamcoder/video`. Without ffmpeg the original plays.
- **text:** Font, size and colours (`syntax` as in the editor, `mono` one colour, `cycle` round the colour wheel), the notes that light up, the cursor (its line, a caret and what is selected, as in the editor; on by default), the clock.

Changes apply at once. At the bottom, on every page: the window's opacity (needs a compositor), and **saved looks**, which keep the whole look under a name (`save…`); picking a name loads it again, `delete` forgets it.

## 10. Files, scenes and versions

- **Files:** `Ctrl+N`, `Ctrl+O`, `Ctrl+S` and `Ctrl+Shift+S` (save as) as usual. File > Open recent lists the last ten files. JamCoder also saves automatically in the background. Quitting asks first while players are running, unless Run > Keep engine running on quit is on. After a crash, File > Restore autosave brings the text back.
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

- **general:** the theme, where the console and the OSC stream are, what goes *in a window* (the views, the pad controller, the keyboard, other controllers; else they are docked, and `dock=` in code wins), and which edges hide their panels (they come up when the pointer rests at the edge; at the right, the editor's scrollbar does not count, so you can scroll without them).
- **colours:** the tracks' colours, a colour a line (`green = ["d*", "drums"]`); a line that is no such rule is named below the field. The palette is shown underneath.
- **editor:** when completion opens, *typing* (brackets in pairs, the line at the line length), *left of the code* (line numbers, the coloured line beside each block), what commenting out does, and the text every new file starts with.
- **player view:** the order of the controls (synth below and effects above, or mixed as in the code, row by row or column by column), whether parameters the code does not name get controls behind, which parameters never get one, and where new parameters go in the line.
- **engine:** where Renardo is (shown when it is not found), whether it boots SuperCollider, sc3-plugins, the *startup code*, and whether Renardo keeps running when JamCoder quits. The startup code runs once Renardo is ready, each time JamCoder starts it: lines every set needs, such as your controller's `mc = Controller("MiniLab")` or `Clock.bpm = 120`, can live there instead of in each file. It does not run again when JamCoder connects to a Renardo that kept running; an error in it shows in the log with its line. Under *advanced* are its start arguments. What is marked `*` applies when Renardo starts again; once you change one, **restart now** saves and starts it again (the music stops).
- **samples & recording:** more sample folders (add, remove), the JamCoder pack that `bounce()` fills, and where and how recordings are saved.
- **devices:** every MIDI input with what it is: *not used*, *keyboard*, *device* (a device file) or *controller* (a device with a profile); a *device* has ticks for its modes *mixer*, *instrument*, *fixed* and *launcher* (see *Devices*). Without *mixer* a pad controller's faders are free for MIDI learn (see *One device mixes, another plays the effects*). JamCoder starts a device itself once it is plugged in, without a line in your set. Next to an input not used yet it says what it looks like; a click there takes it. *look again* finds a device plugged in later.
- **session:** your name, the port and the token for playing together.

![Settings, devices: the APC mini launches, the nanoKONTROL2 mixes and plays, the Keystation plays](images/settings_devices.png)

Console, OSC stream and auto-hide change at once, *cancel* (or `Esc`) puts them back. Everything else applies when you save; the theme then builds the window again. The menus View › Arrange and Run › Keep engine running on quit change the same settings.

Themes of your own are JSON files in the folder `themes` of the configuration folder. On Linux that is `~/.config/jamcoder/themes`.

## 13. When something does not work

| What you see | What helps |
| --- | --- |
| The status line says "offline · no sound" | Renardo was not found, or JamCoder runs with `--offline`. See "If JamCoder does not find Renardo" in section 1. |
| No sound, but no error | Is SuperCollider running? The console (`F4`) shows Renardo's messages. |
| Notes that hang | `Ctrl+Shift+.` (panic). |
| A synth is silent, in patterns too | Renardo loses synths while starting, and a few of its synth files are broken. JamCoder checks for them after the start and loads them again (mending the broken ones where it can); what is still missing is named in the log, often for want of the sc3-plugins (section 1). |
| "agent code changed: Run > Restart engine" | JamCoder was updated (or its files changed) while Renardo kept running: Renardo still runs the old part of JamCoder that lives inside it. Run > Restart engine starts Renardo again with the new one. |
| No *midi* in the status line, a device does nothing | No MIDI device is connected. Check that the device is set on the settings' page *devices* (and is plugged in; *look again* finds it). The views on screen work all the same. |
| Pictures or blur are missing in the projection | The library Pillow is missing: run the install script again. |
| A dialog does not fit on the screen | It is never taller than the main window and scrolls (mouse wheel, PgUp, PgDn). |

Renardo's full output is in `~/.cache/jamcoder/renardo.log`.

### Linux: crackles and latency

Patterns are planned a quarter of a second ahead and do not suffer from a busy computer; crackles and the lag of a MIDI keyboard depend on the audio buffer. PipeWire calls its size the *quantum*: 1024 samples at 48 kHz (21 ms) is safe for code, 256 (5 ms) suits playing a keyboard, 128 (2.7 ms) needs a fast computer.

- **Look:** `pw-top` while Renardo runs. In the line *SuperCollider*, `QUANT` is the quantum and `ERR` counts dropouts; if it climbs, the quantum is too small.
- **Try:** `pw-metadata -n settings 0 clock.force-quantum 256` (until you log out; `… 0` gives the choice back).
- **Keep:** SuperCollider asks as a JACK program. A file `~/.config/pipewire/jack.conf.d/latency.conf` with `jack.properties = { node.latency = 256/48000 }`, then Run › Restart engine. On Ubuntu Studio set it in *Ubuntu Studio Audio Configuration*, whose file wins.
- **Realtime rights:** `ulimit -r` should print a number such as 95, not 0. Debian and Ubuntu: `/etc/security/limits.d/audio.conf` with `@audio - rtprio 95` and `@audio - memlock unlimited`, then `sudo usermod -aG audio $USER` and log in again; Arch: the package `realtime-privileges`.
- **Kernel:** no realtime kernel needed; `preempt=full threadirqs` on the kernel command line switches Ubuntu's kernel to low latency (Ubuntu Studio sets it in `/etc/default/grub.d/ubuntustudio.cfg`, active after `sudo update-grub` and a restart; check with `cat /proc/cmdline`).
- **Power:** on mains, `powerprofilesctl set performance`; no Bluetooth headphones for playing (100–200 ms).

`jckey.stats()` shows JamCoder's own part, from the key to SuperCollider: usually under 10 ms. The handbook explains all of this step by step (Appendix F).

## 14. Keys at a glance

| Area | Key | What it does |
| --- | --- | --- |
| Playing | `Ctrl+Enter` | run the block |
| | `Alt+Enter` | run the line |
| | `Ctrl+Alt+Enter` | run the block at the next bar |
| | `Ctrl+Shift+Enter` | run all of the tab |
| | `Ctrl+↓` / `Ctrl+↑` | next / previous block |
| | `Alt+1` … `Alt+0` | run the block marked `# [1]` … `# [10]` |
| | `Ctrl+.` | stop everything |
| | `Ctrl+Shift+.` | panic |
| | `Ctrl+Shift+R` twice | restart the engine (Renardo and SuperCollider; the music stops) |
| Players | `F10` / `Shift+F10` | stop, start / at the bar |
| | `Ctrl+M` / `Ctrl+Shift+M` | mute / solo |
| | `Ctrl+/` | comment lines out and in |
| Writing | `Ctrl+Space` | completion |
| | `Ctrl+K` | snippets |
| | `F1` / `Alt+I` | help for a word / inspect a pattern |
| | `Ctrl+D` | duplicate the block |
| | `Ctrl+F` / `Ctrl+H` / `Ctrl+G` | find / replace / next |
| | `Alt+G` / `Ctrl+Shift+O` | go to a line / to a player |
| | `Ctrl+Shift+G` | find previous |
| | `Ctrl+I` / `Ctrl+Shift+I` | indent / unindent |
| | `Ctrl+Shift+↑` / `Ctrl+Shift+↓` | move lines up / down |
| | `Ctrl+Shift+K` / `Ctrl+Shift+D` | delete lines / duplicate lines |
| | `Ctrl+Backspace` / `Ctrl+Delete` | delete a word back / forward |
| | `Ctrl+Z` / `Ctrl+Shift+Z` (or `Ctrl+Y`) | undo / redo |
| | `Ctrl+X` / `Ctrl+C` / `Ctrl+V` / `Ctrl+A` | cut / copy / paste / select all |
| | `Ctrl+B` / `F3` / `Shift+F3` | set a bookmark / next / previous bookmark |
| Numbers | `Alt+↑` / `Alt+↓` | number up, down |
| | `Alt+Shift+↑` / `Alt+Shift+↓` | the same in finer steps |
| | `Ctrl+E` | slider |
| | `Ctrl+L` | MIDI learn |
| View | `F2` | browser |
| | `F4` / `Shift+F4` | console / OSC stream |
| | `F5` / `Shift+F5` | projection / its fullscreen |
| | `F6` / `F7` / `Shift+F7` / `F8` | mixer / player view / fixed controls / launcher (again: away); `Shift+F6` the next |
| | `Ctrl++` / `Ctrl+-` / `Ctrl+0` | larger / smaller / reset font |
| | `F9` | keyboard (docked: show / hide) |
| | `Shift+F8` | sample editor for the `loop(…)` line at the cursor (elsewhere: a file) |
| | `F11` | the window over the whole screen |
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
| | `Shift+F11` | looper; while it is open: record, throw away (waiting), stop (recording) |
| | `Ctrl+W` | close the tab |
| | `Ctrl+,` | settings |
| | `Ctrl+Q` | quit |

## Licence

© 2026 Sebastian Stetter. This text and its pictures are licensed under [Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)](https://creativecommons.org/licenses/by-sa/4.0/) ([licence text](LICENSE-CC-BY-SA-4.0.txt)). The code examples are also released under [CC0](https://creativecommons.org/publicdomain/zero/1.0/): use them without any conditions.
