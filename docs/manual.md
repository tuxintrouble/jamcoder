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

**One command** installs JamCoder with everything around it: [uv](https://docs.astral.sh/uv/) (it brings its own Python), Renardo 0.9.13, JamCoder itself, SuperCollider where it can, then it checks the rest (Renardo's SuperCollider classes, the samples, MIDI, sc3-plugins) and adds JamCoder to your start menu.

Windows, in PowerShell:

```powershell
$u = "https://raw.githubusercontent.com/tuxintrouble/jamcoder/main/packaging"
powershell -ExecutionPolicy ByPass -c "irm $u/get-jamcoder.ps1 | iex"
```

macOS and Linux, in a terminal:

```bash
u=https://raw.githubusercontent.com/tuxintrouble/jamcoder/main/packaging
curl -LsSf $u/get-jamcoder.sh | sh
```

Nothing needs administrator rights, except SuperCollider: on Windows `winget` asks once; on Linux the script asks whether to install it with `sudo` (`apt install supercollider sc3-plugins-server`, Arch: `pacman -S supercollider sc3-plugins`; on other systems use your package manager first). With PipeWire it also asks for `pipewire-jack`, through which SuperCollider plays. On macOS SuperCollider comes with [Homebrew](https://brew.sh/) if you have it. What is there already stays: a Renardo or SuperCollider you installed before, Renardo's classes, the samples.

**Update and removal.** Run the same command again to update JamCoder; Renardo and SuperCollider stay as they are. `jamcoder --uninstall` takes out the start menu entry and JamCoder, and asks before it removes a Renardo the script installed. `jamcoder --uninstall --all` also offers, one by one and with their size, JamCoder's settings, Renardo's settings with its samples, Renardo's SuperCollider classes and the sc3-plugins JamCoder unpacked. Your sets and the JamCoder sample pack in your music folder always stay, and so does SuperCollider (`winget uninstall SuperCollider.SuperCollider`, `brew uninstall --cask supercollider`). You can read the scripts first: [get-jamcoder.ps1](../packaging/get-jamcoder.ps1), [get-jamcoder.sh](../packaging/get-jamcoder.sh).

*Help › JamCoder manual* opens this manual. Later, Help › Check setup (or `jamcoder --setup` in a terminal) shows the same list and puts right what is missing.

JamCoder starts SuperCollider itself and then Renardo; which `sclang` is in the settings, page *Engine*, the audio device on the page *Audio* (section 12).

**From PyPI.** JamCoder is a Python package too: `uv tool install jamcoder` or `pipx install jamcoder` (with extras: `"jamcoder[collab,images,camera,banners]"` for sessions, pictures, the camera in the projection and more banner fonts). Renardo and SuperCollider you install yourself then; `jamcoder --setup` checks the rest and `jamcoder --install-starter` adds the start menu entry. The one-command install takes JamCoder from PyPI as well.

**Or step by step.** JamCoder makes no sound by itself: it needs Renardo and SuperCollider. [renardo.org](https://renardo.org/) explains their installation step by step for every system. With Renardo you also have the Python that JamCoder needs (3.11 or newer, with tkinter).

**SuperCollider's extra UGens (sc3-plugins).** Some of Renardo's synths, such as `radio`, use UGens from the sc3-plugins. Without them those synths stay silent; the log names them after the start ("still missing: …"). The server part must be installed, not only the classes: on Debian and Ubuntu the package `sc3-plugins-server`, on other systems the sc3-plugins release for your SuperCollider version. Then quit JamCoder with Run > Keep engine running on quit switched off, so that Renardo ends too, and start it again: the server loads plugins only when it starts.

**Then JamCoder.** Download the zip file `jamcoder-<version>.zip` from [github.com/tuxintrouble/jamcoder](https://github.com/tuxintrouble/jamcoder/releases) (Releases), unpack it where the folder can stay, and start the install script in it:

| System | Start |
| --- | --- |
| Windows | double-click `install.bat` |
| macOS | double-click `install.command` |
| Linux | `./install.sh` |

The script creates a private Python environment inside the folder, downloads what JamCoder needs (this takes an internet connection once), says what is still missing, and adds JamCoder to the start menu. After that, start JamCoder from the start menu or, on Linux, with `jamcoder` in a terminal.

**If JamCoder does not find Renardo.** JamCoder looks for the program `renardo` on the PATH and in the folders where pipx, pip and uv usually put it. If it is somewhere else, or was installed only after the terminal was opened, enter its full path in the settings (`Ctrl+,`, page *Engine*, field *Renardo*) and choose Run > Restart engine. To find it, type `where renardo` (Windows) or `which renardo` (macOS, Linux) in a new terminal. If that finds nothing on Windows, `dir /s /b %USERPROFILE%\renardo.exe` searches all your folders (it takes a while). Usual places:

| System, installed with | Renardo is in |
| --- | --- |
| Windows, pipx | `C:\Users\<you>\.local\bin\renardo.exe` |
| Windows, pip | `C:\Users\<you>\AppData\Local\Programs\Python\Python313\Scripts\renardo.exe` |
| Windows, pip --user | `C:\Users\<you>\AppData\Roaming\Python\Python313\Scripts\renardo.exe` |
| Windows, Python install manager (`py install`) | `C:\Users\<you>\AppData\Local\Python\pythoncore-3.15-64\Scripts\renardo.exe` |
| macOS, Linux | `~/.local/bin/renardo` |

Enter the program itself, not its folder. A `python.exe` works too: JamCoder then starts it with `-m renardo`.

On Windows, pipx adds its folder to the PATH only for windows opened after `pipx ensurepath`; logging out and in again helps too.

To update, unpack the new version over the folder and run the script again. `python3 scripts/install.py --remove` takes the start menu entry out again; `--check` only looks and changes nothing; `--no-starter` installs without a start menu entry.

| Command | What it does |
| --- | --- |
| `jamcoder` | starts JamCoder and Renardo |
| `jamcoder my_set.py` | opens a file right away |
| `jamcoder --offline` | without Renardo and without sound, for trying things out and writing |
| `jamcoder --setup` | checks SuperCollider, Renardo, its classes, the samples, MIDI and sc3-plugins and puts right what it can (`--check`: only looks) |
| `jamcoder --install-starter` | adds JamCoder to the start menu (`--remove-starter` takes it out) |
| `jamcoder --audio-devices` | lists the audio devices SuperCollider sees |
| `jamcoder --uninstall` | takes out the start menu entry and JamCoder (`--all`: also settings, samples, classes; each asked) |
| `jamcoder --theme light --projection` | picks a theme and opens the projection window |

**Linux: crackles and latency.** If the sound crackles, or a MIDI keyboard answers late, see "Linux: crackles and latency" in section 13.

On start JamCoder looks for a Renardo still running from the last session and connects to it again. If there is none, it starts Renardo itself. The state is at the bottom right of the status line.

For the newest fixes and features before they are released: `git clone https://github.com/tuxintrouble/jamcoder.git`, then `python3 scripts/install.py` in that folder (Windows: `py scripts\install.py`). `git pull` updates it; restart JamCoder, and Renardo too (Run › Restart engine). If an update needs a new library, run the script again.

## 2. The window

![The main window](images/window.png)

- **At the top** are the menus, then the toolbar: at the left `☰ tabs`, a list of every open document (`Ctrl+Shift+A`; it reaches the tabs the tab bar has no room for), at the right the load of CPU, RAM and SuperCollider as thin bars (a narrow window leaves out the ones it has no room for; CPU and RAM are the whole computer's, and the tooltip of CPU says how much of it JamCoder, Renardo, SuperCollider and all other programs take) and the `panic` switch. Between them stand buttons in groups, a thin line before each: at first, from finding a sound to stopping it: *find* (browser, try synths, inspect pattern, visuals on / off), *edit* (piano roll, beat editor, sample editor, circle of fifths), *play* (keyboard, looper, recording, metronome) and *views* (mixer, player, controls, launcher, sequence) at the left, *run* (run block, at the next bar, into cue to pre-listen), *player* (mute and solo the player at the cursor) and *stop* (stop all, start again what played) at the right; a narrow window first leaves out the load bars, and cuts the buttons at the left before the ones at the right. A button's tooltip says where it is in the menus, with its keys. **Arrange them yourself:** drag a button onto another to put it there (also into another group), drag a group by its line before another group or to the other side. A right click on a button or a group offers the same (move left or right, *to group*, *move group left / right*, which takes a group from one side to the other at the ends), *add* (every tool and action there is: also console, projection, commands, settings, stop cued players, stop / start the player at the cursor), *rename group…*, *remove group*, *new group* and *reset toolbar*. The menu closes when the pointer leaves it. View › *Toolbar* (or *hide toolbar* in that menu) takes the buttons away; the tab list, the load and `panic` stay. The projection's button, as `F5`, closes a running projection only when pressed twice. Below the row are the tabs with the open files. Two arrows in the middle of the sides fold away, as the view's arrow folds the views down: between the players' buttons and the line numbers those buttons (`◂`), beside the handle of the right side its panels (`▸`); `F4` brings the console back.
- **Left of the text** is the player strip: channel number, state and the switches `S`, `B`, `M` for each player (in the order of the mixer) (section 4). It takes room only when the text has players.
- **In the middle** is the editor. What is sounding is highlighted in the text.
- **At the right** (or at the bottom, View > Arrange) is the console with Renardo's messages (`F4` shows and hides it; in the picture it is hidden; while empty it says what it is for), with a `clear` button (or View > Clear console), and, if you want it, the OSC stream (`Shift+F4`, off at first), also at the right: one line per message Renardo sends to SuperCollider, with its time, how far ahead of the sound it goes, and the message itself; a filter keeps the lines with a word.
- **Below**, when it is shown, is one of five views in one place: the mixer (`F6`), a strip per launcher column; Player (`F7`), the mixer strip and the parameters your code gives the player at the cursor; the controls (`Shift+F7`), pages of parameters you chose from any player; the launcher (`F8`), the grid of clips; the sequence (`Ctrl+F8`), the plan of the `after`s. The same key again folds it to its head, `Shift+F6` goes on to the next view.
- **At the very bottom** is the status line. At the left MIDI and the keyboard: a click on *midi* opens the settings, a click on *keys* opens the keyboard. At the right the last message, tempo and bar, how long the piece goes on, and the state of the connection. `32 bars  1:04  Δ 8` says: 32 bars and 1:04 minutes since the first player started, 8 bars since you last changed something (ran a block, started, stopped, muted or soloed a player; faders and effects do not count). All three are 0 while nothing plays. A guest in a session sees the host's. In a narrow window MIDI and keyboard give way first.

View > Arrange sets where the console sits (at the right or at the bottom) and the OSC stream (also in a window of its own), and switches auto-hide for each edge. *Keyboard in a window* there takes the keyboard out of the dock or puts it back.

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
| `Ctrl+Shift+F10` | start again what played before the last stop or panic |
| `F12` | metronome on / off |

`Ctrl+Shift+F10` (Run > *Restart last players*) brings back after `Ctrl+.` or panic the players that played, each with its last `>>` line, together at the next bar. A value set on its own afterwards (`p1.lpf = 500`, a knob) does not come back.

**Right click** in the editor gives the commands for that place, each with its key: run the block or the line, for a player's line stop / start, mute, solo and cue, help (`F1`), inspect, slider and MIDI learn, the sample editor on a `loop(…)` line, cut, copy, paste, comment, bookmark, and *New snippet…* from the selection. A click outside the selection moves the cursor there first.

The block flashes when it runs. On an error its line is marked, and the message appears in the status line and in the console.

**Slots.** A comment `# [1]` anywhere in a block puts the block on slot 1; `# [3 chorus]` gives it a name too. `Alt+1` … `Alt+9` and `Alt+0` (slot 10) run that block from wherever the cursor is. A block with players runs at the next bar, so blocks pressed one after the other start and change together; a block without players (`Clock.bpm = 140`) runs at once. The editor goes to the block and it flashes, as if you had pressed `Ctrl+Enter` there.

```python
# [1 drums]
d1 >> play("x-o-")
d2 >> play("--[--]-", amp=0.6)

b1 >> bass([0, 0, 3, 4], dur=1/2, amp=0.2)  # [2]
```

**Setup.** A block with the line `# [setup]` runs by itself, once, when its file opens: tempo, scale and root without pressing a key. At a start with the last tabs reopened it runs as soon as Renardo is there. It gets no pad in the launcher. The snippet `setup` writes one:

```python
# [setup]
Clock.bpm = 124
Scale.default = Scale.minor
Root.default = 0
```

While a player runs, the step that is sounding lights up in the text. That shows where the music is, even in long patterns.

### Visuals: see what a player plays

A comment in the code places a small picture of a player there:

![Visuals, each at its player: the punchcard of the drums, the wave of the bass, punchcard with note names and spectrum of the melody, keyboard and level of the chords](images/visuals.png)

```python
# [punchcard p1]                  the notes of p1
# [spectrum p1 16]                how it sounds, 16 beats long
# [punchcard spectrum d1 b1]      both, for two players
# [level d1]                      how loud it is
# [scope b1]                      its wave
# [keyboard p1]                   its notes on a small keyboard
# [punchcard names p1]            the notes of p1 with their names
d1 >> play("x-o-")  # [punchcard]
```

- **punchcard** shows the notes as they were sent to SuperCollider, so random notes, `.every(…)` and effects on the pitch are what you hear: high notes at the top, for `play` a row per character, for `loop` the wave of the file. With the word `names` the strip is higher and the name of each note (C, C#, D …) stands above its bar, for `play` the character; where notes are too close together, some names are left out.
- **keyboard** shows the notes on a small, faint keyboard: the keys that sound have the player's colour. A note struck again lifts its key for a moment, so every stroke shows. It has the octaves the player uses, two at least. Good for seeing a chord and its inversion; drums and loops have no keys.
- **spectrum** shows how loud the player is from the lowest frequencies (40 Hz, at the bottom) to the highest (16 kHz). Two players bright at the same height are in each other's way there.
- **level** shows how loud the player is over the beats, on the scale of the mixer's meters: full up to the average, pale up to the peak, red where it clips. It shows what a fade, `amplify` or a short `sus` really does.
- **scope** shows the wave itself, two periods of the sound now: round for a sine, jagged for a saw, flat at the top once `drive` or `shape` cuts it off. It is always drawn as high as it goes; how loud it is, the level shows. A chord or a drum has no single period, so its wave jumps. The length in beats only makes it wider.
- **Which player:** one name or several. Each gets one strip per picture below the comment, however many lines of code it has; the strip shows whichever of them plays. Without a name it is the player of the comment's line.
- **A group** works as a player does: with `drums = Group(d1, d2)` in the text, `# [level drums]`, `# [spectrum drums]` and `# [scope drums]` show the sound of its players added up, as you hear it. `punchcard` and `keyboard` give each of its players a strip. Behind the line of the group the name can be left out.
- **How long:** a number of beats, 1 to 64; 8 if none is given. `keyboard` needs none: it shows what sounds now.

The completion writes them: type `# [`, then a player or a length. `Ctrl+K` has them as snippets, and the lesson "Visuals" under Help > Tutorials plays them through.

To Renardo these are plain comments, and to the launcher they are no clips. Before a loop has played, its wave stands there pale.

`Ctrl+Alt+U` (View > *Visuals on / off*, or the button in the toolbar) switches all of them off and on; the button is lit while they are on. View > *Visuals show* sets the rest:

- *Only where a comment asks*, or a picture *below* or *behind every player* that no comment names, and what that shows.
- *Moving line*: the line runs over the picture and starts again at the left. *Fixed line*: the line stands still at the right and the music runs through it from right to left; the next notes are seen shortly before they sound.

**The sound comes first.** When SuperCollider gets near its limit (70 % on average or 80 % at its peaks), spectrum, level and scope stand still and it measures nothing for them; when the whole computer is at its limit, the punchcards and keyboards stand still too. The pictures turn pale and keep their place, the button in the toolbar turns amber, and its tooltip says why. They come back by themselves once the load has been low for ten seconds, later if that was too early the last time.

SuperCollider measures only the players that show such a picture, and only in the tab you see. The projection shows the pictures at the lines it shows, in the size of its letters.

New to Renardo? The [tutorial](tutorial.md) explains the ideas, from players and patterns to a jam with others. Help > Tutorials leads in eighteen short lessons from the basics (first sound, patterns, sound, visuals) through samples and writing fast to playing (mixer, groups, launcher, arranging with `after`, the stage, jamming together), and then to keyboard, controllers, MIDI instruments and synths of your own. Help > Examples has finished pieces, among them seven styles as launcher sets, Help > Cheat sheet an overview. Help > JamCoder on GitHub opens the project's page in your browser: new versions, the source and a place for questions.

## 4. Controlling players

Every line that starts a player gets three switches at the left:

| Switch | Key | What it does |
| --- | --- | --- |
| `S` | `F10` | stop or start the player |
| `B` | `Shift+F10` | stop or start at the next bar |
| `M` | `Ctrl+M` | mute and unmute |
| – | `Ctrl+Shift+M` | solo |

They light as in the mixer: `S` green while the player plays, `B` yellow while a stop at the bar waits, `M` red while it is muted.

The dot in front shows whether the player runs. The number is its channel on the controller. When a player appears in several blocks, only the lines of the block it plays from are lit; on its other lines the dot shows dimmed (the switches work the same everywhere). View > *Player switches in the margin* hides them (the keys still work); the line numbers go in the settings (page *Editor*, *left of the code*).

### Cueing: hear it in the headphones first

Like the PFL button of a DJ mixer: a cued player plays to a second output (your headphones), not to the hall, on the same clock.

| Key | What it does |
| --- | --- |
| `Alt+Shift+Enter` | run the block into the cue: its players are heard in the headphones only |
| `Ctrl+Shift+H` | the player at the cursor: cue ↔ main |
| `Ctrl+Alt+.` | stop every cued player |

A player that already plays changes at the next bar. It is the same player and does not start again, so it keeps its place in the bar. When it sounds right, `Ctrl+Shift+H` puts it into the hall; the code stays `d1 >> …`. A cued player that stops is no longer cued. In the margin a cued player's dot is a blue ◉; the mixer has a **cue** button on each channel; the projection shows cued lines dimmed. The live keyboard and the looper's input monitor go to the headphones as well: with the switch in their windows (speaker: hall, headphones: cue) or Run > *Cue keyboard* and *Cue input*.

The cue output is channels 3/4 of the audio device by default, with a volume and a limiter of its own (settings, *Audio*: *cue output*, *cue volume*). One SuperCollider plays to one device: a card with four outputs (such as a Scarlett 2i4) is the simple way. On Linux another card works too: *cue device* lists every pair of playback ports PipeWire has, under the names your desktop gives the devices (*Scarlett 2i4 Pro AUX2/AUX3*), and JamCoder connects SuperCollider's cue pair there (`pw-link`). On macOS two cards need an aggregate device (Audio MIDI Setup); on Windows they do not work together.

`once(p1)` below a player line plays the player's next event one time, then stops it; the sound rings out. For a sample or loop that should not repeat, also as a launcher pad (snippet `once`). `once(p1, now=True)` does not wait for the bar (a pad with it fires at once) and ends what `p1` still sounds from its last `once`, as a sampler's pad retriggers; `cut=False` lets the sounds overlap.

`after(bars=8, scene="drop")` in a block hands over by itself, while the arrangement plays (`▶ play` in the sequence view, `Ctrl+Shift+F8`; by hand, the default, `Ctrl+Enter` and the launcher start blocks without their `after`): eight bars after the block started, the scene `# [scene drop]` starts on the bar, as its scene button would. `times=4` instead of `bars` counts runs: when the block's longest player has played its pattern four times (for a riff that should come exactly four times; a pattern that never repeats the same way, `PRand` or a `var`, has no run, so count it in bars). **A scene's own `after`:** in a block of its own under a scene heading (an empty line before it, no player in it) it belongs to the whole scene: it runs whenever the scene starts, gets no pad, `times` counts the scene's longest player and no target stops all the scene's players. So every player can keep its own pad and the scene still hands over as one. A scene of nothing but such a block is a pause: it stops the other players and after its `bars` goes on to its target. Elsewhere an `after` in a block without players counts nothing, and the linter says so. `player=d1` starts `d1`'s block instead of a scene (the one in that scene if both are given, else its first in the text); neither stops the block's players. One target, never a list: an arrangement plays the same each time. While it counts, the block's pads in the launcher say so (`2/8 → drop`), and the status line beside the clock too (`d1 2/8 → drop`); in the last bar (or run) the pads that come next blink. Running the block again counts anew; another block for one of its players, or *stop all*, ends the count. Completion knows the keywords, and after `scene="` the scenes of the file (snippet `after`; Help > Tutorials, *Arranging with after*, is a whole set that plays by itself).

`Ctrl+/` comments the lines out or back in. Players of these lines stop when you do. To work on the text only, turn that off in the settings (editor page, "comment out").

## 5. Help while writing

![Completion](images/completion.png)

- **Completion:** The list opens by itself at the first letter you type (Settings: after 1–3 letters, or off). `Ctrl+Space` opens it any time, a blank closes it. It knows synths, parameters, effects, scales and free player names. `Tab` or `Enter` takes the highlighted entry (`Enter` on a word that is already complete starts a new line), `Esc` closes the list.
- **Presets:** Inside a player's brackets the list shows the synth's presets first (`♪ soft`). See *Presets: sounds by name* below.
- **Note heights:** While you type the notes of a player, `p1 >> pluck([0, 4, `, a small stroke stands at each number, as high as the note sounds, as on a piano roll. The notes of a chord stand in a stack over the middle of its brackets: they sound together. Every stroke is one character wide, whatever the number looks like, so none reads as a long note. The note at the cursor is white. The strokes stand over the line or under it, where less code is in the way, follow the line's `scale=`, and go as soon as the list is done (after `]`, at `dur=`, in `var(`); `Esc` takes them away earlier. With the cursor in a finished list they come back. In a pattern with an operation, `P[0, 2, 4] + [0, 1]`, the notes typed are pale and what it plays stands beside them: one round (`0 3 4 1 2 5`, at most 16 notes) as a layer over the notes typed, spread across the list, or behind the line (settings, editor, *pattern result*); when it is as long as the list, each result stands over its own element. A note that plays as it was typed covers its pale stroke. JamCoder works out arithmetic, chords, alternating lists, `|`, `&`, `reverse`, `mirror`, `rotate`, `stutter` and `palindrome` itself; the rest (`PRand`, `PWalk` …) Renardo works out, and a `~` says it plays differently each round. Settings > editor > *note heights* turns them off.

  ![Note heights in a pattern: the notes typed 0 2 4 pale, what plays, 0 3 4 1 2 5, as a layer over them](images/note_heights.png)

- **Help for a word:** `F1` explains the word under the cursor. Resting the mouse on it does the same.
- **Inspect a pattern:** `Alt+I` shows the first values of a pattern without playing anything.
- **Snippets:** `Ctrl+K` inserts building blocks; below the list you see the code of the one chosen. `Tab` jumps through their gaps. Code > Snippets > New snippet (`Ctrl+Alt+N`) makes your own from the selected code, *Edit snippet…* changes one.
- **Banner:** Code > Insert banner puts a large heading into a comment, to structure long sets.
- **Find and replace:** `Ctrl+F` and `Ctrl+R`, on with `Ctrl+G`; *word* finds `d1` but not `d12`. `Alt+G` goes to a line, `Ctrl+Shift+O` to a player from a list of all of them.
- **Bookmarks:** `Ctrl+B` sets or removes one, `F3` jumps to the next; Edit > Bookmarks > *Bookmarks…* lists them, *Clear bookmarks* removes all.
- **Duplicate a block:** `Ctrl+D`. Indent selected lines with `Tab` or `Ctrl+I`, back with `Shift+Tab` or `Ctrl+Shift+I`.
- **Lines:** `Ctrl+Shift+↑` / `Ctrl+Shift+↓` move the selected lines (or the cursor's), `Ctrl+Shift+D` doubles them, `Ctrl+Shift+K` deletes them. `Ctrl+J` puts the arguments of the player at the cursor one on a line (`p1 >> pluck(` … `)`, each argument indented, with a comma), again on one line. Pasted lines take the indentation of the cursor's line. `Ctrl+Z` takes back a word at a time. `Ctrl+Backspace` and `Ctrl+Delete` delete a word. `Home` goes to the start of the code, a second time to the start of the line.
- **Brackets:** `(`, `[`, `{` and quotes come with their partner; typing the closing one steps over it, `Backspace` in an empty pair deletes both, and a selection goes inside. Turn it off in the settings (editor page, "typing"). The bracket at the cursor and its partner are marked, and so are the other places of the name the cursor is in, for example every `d1`. A thin line after 80 characters marks how long a line should get (settings, Editor page, "typing": another width or off). Lines do not wrap: while one goes past the edge, a scroll bar appears at the editor's foot. **Autofold** (settings, Editor page, "typing": *fold longer lines*) puts the arguments of a line past that thin line one on a line, as `Ctrl+J` does, when you leave the line or run it; while you type in it, it stays as it is. Only a line you changed folds, `Ctrl+Z` takes it back, and a line joined with `Ctrl+J` stays joined. A line `# [autofold]` or `# [autofold off]` decides from there down to the next such line, whatever the settings say; above the first one the settings decide. So one `# [autofold]` at the top is for the whole file, and `# [autofold off]` before a long drum pattern and `# [autofold]` after it leave just that one long.
- **Signature:** right inside a synth's brackets, `pluck(`, the status line names what it takes.

The status line warns when something is wrong, for example an unknown synth, or a parameter that neither the line's synth nor an effect knows (`fcut: not in jc_fmsyn`, after the synth was changed): it does nothing. *Remove unused parameters* (`Ctrl+Shift+U`, menu *Code*, or a right click on the line) takes all of these out of the line. It also warns when a line gives one of Renardo's own names a new value (`rest = 2`, `pads = …`): the old meaning is gone until Renardo starts again. Give your own names a prefix such as `_` or `my_`. Names of two characters are players and stay free for your own things (`nk = …`).

## 6. Changing numbers live

![A slider at a number](images/slider.png)

- **In steps:** Put the cursor on a number and press `Alt+↑` or `Alt+↓`. If the player runs, you hear the change at once. On the synth's name the same keys try other synths (see *Trying synths on a line*).
- **Slider:** `Ctrl+E` or `Ctrl`+click opens a slider at a parameter such as `lpf=800`, also on a number in its list or pattern: `lpf=[400, 1200]`, `amp=var([0.5, 1], 4)`, `pan=P[-1, 1]`. Drag it with the mouse or use the arrow keys.
- **MIDI learn:** Press `Ctrl+L`, then move a knob or fader on any device you use (settings, page *Devices*). That control replaces the number in the code: `jcmidi.cc(16)` for a controller (`jcmidi.cc(16, "nanoKONTROL2")` when another device runs too, `ch=2` when the control sends on another MIDI channel than 1), `jckey.cc(7)` for a knob of the keyboard (here its volume), `apf[1]` … `apf[9]` for the free faders of a grid controller without the mode *mixer*.

## 7. Browser for samples, synths, effects, scales

![The sample browser](images/browser.png)

`F2` opens the browser at the tab it showed last: samples, synths, effects or scales. Inside it, `Ctrl+Tab` and `Ctrl+Shift+Tab` (or `Ctrl+PageDown` and `Ctrl+PageUp`) step through the tabs, `Ctrl+1` to `Ctrl+4` go to one directly. Every tab has the same row at the top: a search, `favourites` (show only those), `★` (mark or unmark the one chosen), `play` (listen first; also the space bar; a new one ends the last), `stop` (ends what plays; closing the browser does too) and `insert` (at the cursor). Choosing an entry, with the mouse or the arrow keys, shows it but plays nothing; the space bar plays it, `Enter` inserts it, a double click too. The list has the keys as soon as a tab opens; from the search, `↓` or `Enter` goes into it, and in the samples tab `→` and `←` go between characters and files. Effects and scales have nothing to play. JamCoder checks every synth once, in the background at a low priority, after the engine starts: it renders three notes offline (no sound card, the music is not touched) and marks in the synths tab, in red with ⚠ and the reason in the tooltip, a synth that crashes SuperCollider, gives NaN (which silences everything), is far too loud, has a direct current or makes no sound; the keyboard says so when you pick one. A synth is checked again only when its file changes; Help › *Check synths again* checks all anew (about a minute). The synths tab shows instruments only: not the sample players (`play`, `loop`, `stretch` …, see the samples tab), `audioin`, `MidiOut` and Renardo's video senders. Synths are found by name or parameter, effects also by what they do, scales by name or semitones. A preset plays with its sound (its numbers; patterns and expressions are left out). In the synths tab **→ keys** (or `k`) makes the live keyboard play the synth chosen, a preset with its sound: the way to hear a sound that needs held notes. A synth goes in as a new player, an effect as `name=default`, a scale as `Scale.default = Scale.name`. The cue switch at the right of the tabs sends every preview to the headphones only (a sound card with a second output, settings page *Audio*): on stage you look for a sound without the hall hearing it.

The samples tab lists the characters of a play string first, then the folders `loop()` plays from: Renardo's loops, the sample folders set in the settings, and the JamCoder sample pack with its subfolders. Your own samples (bounced ones, those of your own folders) stand out in the accent colour and in italics, under their character too. The search finds characters, descriptions, folders and, from two letters on, file names. `insert` puts in `play("x", sample=n)` for a character and `loop("folder/name")` for a file of a folder; on an empty line a new player `l1 >> loop(…)`. A right click on a character or a file and *open folder* opens your file manager in the sample's folder, with the file selected where the system can do that.

**Sample packs.** Renardo's samples are pack 0, the JamCoder pack is pack 1; `spack` picks the pack and `sample` counts from 0 in each: `play("x", spack=1, sample=0)`, also as a pattern (`spack=[0, 1]`). A pack has a folder per character as Renardo's does (`x/lower`, `x/upper`, `_/hyphen`); a character it lacks plays from Renardo's. More packs are folders `2_name`, `3_name` … next to Renardo's `0_foxdot_default` (`~/.config/renardo/samples` on Linux), as Renardo names them; should Renardo have a pack 1, the JamCoder pack takes the next free number. Renardo knows `spack` but does not act on it; JamCoder does, so a set with `spack` runs in Renardo alone too, with Renardo's pack. The browser numbers a pack's files `1·0`, `1·1` …, and `insert` writes `spack=` with `sample=`.

![The synths tab: the load of each synth, below the presets of the one chosen](images/browser_synths.png)

**The synths tab** lists each synth with its role (bass, pad, lead …) and what kind of sound it is: how it is made (subtractive, FM, physical model …) and what it is like (`like TB-303`; a `?` where that is a guess). *load* says what it costs the processor: `●○○` light, `●●○` medium, `●●●` heavy, compared with 16 notes sounding at once (a few heavy synths with long notes can make the sound stutter). Synths of your own are measured in the background after the engine starts (not on Windows). The list below shows the presets of the synth chosen: `→` goes there, `←` back; play, insert and `→ keys` then take the preset. *group by* below the list sorts the synths under headings by role, method or model. The search finds a synth by name, role, kind, model or words such as `acid`, `303`, `bell`, `sc3-plugins`; or a preset by its name: its synth shows above, the presets that match below. Resting the pointer on a synth shows how it is built, what makes it heavy and its parameters, on a preset its whole sound.

A right click on a synth offers *guide* (for JamCoder's own, see below), *open file* and *open folder*: the SuperCollider file (`.scd`) it is built from, in a tab of JamCoder with its colours and `F1`, or its folder. Only look, do not change it there: the file belongs to Renardo's installation (to build on it, copy it into a synth of your own, see *Synths of your own*). Synths without a file (`play`, synths made in Python) have the entries greyed out. On a preset the menu offers *edit presets* (the synth's file of your own presets, as *Edit presets…*) and *open folder* (the presets folder). The effects tab has the same menu: *open file* shows the `.scd` Renardo writes for the effect at every start (so changes there do not last), *open definition* the Python file in which Renardo defines all its effects, in your system's program.

### Trying synths on a line

Put the cursor on a player line and press `Ctrl+Alt+H` (Code > *Try synths…*, also in the right-click menu). A list of synths opens, those of the line's role first (on a bass the other basses), each with its kind of sound. Moving through it with `↑` `↓` plays each one **on the player at once**, in its rhythm and with its notes, while the line's text stays as it is; the field above searches as in the browser (`acid`, `303`, `pad`). `→` opens the presets of the synth chosen, `←` closes them; a search with a preset's name finds it too. Below the list stands the line as it would be: notes, rhythm and effects stay, a preset sets the values it names, values the new synth does not hear go. Lines of samples (`play`, `loop`, `stretch`) have no other synths to try: the status line says so; their sounds are in the browser's samples tab.

![Try synths on the bass line: the synths with their kind of sound, jbass playing, the line as it would be below](images/try_synths.png)

- **Enter** (or a double click) keeps the sound: it goes into the line, one undo step, and the player plays on with it.
- **Esc**, or closing the list, brings the old sound back: the line as it was runs again, and a player that was not playing before stops.
- If the player has more lines in the file (`p1 >> …` in several scenes), **this line** or **all p1 lines** chooses where the sound goes. Lines inside a function (`def`) are left as they are.

**The quick way:** with the cursor on the synth's name (`pluck` in `p1 >> pluck(…)`), `Alt+↑` and `Alt+↓` put the next synth of the same role into the line and play it. `Enter` keeps it, `Esc` brings the old line back; going on typing or to another line keeps it too (`Ctrl+Z` takes it out). On a number `Alt+↑` `Alt+↓` change the number as always.

### Presets: sounds by name

A preset is the sound of a player line under a name: the keywords that make it, `amp=0.8, sus=2, lpf=1500, room=0.4`, effects, `sus` and `oct` among them. The notes and the rhythm (`dur`, `delay`, `scale`, `root`, `sample` …) stay the line's own, and an effect that is off (`room=0`) is not kept.

- **Type it with the synth:** `p1 >> pluck:soft` and `(` (or `Tab`) becomes the player with the preset written out: `p1 >> pluck([0, 2, 4, 7], dur=1/2, amp=0.8, sus=2, lpf=1500, room=0.4, mix=0.3)`, the notes chosen first, `Tab` goes on through the values. After `pluck:` the completion lists its presets. On a line that is there, put the cursor before the bracket and type `:`: `p1 >> pluck:soft([0, 2], dur=1/2)` takes only the preset's values in, the notes, the rhythm and the rest stay. Either way a comment over the line names the preset (`# pluck:soft`); the next preset typed so replaces it.
- **Put one in:** inside the player's brackets the completion lists the synth's presets first (`♪ soft`), or Code > Presets > *Preset for this line…* (`Ctrl+Shift+P`, also in the right-click menu), or a preset in the browser's synths tab (`Enter`, double click). The preset is written out in the line as ordinary keywords, `Tab` goes through its values. It sets only the values it names: whatever else the line has stays, an effect the preset does not use too. On a line of another synth, the browser makes a new player with the preset instead.
- **Keep one:** Code > Presets > *Save preset…* (`Ctrl+Shift+W`, or right click on the line) asks for a name and keeps the line's sound as a preset of its synth; the browser's synths tab has the same below the list (a name, then *save preset*).
- In the keyboard window the box beside *synth* puts one into the live effects (*Presets* under the keyboard).
- **Drum patterns** are the presets of `play`: `d1 >> play:house` (also `basic`, `rock`, `breaks`, `halftime`) writes the pattern; before the bracket of a `play` line it replaces the line's pattern.
- In the browser the list below the synths shows the presets of the one chosen. JamCoder brings a few for `pluck`, `bass`, `pads` and `blip`, drum patterns for `play` (`play:house`, by completion, not in the browser); your own are in the configuration folder, `presets/<synth>.json`, one of the same name wins. Saving such a file in JamCoder puts it in use at once.
- The many sounds of `jc_amsyn`, `jc_drum` and `jc_fmsyn` are presets too: see *JamCoder's synths* below.
- **Change or delete them:** Code > Presets > *Edit presets…* lists the synths with presets, the cursor line's first, and opens the file of your own for the one chosen. For a synth that has only JamCoder's, the file starts as a copy of them. Change or delete entries there and save; a name set to `null` (`"soft": null`) hides JamCoder's preset of that name.

### JamCoder's synths

JamCoder brings three synths of its own. They load at each start and play like Renardo's: same notes, same effects after them.

| Synth | For | Built as |
| --- | --- | --- |
| `jc_amsyn` | basses, leads, pads | analogue synth: two oscillators, filter, envelopes, LFO |
| `jc_drum` | kicks, snares, hi-hats, cymbals, toms | drum synth: falling sine, metal, noise, click |
| `jc_fmsyn` | electric pianos, bells, brass, basses | FM synth: six operators, the DX7's voices |

The quickest way in is a preset: `p1 >> jc_amsyn:` or `d1 >> jc_drum:` lists them, one chosen is written out as parameters to change. Then:

- **Help › JamCoder's synths…** opens a guide to each: how it is built and what its parameters do, in cards to run one by one (`Ctrl+Enter`). It is a copy, change what you like. In the browser (`F2`) it is in the synth's right-click menu, *guide*.
- **While writing**, completion, the status line and `F1` explain each parameter with its default and range.
- **The Player view** (`Ctrl+Alt+P`) puts them on knobs; resting the mouse on one says what it does.

Renardo has no note-off: a note is let go after `sus`, what follows is its release.

#### jc_amsyn: basses, leads, pads

Built as amsynth is: two oscillators, mixed, go through a filter that follows the note, then the volume, then distortion. Filter and volume have an envelope each; one LFO moves pitch, filter or volume.

```python
p1 >> jc_amsyn([0, 0, 7, 3], dur=1/4, oct=3, fcut=1, fres=0.7, fenv=8, fdec=0.2, fsus=0)
```

Its presets are amsynth's factory banks (some 2,700 sounds, GPL like amsynth: `preset_files/jc_amsyn.LICENSE.txt`): `p1 >> jc_amsyn:synth_strings_1`. Banks of your own (amsynth's own folder, `~/.amSynth.presets`) come in with Code > Presets > *Import amsynth banks*, into your `presets/jc_amsyn.json`. Portamento and amsynth's mono and legato modes are left out: in Renardo each note is a synth of its own.

<!-- params jc_amsyn -->

| Parameter | Default | Range | What it does |
| --- | --- | --- | --- |
| **Oscillators** | | | |
| `o1wave` | 2 | 0 … 4 | oscillator 1's wave: 0 sine, 1 pulse, 2 saw, 3 noise, 4 random |
| `o1pw` | 1 | 0 … 1 | its shape: pulse 0 square … 0.9 thin, saw 1 saw … 0 triangle |
| `o2wave` | 2 | 0 … 4 | oscillator 2's wave: 0 sine, 1 pulse, 2 saw, 3 noise, 4 random |
| `o2pw` | 1 | 0 … 1 | its shape, as o1pw |
| `o2oct` | 0 | -3 … 4 | oscillator 2 in octaves above the note |
| `o2semi` | 0 | -12 … 12 | … and in semitones |
| `o2det` | 0 | -100 … 100 | … and in cents: a little makes it wide |
| `osync` | 0 | 0 … 1 | 1: oscillator 2 starts again with each period of 1 (hard sync) |
| `omix` | 0 | -1 … 1 | -1 oscillator 1 alone, 0 both, 1 oscillator 2 alone |
| `oring` | 0 | 0 … 1 | ring modulation, 1 nothing else: metallic |
| **Filter** | | | |
| `fcut` | 64 | 0 … 64 | cutoff in multiples of the note: 1 the note itself, 64 open |
| `fres` | 0 | 0 … 0.97 | resonance |
| `fenv` | 0 | -16 … 16 | how far the filter envelope opens the cutoff; below 0 it closes it |
| `ftype` | 0 | 0 … 4 | 0 low pass, 1 high pass, 2 band pass, 3 notch, 4 off |
| `fslope` | 1 | 0 … 1 | 0 soft (12 dB), 1 steep (24 dB) |
| `fkey` | 1 | 0 … 1 | 1: the cutoff follows the note, 0: the same for all notes |
| **Volume envelope** | | | |
| `aatk` | 0.0005 | 0 … 2 | attack in seconds |
| `adec` | 0.0005 | 0 … 4 | decay in seconds, down to asus |
| `asus` | 1 | 0 … 1 | level while the note is held |
| `arel` | 0.0005 | 0 … 4 | release in seconds, after sus |
| **Filter envelope** | | | |
| `fatk` | 0.0005 | 0 … 2 | attack in seconds |
| `fdec` | 0.0005 | 0 … 4 | decay in seconds, down to fsus |
| `fsus` | 1 | 0 … 1 | level while the note is held |
| `frel` | 0.0005 | 0 … 4 | release in seconds, after sus |
| **LFO** | | | |
| `lfohz` | 0 | 0 … 20 | speed in Hz |
| `lfowave` | 0 | 0 … 6 | 0 sine, 1 square, 2 triangle, 3 noise, 4 random, 5 saw up, 6 saw down |
| `lfopitch` | 0 | 0 … 1 | how much it moves the pitch: 0.01 is vibrato |
| `lfoosc` | 0 | 0 … 2 | the pitch of: 0 both oscillators, 1 the first, 2 the second |
| `lfofilt` | 0 | 0 … 1 | how much it moves the cutoff |
| `lfoamp` | 0 | 0 … 1 | how much it moves the volume |
| **Output** | | | |
| `crunch` | 0 | 0 … 0.9 | distortion |
| `mvol` | 0.4489 | 0 … 1 | the preset's own volume (amp is the line's) |

<!-- end -->

#### jc_drum: kicks to cymbals

Four parts, each as loud as you set it: `body`, a sine that falls to its pitch (kicks, toms); `metal`, six square waves (hi-hats, cymbals, cowbell); `hiss`, noise (snares, claps, hats); and a `click` at the start. Body has a decay of its own, metal and hiss share one and a filter. `sus` does nothing here.

```python
d1 >> jc_drum([0], dur=1, tone=54, punch=3.2, pdec=0.07, hold=0.06, bdec=0.45, hard=0.3)
d2 >> jc_drum([0], dur=1/2, body=0, metal=0.5, hiss=0.6, tone=205, hcut=6000, hdec=[0.1, 0.8])
```

The pitch is `tone`, the same for every note. With `key=1` the notes play it, moved by octaves so that they lie around `tone` (middle C becomes the C nearest to it): a kick in tune with the bass, or the bass itself.

```python
d1 >> jc_drum([0, 0, 3, -2], dur=1/2, key=1, tone=65, punch=2, hold=0.2, bdec=0.8)
```

**Samples of your own:** let one stroke sound and bounce it as a character of `play`. Line and `bounce` have the same `dur`, long enough for the sound to die away:

```python
d1 >> jc_drum([0], dur=2, tone=54, punch=3.2, hold=0.06, bdec=0.45, hard=0.3)
bounce(d1, dur=2, filename="my_kick.wav", path="x")
```

Once the log says that the file is written, `d1 >> play("x  x  x ", dur=1/2, spack=1, sample=0)` plays it (`sample` counts your files for that character from 0). A sample costs the processor far less than the synth and goes into patterns with other characters. A whole beat becomes a loop the same way, with `path="loops"`: see *Bouncing players into samples*.

Its 32 presets: `kick` and ten more kicks (`kick_deep`, `kick_techno`, `kick_hard` …), `snare`, `snare_fat`, `rim`, `clap`, `hat`, `hat_open`, `shaker`, `ride`, `crash`, `tom_low`, `tom_mid`, `tom_high`, `conga`, `cowbell`, `zap` and others.

<!-- params jc_drum -->

| Parameter | Default | Range | What it does |
| --- | --- | --- | --- |
| **Pitch** | | | |
| `tone` | 50 | 20 … 1000 Hz | the drum's pitch |
| `key` | 0 | 0 … 1 | 0: always at tone, 1: the notes play it, around tone |
| `tune` | 0 | -12 … 12 | semitones up or down |
| **Body: a falling sine** | | | |
| `body` | 1 | 0 … 1 | how loud |
| `punch` | 3 | 0 … 6 | how many octaves above its pitch it starts |
| `pdec` | 0.06 | 0 … 0.3 | seconds until it has fallen to its pitch |
| `hold` | 0.03 | 0 … 0.5 | seconds at full level before it dies away |
| `bdec` | 0.4 | 0.02 … 2 | seconds it takes to die away |
| `fm` | 0 | 0 … 5 | a second sine bends it: growl, metal |
| `fmr` | 1.5 | 0.5 … 8 | the second sine's pitch, in multiples of the first |
| **Metal and hiss: cymbals, snares** | | | |
| `metal` | 0 | 0 … 1 | six square waves, the ring of a cymbal: how loud |
| `hiss` | 0 | 0 … 1 | noise: how loud |
| `hdec` | 0.1 | 0.02 … 3 | seconds metal and hiss take to die away |
| `hcut` | 6000 | 200 … 12000 Hz | their filter |
| `hband` | 0 | 0 … 1 | the filter lets through: 0 all above hcut, 1 a band around it |
| `claps` | 0 | 0 … 5 | short strokes before the sound: 3 is a clap |
| **All of it** | | | |
| `click` | 0.2 | 0 … 1 | a tick at the start |
| `hard` | 0 | 0 … 1 | distortion |
| `tail` | 1 | 0.1 … 3 | all decays longer or shorter: 0.5 half as long |

<!-- end -->

#### jc_fmsyn: the DX7's sounds

Six sines, the operators: some are heard, the others shake their pitch so fast that new overtones come out. Who shakes whom is one of 32 algorithms. Envelopes of four rates and four levels, rate and level scaling by the note, the pitch envelope and the LFO are the DX7's. All of that lies in a voice; a line chooses one and shapes it.

```python
p1 >> jc_fmsyn([0, 2, 4, 7], dur=1/2, dxv=10, bright=linvar([-15, 10], 16))
```

Its sounds are Yamaha's factory sounds of the DX7, TX7 and FB-01 (426), as hexter brings them: the installer downloads them from hexter's repository, or later Help › Check setup, *DX7 sounds*; the license notice is shown then and lies beside the presets (`presets/jc_fmsyn.LICENSE.txt`). Each voice is a preset: `p1 >> jc_fmsyn:brass_1`. More: Code > Presets > *Import DX7 cartridges* takes those of an installed hexter or Dexed, *Import DX7 folder…* the cartridges (`.syx`, `.dx7`) in a folder of your choice and below. A preset is the voice's number, `dxv=17`; the voices themselves lie in a buffer of the server, loaded at each engine start. Velocity, portamento and the keyboard modes are left out.

<!-- params jc_fmsyn -->

| Parameter | Default | Range | What it does |
| --- | --- | --- | --- |
| **Voice** | | | |
| `dxv` | 0 | 0 … 425 | the voice's number; a preset's name sets it |
| `bright` | 0 | -20 … 20 | the modulators louder or softer: brighter or duller |
| `etime` | 1 | 0.1 … 4 | all envelope times multiplied: 0.5 is twice as fast |
| `dxbuf` | 1023 | 0 … 1023 | the server's buffer the voices lie in: leave it alone |

<!-- end -->

### Macros

A macro is a short word that `Tab` turns into code. Every macro starts with `:` where a value goes (after `=`, `(` or a comma), where Python code can have none: `lpf=:knob` is never taken for a variable `knob`. Typing `:` there lists the macros that fit where the cursor is; one chosen is done at once. `Ctrl+Z` takes a macro back in one step.

- **`lpf=:knob`**: MIDI learn behind the `=`: move a knob or fader and it is written there, with a range that fits the parameter (as `Ctrl+L`). Without a controller the parameter's knob is written as code, `jcmidi.cc(21).hz(200, 8000, default=8000)`, its number to fill in.
- **`:Am7`** in a note list: the chord's notes as degrees of the line's scale and root, `[0, :Am7` becomes `[0, (5, 7, 9, 11)` in C major. A tone outside the scale becomes a degree between two (`3.5`), which Renardo plays there. Names: `C`, `C#`, `Db`, … with `m`, `7`, `maj7`, `m7`, `6`, `m6`, `9`, `maj9`, `m9`, `add9`, `dim`, `dim7`, `m7b5`, `aug`, `sus2`, `sus4`.
- **`:dub`** where an argument of a player call goes: effects for any synth, set as a preset's values are (what the line has else stays). JamCoder brings `:dub`, `:space`, `:lofi`, `:dirt` and `:dry` (all off). Code > Presets > *Save effects as :name…* keeps the effects of the cursor's line as one; they are in `presets/effects.json`.
- **`pluck:soft`, `play:house`**: the presets above, the `:` right after the synth.
- **`p2 >> :p1`**: p1's call, with what follows it (`.every` …): the same sound for a second player to change. After `>> :` the list shows the players there are.
- **`:rev4`** right after a player's closing bracket: a variation every 4 beats, `p1 >> pluck([0, 2]):rev4` becomes `p1 >> pluck([0, 2]).every(4, "reverse")`. Also `:shuf` (another order), `:rot` (moved on by one), `:mirror`, `:stut` (one note four times), `:jump` (a step skipped); without a number the 4 is a tab stop.
- **Your own:** a macro is a file, as a snippet is, with a line `# trigger:`. JamCoder brings `:lin200-4000/16` (becomes `linvar([200, 4000], 16)`), `:e3/8` (`PDur(3, 8)`) and `:harm2` (below):

<!-- no-check -->
```python
# lin: a sweep between two values over bars
# trigger: lin{lo}-{hi}/{bars}
linvar([{lo}, {hi}], {bars})
```

A `{name}` in the trigger takes a word or a number, the code gets it where it names it; `${1:…}` are tab stops as in snippets. Three names come from the document: `{player}` and `{synth}` of the player on the cursor's line or the last one above it, `{next_player}` a free name for that synth. JamCoder's `:harm2` on a new line under `p1 >> pluck([0, 2])` becomes `p2 >> pluck(p1.pitch) + 2`, a second voice two steps above. File macros also go at the start of a line. Code > Macros > *Macros…* lists them all (Enter types one at the cursor), *New macro…* opens a new file in `macros/` in the configuration folder, *Edit macro…* opens one (a built-in one as a copy that replaces it). Saving the file puts the macro in use.

### Synths of your own

File > *New synth…* asks for a name and opens `name.scd` from a template: a SuperCollider `SynthDef` as Renardo's own synths are written (the note's pitch from `In.kr(bus, 1)`, the length `sus`, `ReplaceOut.ar(bus, osc)` at the end). `Ctrl+Enter` loads it, whole; the status line says when SuperCollider has it, and from then on `p1 >> name([0, 2, 4])` plays it, with Renardo's effects, completion, the browser and the Player view. An error marks its line, as in Python; a bracket that does not close is told before sclang sees the code.

A `.scd` tab is coloured as SuperCollider and completes UGens (`SinO` → `SinOsc`), their rates (`SinOsc.` → `ar`, `kr`) and inside the brackets their arguments with defaults (`freq:`); the status line shows the arguments of the call the cursor is in, `F1` all its forms. The names come from SuperCollider itself, those of the sc3-plugins marked as such.

JamCoder's own synths load at each start before yours, and one of yours of the same name wins. The synths live in one folder for all sets, `~/.config/jamcoder/synths` on Linux (the configuration folder elsewhere), and load each time the engine starts. A name of Renardo's own (`pluck`) is not taken: choose another.

Help > Tutorials, lesson "Synths of your own", goes through it step by step: make a synth, play it with Renardo's effects, change it while it plays, give it a parameter of your own.

### Bouncing players into samples

`bounce(p1, dur=4, filename="loop.wav", path="x")` records what `p1` plays into a sample of exactly `dur` beats. Several players or a `Group` work too: `bounce(d1, d2, dur=8)`. The recording starts at the bar after next, so the tails of the bar before ring in. It always starts on the first beat of a bar, on a beat `dur` divides (`loop(name, dur=…)` starts its file on exactly those beats, so the loop lines up with what it was taken from), and, if the patterns come round within 32 beats, where they begin: a pad of four chords is recorded from its first chord. A player that is not playing is not bounced, and a bounce in which nothing played writes no file: a good file is never replaced by silence. It runs inaudibly beside the music: the audience hears everything as before, and the file holds only the players named. The log says when it starts and when the file is written.

A loop only joins up if what is bounced comes round in `dur` beats. A bass of three sixteenths (`[0, 2, 4]`, `dur=1/4`) repeats every 0.75 beats; four beats of it end in the middle and the loop jumps at its seam. The log then says so and which `dur` fits: `bounce: p1 repeats every 0.75 beats, not in 4: dur=3 loops seamlessly, dur=12 with the bar too`. Random patterns have no such cycle and get no hint. If a loop stumbles at its seam all the same, give `loop` a larger `dur` than the file, such as `loop("loops/beat", dur=32)` for 8 beats: the loop synth repeats the file by itself without a gap, and Renardo starts it again only every 32 beats (each start is a little off in time, see docs/renardo-internals.md).

The file goes to the JamCoder sample pack, `JamCoder/samples` in your music folder (`~/Music`, or as your desktop names it, such as `~/Musik`; without one `~/JamCoder/samples`; the variable `JAMCODER_SAMPLES` sets another folder). `path` says where inside it:

- A single character of a play string, such as `"x"` or `"-"`: the sample joins that character in the JamCoder pack, sample pack 1: `play("x", spack=1, sample=n)`.
- A folder name such as `"loops"`: `loop("loops/loop")` plays it.
- An absolute folder: the file goes there.

Without `filename` the file is named after the players and the time. The snippet `bounce` and the completion inside `bounce(` help with the arguments.

**The bounce window.** Tools > *Bounce…* (`Ctrl+Shift+B`, also in the right-click menu) does the same without code, for the players of the selected lines, else of the block at the cursor. *players*: all of them are ticked. One that does not play (*not playing: bounced unheard*) is bounced from a hidden copy: it plays the player's line on a bus nobody hears, for the bounce only, and stops after it. The player itself, the hall and everything that plays stay as they are; you can even start the player meanwhile. This needs the engine's synths on the server (as cueing does). *from*: *as they sound* records the players that play as you hear them, knobs and all; *as written* bounces every player from a hidden copy of its line as the text has it, also one that plays (say, a line you changed but did not run). *length* in beats: when the players come round in a known number of beats, the window sets the fewest whole bars in which they all do (up to 256 beats) and says *loops seamlessly*; if that is longer or not known, the bars in which the longest of them comes round. A stopped player counts with what it played last. Another length shows the log's hint. *to*: a folder of the JamCoder pack (`loops`), a play character (`x`, `-`) or a whole path; the window keeps a folder of the pack or a character for the next time, a whole path not. *name*: the file's name, at first after the players. *save as…* chooses folder and name anywhere with your desktop's dialog, for this bounce only: the next window starts at the pack's folder again. Below stands the file it writes, in the warning colour with *there is one: it is replaced* when there is one. *bounce* (`Ctrl+Enter`) starts it; the bar counts in to the bar the recording starts on (*starts in 3 beats*), fills while it records (*recording 3/8 beats*) and turns green when the file is written. Then the window says how the file plays, on a player the text does not use yet (`l1 >> loop("loops/groove", dur=8)`), and *copy line* puts that line on the clipboard. While it records, *stop* cancels it: no file is written. Closed meanwhile, the bounce goes on, and the status line says when it is done. One bounce at a time.

![The bounce window for d1, d2 and b1: 8 beats into loops, recording 3 of 8 beats](images/bounce.png)

### Live input

`a1 >> audioin(dur=4, channel=1)` plays the first input of your audio interface as a player, with effects as on any other (`channel=(1, 2), pan=(-1, 1)` for two inputs). Each note is a stretch of the input. JamCoder crossfades the notes over 50 ms and sends them out in step with the input, so it sounds through; in Renardo alone it dips by up to 5 dB where two notes meet. Short notes get softer edges that way: for hard cuts, as in `dur=1/4`, set `fade=0.01`. With a microphone use headphones, or it rings. The input comes back late by two audio buffers (section 13, *Linux: crackles and latency*). The snippet `audioin` and Help > Examples > *Live input* help to start.

### Cutting a sample: the sample editor

Put the cursor on a `loop(…)` line and press `Shift+F8` (Tools > Sample editor). A window shows the waveform of the file Renardo plays for that line, with its beats and bars. The highlighted stretch is the cut: what the line plays. Anywhere else `Shift+F8` asks for a sound file; *open…* in the window opens another one.

![The sample editor: a loop in four slices, played as 1 3 3r –](images/sample_editor.png)

- **Start and end:** drag the two markers. They snap to the grid (1/16 to a bar, or off); hold `Shift` to place them freely. On the grid the cut stays a whole number of grid steps long, counted from the start, so the loop keeps to the beat: moving the start pulls an end that sits off the grid (often the end of the file) back onto it.
- **Slices:** cut the stretch into 2 to 16 equal slices. The row under the waveform says which slice plays at each step: click a step to choose its slice from a list, right-click to leave it out (and again to bring it back). Or type them into *order* at the bottom, a number for each step and `-` for one left out: `1 3 3 -`. *in order* undoes the shuffle.
- **Backwards:** *reverse* turns the whole cut round: in one piece it plays backwards, in slices the last slice comes first, each backwards. For a single step, click it and tick *backwards*, or add an `r` in *order*: `1 3r 3 -`. In the waveform the step shows backwards, and its number gets an arrow: `←3`. In the cut the waveform shows what plays at each step; the file as it is lies behind it as a shadow.
- **Listen:** a click in the cut plays the step there. *▶ play* (or the space bar, or `Ctrl+Space`) plays the cut as the line will, slices in their order and the ones left out silent, round and round until *■*. A line moves over the waveform where it plays.
- **tempo:** the file's tempo. JamCoder guesses it from the length and `dur` (or the clock); if the bars do not sit on the beats, type the right one.

*apply* (`Ctrl+Enter`; *apply ●* while there are changes) writes the cut into the line, and a playing player hears it right away. A file opened from disk becomes a new player, `s1 >> loop(…)`, below the block at the cursor; *apply* writes into it from then on. The file itself is never changed; the cut is only code:

<!-- no-check -->
```python
l1 >> loop("rec/take1", 2, dur=4, tempo=120)                           # from beat 2, four beats
l1 >> loop("rec/take1", [0, 2, 1, 3], dur=1, tempo=120)                # four slices, shuffled
l1 >> loop("rec/take1", [0, 2, 1, 0], dur=[1, 1, 1, rest(1)], tempo=120)  # the last left out
l1 >> loop("rec/take1", dur=16, tempo=120, rate=-1)                     # backwards
l1 >> loop("rec/take1", [0, 2, 1, 3], dur=1, tempo=120, rate=[1, -1, 1, 1])  # the second step backwards
```

**save…** writes the cut as it plays (slices in their order, backwards where they play so, the ones left out silent) into a WAV file of its own, by default next to the original as `…_cut.wav`. The window then shows that file, and *apply* puts it into the player in place of the original: `l1 >> loop("rec/take1_cut", 0, dur=6, tempo=120)`. **save trimmed…** keeps only the ends cut off, as `…_trim.wav`: the stretch between the markers as it is in the file, slices and order left aside. Use them to keep a trimmed take, or before *stretch*.

**stretch** fits the file to the tempo without changing its pitch: the line becomes `l1 >> stretch("rec/take1_cut", 0, dur=6, tempo=120)`, Renardo's `stretch` synth, which plays the whole file over `dur` beats (grain by grain, so it may sound a little grainy). Without it, `tempo=` follows the clock by playing faster or slower, which also moves the pitch. `stretch` plays a whole file only: for a part of one, *save…* the cut first. Untick it to go back to `loop`. It plays forwards only.

The second value of `loop` is where it starts, in beats of the file; `tempo=` tells Renardo the file's tempo, so the loop follows the clock when you change it. WAV files are read directly; FLAC, AIFF, MP3 and OGG need ffmpeg.

### Drum patterns: the beat editor

Put the cursor on a `play("…")` line and press `Ctrl+Alt+E` (the editor for the line), `Ctrl+Alt+D` (Tools > Beat editor), or right-click the line. The play string opens as a step sequencer: a row (track) for each sample, a column for each step; a thin line marks every beat. Anywhere else the editor opens an empty grid with kick, snare and hi-hat for a new player.

![The beat editor: kick, snare, hi-hats split in two, a clap and the volume of each step](images/beat_editor.png)

- **Steps:** a click sets or clears a step, and dragging paints more. The arrow keys move the frame and `Space` sets the step under it. *steps* makes the pattern longer (it repeats) or shorter, *split* divides every step into 2, 3 or 4 parts (`[oo]` in the string), and *dur* is the length of a step in beats. A pattern longer than the window scrolls sideways (the bar below it, or `Shift` and the mouse wheel); the fields at both sides stay, and the grid follows the playhead and the frame of the arrow keys.
- **Tracks:** at the left of each track its character (`x`, `-`, `%`, `=` …), at its right the number of the sample in its folder (`|x2|` in the string); type into both. `✕` takes the track out, *+ track* adds one. `…` beside the character opens the browser at its samples: listen there, and `Enter` (or a double click) gives the one chosen to the track instead of the code.
- **Parameter rows:** the rows below the grid set a parameter per step, one row each: `amp`, and every parameter the line has. *+ parameter* adds a row; type its name in the field at its left or pick one of the suggestions: `amp` (volume, 0 to 1), `pan` (−1 left to 1 right), `rate` (speed, below 0 backwards), `echo`; any other name goes from 0 to 1. `✕` takes a row out, its values back to the default. Drag a bar to set a step; a double click sets it back to the default. In the line it becomes a list, `pan=[0, 1, -0.9, 0]`, one number when all steps are the same, and goes out again when all are back at the default. A parameter the line gives as code (`rate=var([1, 2])`) is shown, not changed.
- **▶ play** plays the grid on a helper player from the next bar, with the line's other values (effects, `pan` …), together with your set, while the line's own player plays on as it was; every change is heard at once. *■ stop* ends it. An orange frame runs along with the step that sounds: of the helper while it plays, else of the line's own player. The cue switch beside it sends the helper to the headphones only (a sound card with a second output, settings page *Audio*).
- **apply** (`Ctrl+Enter`) writes the grid into the line and stops the helper. A player that plays hears it at once; without a line it becomes a new player (`d1`, `d2` …).
- **Undo:** `Ctrl+Z` takes back the last change in the grid (a drag is one), `Ctrl+Shift+Z` or `Ctrl+Y` makes it again.

Two samples on the same step need layers: the string becomes one layer per track, `<x...x...><..o...o.>`. Strings with `(…)` (one of several each time round) or `{…}` (a random one) have no place in a grid; the editor says so and leaves them alone.

### Melodies: the piano roll

Put the cursor on the line of a player with notes (`p1 >> pluck([0, 2, 4], dur=1/2)`) and press `Ctrl+Alt+E` (the editor for the line), `Ctrl+Alt+I` (Tools > Piano roll), or right-click the line. The notes open over time: a row for each degree of the scale, named after its note (from the clock's scale and root, `oct=` and `root=` of the line; a line with its own `scale=` shows the degrees only), a column for each step of the grid. Anywhere else an empty roll for a new player (`p1`, `p2` …), in the synth and with the effects the live keyboard plays (else `pluck`), as its keys sound in the roll.

![The piano roll: a line with a chord and an octave jump, the volume of each note below](images/piano_roll.png)

- **Notes, as in a DAW:** a double click on an empty place sets a note one step long; a double click on a note, or a right click, takes it out. A click on a note selects it (and plays it). Drag it to move it in time and pitch, drag its right end for its length (the pointer turns into a double arrow there). With **draw** on (`B`) a single click on an empty place sets a note, and dragging to the right makes it longer; the pointer is a pencil then. The arrow keys move the frame, `Space` sets or takes out the note there. For the note under the frame: `Shift+←` `Shift+→` make it a step shorter or longer, `Alt` with the arrows moves it a step in time or a row up or down (the frame goes along), `Delete` takes it out.
- The length follows the notes: the roll loops after the last bar that has a note. The grid runs on to the window's end; a note set past the loop adds its bar, and bars left empty at the end go (a loop shorter than a bar stays so while its notes fit). The top left says how long it is. **grid** is the step: 1 beat down to 1/16, and 1/3, 1/6 or 1/12 for triplets. Notes need not lie on it: a take played in without a grid keeps its timing (to 1/48 of a beat), shows where it was played, and is written back as it was. Moving such a note keeps its offset; its end, dragged, lands on the grid.
- **Each note its own length:** in a chord every note has its own end. A root held under changing chords is one long bar, and the line gets a tuple in `sus` for that chord, one length per note: `sus=[(4, 1, 1), 1, 1, 1]`. Renardo plays a chord note by note, so each sounds as long as its own. A recording from the keyboard writes it the same way.
- **Selecting several notes:** drag from a free place to draw a rectangle: the notes it touches are selected (with `Shift` or `Ctrl` they join those selected before). `Shift`+click or `Ctrl`+click takes a note into the selection or out of it; a click on a key of the rows selects every note of that pitch. `Ctrl+A` selects all, `Esc` or a click on a free place none (with none selected, `Esc` closes the window). Dragging a selected note moves them all, by whole grid steps and rows (a note off the grid keeps its offset, and a value such as `amp` goes along); a note of the others where one lands goes. With `Ctrl` held a copy moves and the notes stay; with `Alt` held they move off the grid, to 1/48 of a beat. Dragging the end of one makes all of them longer or shorter by as much. With notes selected the arrow keys move them a step or a row, `Shift+↑` `Shift+↓` an octave, `Shift`+← → make them shorter or longer, `Delete` takes them out.
- **Copy and paste:** `Ctrl+C` copies the selected notes (none selected: the one under the frame), `Ctrl+X` cuts them, `Ctrl+V` puts them in at the frame, with their values, `Ctrl+D` puts them in again after themselves, a beat, two beats or whole bars on, as far as they reach: notes from the bar's one copy onto the next one (shorter than a beat: right after them). `Ctrl+U` quantizes as the quantize row says.
- **Zoom:** `Ctrl`+mouse wheel makes the grid wider or narrower around the pointer, as do `Ctrl++` and `Ctrl+-`; `Ctrl+0` fits the loop into the window again. `Shift`+mouse wheel scrolls sideways.
- **quantize** opens a row under the bar: **quantize to** a grid, **strength** (100 % onto it, 50 % half the way, 25 % a little, so the feel stays), **lengths too** (the ends as well, else only the starts move). **quantize all** moves every note (**quantize N selected** only those selected), one undo step; ▶ to hear it, apply to keep it.
- **Parameter rows:** as in the beat editor, a row per parameter (`amp`, `pan`, `echo`, `room` suggested, any other name too; *+ parameter* adds one, `✕` takes it out), a bar for each time notes start.
- **▶ play**, **■ stop**, cue switch, **apply** and undo (`Ctrl+Z`, `Ctrl+Shift+Z` or `Ctrl+Y`) work as in the beat editor. ▶ starts from the roll's beginning at the next bar; while the line's player plays, it keeps in step with it instead. ■ also stops the line's player. ▶ plays the line as it would be, with its other values (`oct`, `scale`, effects), on a helper player; in the headphones too, with cue. A thin line runs along with what sounds. A long roll scrolls sideways.
- **The rows reach far:** four octaves under the root and four over it (more if notes lie further). The roll opens with its notes in the middle; the mouse wheel or the scrollbar at the right scrolls the rows up and down, `Shift`+wheel sideways. The frame, notes moved with the keys and a drag past the top or bottom edge take the rows along. A taller window shows more rows.

In the line, notes that start together become a chord (`(0, 4)`), the time to the next note its `dur`, and how long it sounds its `sus` (only where that is not its `dur`); a gap before the first note becomes a silent `None` in the notes (`[None, 0, 2]`). `None` stays silent even when you change the lists to different lengths; `rest(…)` in `dur`, which the roll reads too, silences whatever note falls on it then. Lines whose notes come from code (`var(…)`, `PDur(…)`, a list in a list) stay as they are; the roll says so.

**From the keyboard to Renardo's notes: the keys view.** *keys* at the top right turns the rows into a keyboard on its side, every semitone a row, the scale's tones lighter. Beside each key stand its note and the degree Renardo plays there, so you can read off how a melody you know becomes code. The tones of the scale are whole degrees: in C major C is `0`, E `2`, the C above `7`. A tone between two of them is a degree between them, the part of the way it lies: C# is `0.5` (half way from C to D), and in a scale with a step of three semitones the tones between are thirds (`16/3`). The line under the roll says what the row under the mouse is, e.g. `D#5 · 1.5: between 1 (D) and 2 (E), not in major`. Notes set there are written with those degrees (`[0, 1.5, 4]`); a line that has such degrees opens in this view (*degrees* has no row for them). To avoid them, choose another **scale** at the top: every note keeps its pitch and gets the degree it has in the new scale, and the line gets `scale=Scale.…`. In `chromatic` every semitone is a whole degree (C# is `1`, E `4`); a scale with the note in it makes it whole too (D# is `2` in minor).

![The keys view: a keyboard on its side, notes and degrees, a tone between the scale's](images/piano_keys.png)

**Playing into the roll.** The roll listens to the live keyboard (a MIDI keyboard, or the keyboard window):

- **See what you play:** the keys held light their rows (and their keys in the keys view), and the line below says what they are in Renardo: `E5 · 2: note 3 of major`, for a chord `C5 E5 G5 · (0, 2, 4)`.
- **Hear a row:** a click on a key or a row's name plays that note on the live keyboard while the mouse is down (with cue in the headphones).
- **step** turns on step input, with a row of its own: a key or a chord played (or a key clicked) goes to the frame, **step length** long, and the frame moves on by that; play the next one when you like, not in time. A chord counts once all its keys are up again. With the roll in focus: `1` to `6` pick the length (whole note, 4 beats, to 1/32), `→` is a rest of that length, `-` ties (the last step's notes a length longer), `Backspace` takes the last step out and goes back. `Space` stays as it is in the roll; in the keyboard window it starts a recording.
- **● rec** (with a keyboard) records into the roll rather than into the code: from the next bar, with the roll playing if it has notes, so you play over it; press it again to stop. The notes lie where you played them in the loop, over those there (an overdub; a note on one of the same row and time is left out), as played, to 1/48 of a beat; *quantize* tightens them, `Ctrl+Z` takes the whole take out. Into an empty roll a take comes as a loop of its own bars. *apply* writes it into the line.

### Keys and scales: the circle of fifths

Tools > Circle of fifths (`Ctrl+Alt+F`) opens a window to hear keys, choose one, and see how Renardo's degrees become notes in it. It starts in Renardo's key (`Scale.default`, `Root.default`) and follows it until you choose another.

![The circle of fifths in D major: the scale as an arc, its chords, the keyboard below](images/fifths.png)

- **The ring:** outside the twelve major keys, a fifth apart (C at the top, G to its right, F to its left), inside the relative minor of each. The notes of the scale are light, its root is in the accent colour. The notes of a major scale and its modes lie side by side: moving to a neighbour changes one note. The middle names the key and how its scale sounds (*wistful, hopeful* for dorian), in a colour: warm for a scale with a major third, from light orange (lydian) to dark brown (mixolydian), cool for one with a minor third, from light blue (dorian) to anthracite (locrian). The colour is lighter the brighter the scale sounds. The key itself (C or D major) has no mood of its own: with equal tuning one only sounds higher than the other. The ring is written as usual, sharps to the right of C and flats to its left; the notes of the scale as the key writes them (F major has Bb, E major G# and D#), in the code too (`Root.default = "Bb"`).
- **Notes and degrees:** the ring and the keys show both. The degrees count from the root as Renardo plays them; a note outside the scale is a degree between two (`0.5`). Round the ring they go up by 4 (0, 4, 1, 5 …), as each place is a fifth on; on the keys they rise one by one.
- **Choose and hear:** **root** at the top, or a click on the outer ring, makes that note the root (the scale stays, minor becomes major), on the inner ring its minor key; the scale plays up an octave. `←` `→` go a fifth down or up, `R` to the relative key (C major ↔ A minor), `P` to the parallel one (C major ↔ C minor), `Space` plays the scale again. **scale** at the top offers every scale Renardo knows.
- **Chords:** for a scale of seven notes, a button for the triad on each degree: numeral, name and its degrees (`V` in C major is G, `(4, 6, 8)`). A click or `1` to `7` plays it, the mouse over it lights its keys, `Shift`+click writes its degrees at the cursor.
- **The keys:** two octaves from C4 (degree 0 with `oct=5`), the scale's notes light, the root in the accent colour, the rest faded. The mouse over a key lights its place on the ring and the other way round; a click plays it.
- **apply** (`Enter`) puts the key into the code. **all players** sets `Scale.default` and `Root.default` at the next bar. **this line** writes `scale=Scale.…, root=…` into the player line at the cursor. **keep degrees**, the default, leaves the notes as they are: the melody keeps its shape and sounds in the new key. **keep notes** (only for the line) makes the line sound as before instead: its degrees are written anew for the new scale, a note outside it as a degree between two. When the number of notes changes (major to a pentatonic scale) the window says so: the same degrees then make another melody.

### Live looping: the looper

Tools > Looper (`Shift+F11`) opens the looper. It records your audio input in step and plays the take back as a loop, without a gap.

![The looper: input, gain, level and the last take over its bars](images/looper.png)

- **Before you record:** choose the *input* (1 is the first, as with `audioin`; *stereo* takes it and the next) and set the *gain* until the level moves well without turning red (double-click the slider: 0 dB). *live monitor* sends the input to the speakers, also while it records. What is recorded is the input after the gain.
- **fx:** effects as code, as after a synth's notes: `lpf=800, room=0.4`. With *live monitor* you hear the input through them while you play (`Enter` applies them), and they go into the take's code: `l1 >> loop("rec/take1", dur=16, lpf=800, room=0.4)`. The take itself is recorded without them, so you can change them later in the code.
- **length:** *free*, or 1, 2, 4, 8 or 16 bars. A free take runs from ● rec to ■ stop (at most 32 bars): press both in time with your playing, JamCoder rounds them to bar lines and counts the bars from the tempo.
- **● rec** arms the take. With *count-in* the next bar clicks, one, two, three, four, and the take starts on the one after it: start playing there. Without it the take begins on the bar line nearest the press, also one just passed: while the window is open the looper keeps the input's last seconds, so what you played before you pressed is in the take. **■ stop** ends it on the bar line nearest the press, also a take with a length (it becomes shorter). If that line has passed already, the loop joins at the next bar. **✕ cancel** throws it away while it waits or records.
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

### Mixer, Player, controls, launcher and sequence

Below the editor there is one place for five views. They work with the mouse, with or without a device; a device only moves what they show. `F6` shows the mixer, `F7` Player, `Shift+F7` the controls, `F8` the launcher, `Ctrl+F8` the sequence; the same key again folds it to its head, `Shift+F6` goes on to the next one (mixer, player, controls, launcher, sequence), `Ctrl+Alt+M`, `P`, `C`, `G` do the same with a letter (`Ctrl+Alt+V` folds whatever is shown), and the tabs at the top right switch too. In the settings (page *General*, *in a window*: *views*) they get a window of their own instead, for a second screen; the keys work there too.

![The mixer (F6): a strip per launcher column](images/view_mixer.png)

**Mixer (`F6`).** A strip per column of the launcher: the players in the order they first appear in the text, or a group marked `# [strip]`. The strip's name is in the track's colour: full while the player sounds, dimmed when it is stopped or muted, blinking while it waits for the bar. Each strip has a pan knob, a volume fader and five buttons: `S` stops or starts the player now, `B` at the next bar (it blinks while it waits), `M` mutes it, `◎` solos it, `cue` sends it to the headphones (see *Cueing*). Above them, `↳` puts the cursor on the block the player plays now (in the tab that ran it; else on its first line), and `▤` shows the player in Player, as a click on the strip's name does. Player's strip has `↳` too. The fader sets the player's `amplify`; it does not touch your code, so a new `Ctrl+Enter` keeps the level. Below it the value as you would write it (`amplify`, `1.00` as written) and the level in dB (`0.50` is `-6 dB`). As on a mixing desk, `0 dB` is not at the top: a fader starts at four fifths of its way, and above that it makes a player up to `+6 dB` louder (`amplify` 2.0); a device's faders work the same. A double click on the fader goes back to `0 dB`. Left of the fader a thin bar shows what the strip's players sound now: the peak as a bar that falls slowly, the highest one as a line that waits a moment before it falls. The bar is green up to -12 dB, yellow up to -3 dB and red above; the scale spreads its top, as DAW meters do. A small lamp above it lights red for two seconds when the peak reaches 0 dB. The bars run only while a view is shown (not folded) or the looper is open. A mute stays until you lift it, also when the player stops and starts again; `M` is then dimmed. Every strip is shown side by side, with a frame in the device's colour round the strips its faders reach. The strip of the player at the cursor has a frame. In the settings (page *Views*) the mixer can show one bank of 8 strips at a time instead, turned by the page bar in the head (see *Pages* below), and a device's bank buttons can move them by one strip instead of a bank.

**Master.** At the right of every view, the same strip in the same place whichever view is shown: the volume of everything that sounds, after every player (also those that have no strip). Its knob pans the whole output (a double click: the middle). Its bar shows the sum, so red there means the output clips. Like a strip's, its fader has `0 dB` at four fifths of its way and `+6 dB` at the top; a double click goes back to `0 dB`. The master fader of a grid controller moves it; for another control, right-click the master, choose *learn a control* and move the knob or fader, e.g. the volume fader of a keyboard (a keyboard's volume fader then moves the master only). JamCoder remembers that control; *forget* in the same menu lets it go. After a restart of the engine the master is back at `0 dB`.

![Player (F7): the strip, then the parameters the code gives the player at the cursor](images/view_player.png)

**Player (`F7`).** The player at the cursor: on the left the same strip as in the mixer, then a control for each parameter **your code gives the player**, close together, 14 a page. **Your code sets the order:** the parameters stand in the order they stand there (its calls, and lines such as `b1.room = 0.3`); one you type later goes to the end. A control keeps its place while the player is there; *as in code* in the view's head (or *Code > Player controls as in code*) puts them in the code's order again. *all*, beside the player's name, also shows the parameters of the synth that the line does not name, dimmed and at their defaults, behind those of the code; moving one writes it into the line. The upper row holds the effects, the lower one the synth's own arguments, read from its SuperCollider file. The settings (page *Views*) change that: mixed in the code's order (row by row or column by column), and parameters that never get a control (`dur, sus` at first). Turning a knob writes the value into the player's line, as if you had typed it, and the player plays it at once. A knob on a `var` or a pattern follows the value it plays and cannot be turned. The knob of the parameter at the cursor has a frame, and its page comes on screen. **+ parameter** in the head adds a parameter the line does not name yet: a list with a search field opens, the cursor in it; type a few letters (`lp` finds `lpf` and `lpr`) and press Enter for the first, or pick one with `↑` `↓`. It goes into the line with its default value, on a new line of its own (page *Views*, *new parameters*). A right click on a knob gives *learn* (or `Ctrl+L` on its number: the next control you move on any device drives it, `jcmidi.cc(n)` in the line), *to controls* and *remove*, which takes the parameter out of the line. All pages stand **side by side**, a frame in the device's colour round the columns it reaches; when they are wider than the view, the page bar in the head (`◀ 2 / 3 ▶ ○ ● ○`, the wheel too) scrolls to a page. In the settings (page *Views*, *player*) they can show one page at a time instead, and a device's ◀ ▶ can move by **a column**.

**Fold and unfold.** The `▾` in the middle of a view's head folds the view to its head at the lower edge of the window; its title and tabs stay, `▴` brings it back, and so does a click on the lit tab. `F6`, `F7`, `Shift+F7` and `F8` open their view, or fold and unfold it when it is shown. JamCoder starts with the view of last time, folded or not. All views are at least as high as the highest of mixer, player and controls.

**Pages.** Player, the controls and the mixer show all their pages side by side; in the settings (page *Views*) each can show one page (one bank) at a time instead. Then, with more than one, the head shows `◀ 2 / 3 ▶ ○ ● ○`: the arrows, the mouse wheel over the view or a click on a dot turn them. Turning on screen moves only the screen. A device keeps its page; its own page buttons turn it, and the screen goes along. The page a device works has a dot in the device's colour, and on that page each control has a small mark in the same colour: **K3** is the device's knob 3, **F3** its fader 3 (place 1 is the strip). When the screen shows another page, **`→ 2`** goes back to the device's. The tab of the mode a device is in has a dot in its colour too (two devices, two dots). The first device is orange, the next sky blue, then magenta …; *colours* on the settings page *Devices* names them yourself (`orange = nano, sky = apc`: a word of the device's name). JamCoder learns a device's mode when it connects.

![Controls (Shift+F7): parameters of any player on a page; the nanoKONTROL2 works it, framed in its colour](images/view_controls.png)

**Controls (`Shift+F7`).** Controls you choose yourself, each for one parameter of one player (`b1.lpf`), from all instruments and effects of the set. Unlike Player they do **not** follow the cursor: you keep steering an instrument while the cursor is somewhere else. A page has two rows of 8, knobs above and faders below, as on most controllers. **To sort them,** drag a control by its name onto another place of the page (the two change over), or right-click it: *← move left*, *move right →*, *↕ to the other row*. Moving one writes the number into that player's line (the line of the block it ran last, else its first) and the running player hears it at once, as in Player. A parameter that is a `var` or a pattern is locked and says *var* or *pattern*; a player without a line says *no line*. **To fill them,** click the `+` of a free place: a list with a search field over all players opens (`lpf` finds `b1.lpf` and `p1.lpf`, `b1` all of `b1`'s; what the code names comes first; what the page has already is left out, a parameter is on a page once), Enter takes the first. Or right-click a control in Player and choose *b1.lpf to controls*: it goes into the first free place of its row on the page shown (effects to the knobs, the synth's own arguments to the faders; on a full page to the next). The page bar turns the pages (see *Pages*); its *+ page* makes a new one. All pages stand **side by side**, with a frame in the device's colour round the columns it reaches; in the settings (page *Views*, *controls*) they can show one page at a time instead, and a device's ◀ ▶ can move by **a column** instead of a page (also with one page at a time: then the marks K1 … F8 show where it is). In the controls a right click gives *learn b1.lpf* (MIDI learn, as in Player) and *remove*. The pages are lines of your set, one per page, which JamCoder writes and reads itself, also before they ran:

```python
jcctl.page(1, knobs=["b1.lpf", "b1.room", "p1.echo"], faders=["b1.atk", None, "p1.rel"])
```

`None` leaves a place free. Running the line only checks it. JamCoder puts the first page at the end of the text, with a comment that says what it is; a line you move elsewhere stays there.

![The launcher (F8): a column per player, a row per variation](images/view_launcher.png)

**Launcher (`F8`).** A frame in the device's colour shows the part of the grid a grid controller reaches now; its arrow keys move it by one column or row or, in the settings (page *Views*), by a page. Its faders, if it has any, follow its columns. The grid of your blocks: a click on a pad runs its block at the next bar, `Shift`+click stops its player, `▶` starts a whole row. The `■` under a column stops its player at the bar (`Shift`: mutes it), the last `■` stops all of them. A pad that plays, pressed again, runs its block again, as a clip in Ableton (settings, page *Views*, *a playing pad*: *stops* makes it a switch). Until the bar a launched pad blinks; its column's `■`, `Shift` on the pad or `F10` on its line cancels the launch, and launching another block of the same player replaces it. The pads share the view's width; a label too long for its pad ends in `…`, the tooltip has all of it. The view grows with its rows up to eight; with more it scrolls, and scroll bars show only then.

![The sequence (Ctrl+F8): the plan of the text's afters, a lane per column, the line where the music is](images/view_sequence.png)

**Sequence (`Ctrl+F8`).** `▶ play` in its head (`Ctrl+Shift+F8`) plays the arrangement: its first step starts on the bar, and from then on each `after` hands over by itself. `‖ pause` stops everything and keeps the bar (a dashed line): `▶ play` goes on from there with all the clips of that step. *Stop all* and *panic* go back to playing by hand and forget the bar: what an `after` planned goes, `Ctrl+Enter` or the launcher start blocks without their `after`, and `▶ play` starts from the beginning. So does the arrangement's end, but what plays plays on: a last step without `after` (it plays on as a loop), a stop, or a chain broken off by hand (its players stopped, or its block run again). A loop you start later never hands over by surprise: the arrangement only plays when you start it. A click on the bar numbers plays the arrangement from that bar: its step starts on the next bar line, counted as if the bars before had played. The view shows the plan of the text's `after`s, the launcher on its side: a lane per column, time running to the right from the first scene (or block) with an `after`, a block for each clip as long as the chain lets it play, in its colour and with its label. On top the steps and the bar numbers: `↻ intro` is where the chain comes back, `■` a stop; a step without `after` plays on and fades out. How long a step is comes from the text, as `after` counts: `times` runs of the block's longest player (random notes or a `var`: bars). While an `after` runs, a white line shows where the music is, and the view keeps it in sight. Without `after` in the text it stays empty. A click on a clip goes to its block in the editor, straight to the `after` line if that block holds the step's `after`; a click on a step's name goes to its `after`. The wheel scrolls; `−` and `+` in the head (or `Ctrl`+wheel, about the mouse) zoom, `fit` shows the whole plan. The view opens with the whole plan in sight, and keeps it so as the plan changes; a zoom you set by hand stays, also when you switch views, till `fit`. The line where the music is follows the sound (the clock runs a little ahead of it), smoothly between beats.

**Devices.** A fader box or a grid controller with a device file (JamCoder brings some, see *Devices* below) is a *device* in the settings, page *Devices*, with a tick for each mode it is there for: *mixer* (its faders and knobs work the strips of the mixer), *player* (they work the page of Player), *controls* (they work the page of the controls), *launcher* (the launcher is shown; a grid controller's pads launch the clips in every mode). Any combination works. Its mode button (`CYCLE` on the nanoKONTROL2) goes round the ticked modes in this order and shows that view. The other way round it does not go: choosing a view on the screen (its tab, `F6`, `F7` …) leaves the device in its mode, so no control changes what it does under your fingers. So the screen and a device can show different views: the heads of Player and Controls say where each device is, *●* and its name on the device's colour when it works this view, its name and *→ controls* when it works the other one. The file also says how wide a bank of the mixer and a page of Player are: 8 columns for most devices, 16 for one with 16 faders; a device with 16 columns reaches the next page of the controls with controls 9–16. **For your own controller, write such a file:** [Describe your own controller](devices.md) goes through it step by step. Its track buttons choose the player, in the mixer the bank; its page buttons (`MARKER` on the nanoKONTROL2) turn the pages of Player and of the controls. A control picks a value up only when it reaches it (soft takeover); the knob or fader on screen flashes when it does.

**In code.** Six names reach the views and devices from your set, with or without a device. They are longer than two characters, so they never hide one of Renardo's players (`d1`, `kb` …):

```python
drums = Group(d2, d3)         # a Group gets one strip
jcmix.strips(d1, b1, drums)   # strips 1, 2, 3 of the mixer, for the view and every device that mixes
jcmix[5].bind(p1)             # strip 5; jcmix[5].unbind() and jcmix.clear() free them again
jcpar.focus(b1)               # Player shows b1; jcpar.page(2) turns to its second page
jcmix.levels(b1=-3)           # the saved mix, see below; JamCoder writes it
jcctl.page(1, knobs=["b1.lpf"], faders=["b1.atk"])  # a page of the controls
jclaunch.scene(2)             # row 2 of the launcher at the next bar; .launch(column, row), .stop(3), .stop_all()
l1 >> pluck([0, 2], amp=jckey.volume.amp())   # jckey is the keyboard
p1 >> pluck([0, 2], lpf=jcmidi.cc(16).hz(200, 8000))  # CC 16 of any device
p1 >> pluck([0, 2], room=jcmidi.cc(16, "fader", ch=2).f(0, 1))  # of the device named so, channel 2
```

What `jcmix` does not bind follows the text.

**The mix is saved with the set.** Saving writes the mixer into one line at the end of the file, so the mix goes wherever the file goes:

```python
# the mixer, saved by JamCoder: fader in dB or (dB, pan); None: fader down
jcmix.levels(b1=-3.5, drums=(-6, 0.3), p1=None, mute=["d2"])
```

Each player or group has its fader in dB, or `(dB, pan)`; `None` is the fader all the way down, `mute` names the muted players. What stands at 0 dB in the middle is left out, and a set that is mixed as written gets no line. Opening the set puts the faders there; a player that is playing from another tab is left alone until you run it from this one. Every tab has its own mix. A moved fader counts as an unsaved change, so JamCoder asks before it closes. Change a number in the line and the fader follows; running the line only checks it. The master is not saved: it belongs to the room, not to the set.

### Launcher: marks, scenes and colours

![Scenes: a heading per row, the groove playing; the clip sweep has a colour of its own](images/launcher_scenes.png)

Every player gets a column, in the order the players first appear in the text, and its blocks fill the column from the top, one per row. Write the variations of a player one below the other, each a block of its own (a blank line between them), and they lie one below the other on the pads. A pad runs its block, as `Ctrl+Enter` would, at the next bar; the pad of the variation a player plays lights up, also when you ran it in the editor, and a pad that waits for the bar blinks. A block with several players has a pad in each of their columns: a pad starts and stops only its own player's lines and lights up as that player plays, while the scene button (and `Ctrl+Enter`) runs the whole block. A block without players joins only when it is marked, in the column *code*. A block with `once(p1, now=True)` does not wait for the bar: a pad for a sound effect.

**Marks.** A mark is a comment in brackets in the block, every part optional: `# [fill orange @2]` gives a label, a colour and a fixed row. Pads take their track's colour, as the column's head, the mixer and Player do; a colour in the mark is for the odd clip that should stand out, and for that clip only (`red`, `orange`, `yellow`, `lime`, `green`, `mint`, `cyan`, `sky`, `blue`, `purple`, `magenta`, `pink`, `white`). In a block of several players a mark with only a colour and a name on a player's line (`b2 >> bass(…)  # [bassline pink]`) is for that player's pad alone; a mark on a line of its own (or with a number or a place) is the whole block's. A colour in a scene heading (`# [scene drop red]`) colours every pad of that scene and wins over the marks in it. The row is `@2`, or column and row: `@3,2`. The first colour word is the colour; for a label with a colour word in it, say the colour (`# [red herring colour=lime]`) or put the label in quotes (`# ["red" lime]`). A block put into another column (`@1,5`) belongs to that column too: its stop button stops it, and its own column stays for its strip and fader. Snippets (`Ctrl+K`, for example `scene`) write marks for you.

**Words that are not labels.** `scene`, `keep`, `strip`, `setup`, `autofold` and `-` count only as a mark's first word, `setup` and `autofold` only alone: `# [scene setup]` is a scene named *setup*, `# [setup bass]` a pad named so. Words in quotes are always label: `# ["setup"]`, `# [scene "red"]`. The editor shows how it reads a mark: its keywords in the colour of Python's keywords, the word that gives the colour in that colour, the label as a comment.

**Scenes.** A heading `# [scene chorus]` on a line of its own puts every block below it, up to the next heading, into one row: the first heading's blocks into row 1, the next into row 2, and so on, whatever their players. So you write a scene as a group of blocks. As in Ableton, launching a scene stops (at the bar) the players it has no block for; `keep` lets them play on: `# [scene drop keep h1 b1]`, or a line `# [keep h1]` under the heading. Two blocks of the same player under one heading: the lower one gets that player's pad, the upper block keeps the pads of its other players, and the scene button runs both from the top (so the lower one sounds). A player twice in one block: its pad starts the lower line. Once there are headings, the blocks above the first one (setup such as `Clock.bpm`) get no pad, unless marked with `@row`. A block with only an `after(…)` under a heading gets no pad either: it is the scene's own `after` and runs with the scene (see *after* above). The scene button's tooltip and the status line say the scene's name. Help > Examples has whole sets built this way: *Clip launcher* (three scenes, `keep`, pad names, one-shot pads) and *Showcase* (the same with two pages of controls). Seven more are named after their style: house, techno, trance, drum & bass, synthwave, lo-fi hip hop and ambient. Each has four or five scenes, from the intro to the drop, to start one after the other; all scenes use the tempo, key and chords of the one card at the top, so a change there goes through the whole set. They play Renardo's own samples and synths.

**Off the launcher, and groups.** `# [-]` in a block leaves out that block, `# [- d3 p9]` anywhere leaves out these players, `# [- begin]` … `# [- end]` everything in between. A group becomes one column and one strip when its line is marked, `drums = Group(d1, d2, d3)  # [strip]`, or when `jcmix` binds it. Its stop button and fader then act on all its players, and the blocks of its players lie in its column. Under a scene heading they share one pad: it starts and stops them together, and it is lit fully when all of them play. The strip's meter shows the players added up, as you hear them. A group without the mark changes nothing here, so one made only for a common effect leaves every player its own strip and pads.

**Track colours.** Every player has a colour, shown in the pads, the launcher's column heads, the mixer's strip names and Player. The settings (page *Colours*) give them by name, in Python, a colour and its names or patterns: `cyan = ["d[0-9]*", "drums", "hh*"]`, `sky = "lo*"` (patterns as in a shell: `*` any text, `?` one character, `[0-9]` one digit; the first rule a name matches wins). JamCoder starts with presets: drums cyan, loops sky, pads mint, leads magenta, basses purple, sound effects white; *load presets* on that page brings them back. They leave out green, yellow, orange and red, which say something in JamCoder (playing, waiting, a value, danger); players no rule names get those only when the others are taken. Players no rule names get a colour nobody has yet, in the order they come in the text, so the same set has the same colours each time. A block's colour mark is for its pad alone; the player keeps its colour. In the editor a thin line in the block's colour runs left of the code (settings, page *Editor*, *left of the code*: *block colours*).

**More than 8 columns or rows.** The launcher shows pages as wide as the device that launches (mostly 8). *Shift* with its arrow buttons turns to the next columns or rows, up to 4 pages each way: on the APC mini, *shift* with the four right buttons below the pads (printed ▲ ▼ ◀ ▶), on a Launchpad the first four round buttons at the top. The faders act on the columns shown. In code the columns count on across pages: `jcmix[9]` is column 1 of the second page.

### Devices

Three kinds of device work with JamCoder: a **fader box** (faders, knobs, a few buttons) mixes and shapes sounds, a **grid controller** (a grid of pads, sometimes with faders) launches clips, a **MIDI keyboard** plays and records notes. What follows holds for every device of its kind; models are named where they differ.

A device needs no code: in the settings (page *Devices*) you say what its MIDI input is, and JamCoder starts it when it is plugged in. Each input is *not used*, a *keyboard* (it plays the keyboard, `F9`), *MIDI* (any device: its controls only in your code, see *Knobs in your code*) or a *device* (a device file). A *device* gets a tick for each mode it is there for, any combination:

| Mode | What the device does |
| --- | --- |
| *mixer* | its faders and knobs work the strips of the mixer |
| *player* | they work the page of Player |
| *controls* | they work the page of the controls |
| *launcher* | JamCoder shows the launcher; the controls mix if *mixer* is ticked, else they do nothing |

The mode button (`CYCLE` on the nanoKONTROL2) goes round the ticked modes in this order, and JamCoder shows that view; a device starts in *player* if it has it. JamCoder suggests: nanoKONTROL2 *mixer* + *player* + *controls*, APC mini *mixer* + *launcher*, Launchpads *launcher*, keyboards *keyboard*.

**Grid controllers** (any whose device file has a launcher part): the pads, stop and scene buttons always launch, whatever the mode. The faders follow the mode: in *mixer* and *launcher* they mix (only if *mixer* is ticked); in *player* they are Player's fader row (fader 1 is the volume, as in Player); in *controls* the controls' fader row. The master fader stays the master.

On the APC mini the buttons do what is printed on them, as Akai meant them:
- *shift* with the buttons below the pads: 1 *Volume* (mode *mixer*), 2 *Pan* (the faders pan the strips), 3 *Send* (mode *controls*), 4 *Device* (mode *player*); 5 to 8 turn the pages.
- *shift* with the buttons on the right, the *soft keys*: 1 to 5 say what the buttons below the pads do, *Clip Stop* (stop the column at the bar), *Solo*, *Mute*, *Rec Arm* or *Select* (Player shows the column's player). In *Rec Arm* a button below the pads arms its column (its light is on); then a free pad in an armed column records a loop, whatever the soft key (the looper's settings), and its player gets that pad (`# [@2,3]` above its code). Press the button again to disarm. 7 is the APC's own *Note* mode: its pads become a keyboard in a scale (the APC lights the notes itself; *shift* held with 7 sets scale and octave), and the same keys go back to the clips. To play the keyboard with it, give the APC's second input (*APC mini mk2 Notes* or alike) the role *keyboard* on the settings page *Devices*; it plays together with any other keyboard. 6 is its *Drum* mode, which JamCoder does not use: it asks the APC back to clip mode at once. Pads in either mode start no clips. *Send* and *Device* work only when the APC has the modes *controls* and *player* ticked (settings, page *Devices*). 8 stops all columns at the bar.
- The buttons light: below the pads what the soft key shows (columns that play, are muted, solo, selected), on the right the rows that play. While *shift* is held, the mode and the soft key chosen.
- When you quit JamCoder, all lights go out. If Renardo is kept running, they stay on.

JamCoder knows the nanoKONTROL2, the APC mini mk2 and the Launchpad X and Mini MK3 (the Launchpads are written from Novation's documentation and not yet tried on a device). Any other device you describe in a **device file**: [Describe your own controller](devices.md) goes through it step by step, from finding the numbers to pads that light up. The file also says how many columns the device has, and the mixer, Player and the launcher make their banks and pages that wide.

**Several devices at once.** A fader box to mix, a grid controller to launch and a keyboard to play all run together. Every device that mixes moves the same strips. The status line says `midi: 2 devices` when more than one is connected. The lesson "Controllers" (Help > Tutorials) goes through it.

**One device mixes, another plays the effects.** Leave *mixer* unticked and a device does not mix. A grid controller's faders then touch no player's volume in the modes *mixer* and *launcher*; they are free for what you give them with MIDI learn (`apf[1]` to `apf[9]` on the APC mini). A fader box with only *player* and *controls* plays Player and the controls.

**Plugging in and out.** Every device may be plugged in or out while JamCoder runs; plugged in again, it carries on. The settings remember a device by its name, not by the numbers the system puts behind it, so it is found again after a restart.

**Knobs in your code.** Any device set to *MIDI* (or to *device*) can work your code. Put the cursor on a number and press `Ctrl+L`, then move a knob or press a pad: JamCoder writes the control there. In code, a control is named by the number it sends:

<!-- no-check -->
```python
l1 >> saw([0, 2, 4], lpf=jcmidi.cc(74).hz(200, 8000))   # a knob, CC 74
l1.room = jcmidi.cc(71, "fader").f(0, 1)                # only on this device
jcmidi.note(36, ch=10).press(lambda: d1.stop())         # a pad, note 36 on channel 10
jcmidi.note(37).mute(b1)                                # mutes b1, the next press unmutes it
```

Knobs and faders are read with `.f(lo, hi)`, `.i()`, `.hz()`, `.amp()`, `.pan()`, `.oct()`, `.deg()`, `.choice([...])`, `.on()`, `.on_change(function)`. A button or pad does something when pressed: `.press(function)`, `.release(function)`, `.toggle()` (every press switches it on or off), `.mute(p1)`, `.solo(p1)`, `.start(p1)` (stops it or starts it again; `bar=True`: at the next bar), `.stop(p1)`. A note is on while its pad is down; a CC button counts as pressed from the middle of its range. The device's name (part of it is enough) and `ch=` are needed only when two devices or channels send the same number. Which number a control sends shows on the settings page *Devices*, beside its input; `jcmidi.learn()` names in the log for 30 seconds what you move. The lesson "Controllers" (Help > Tutorials) goes through it. Lines you need in every set can go into the startup code (settings, page *Engine*).

**Grid controllers on real devices.** Tried on a device so far: the APC mini mk2. If you own one, or write a device file for another one, this is what to check, with the log open (`F4`):

1. The log says `connected: …` when you plug it in.
2. Each pad starts the clip at its place: top left is column 1, row 1. If pads are mirrored or shifted, the `pads` rule of its device file is wrong.
3. The buttons above or below stop their column, those on the right start their row, *shift* with a pad stops its player.
4. The pads light up in the clip's colour while it plays, flash while it waits for the bar, and go dim when it stops. If colours or blinking are wrong, its `lights` or `light()` are.
5. Faders (if any) change the volume of their column's player, the last one (`master`) of all.
6. Unplug it and plug it in again: it comes back with its lights.

Then tell us which model, which system, and what you changed.

**MIDI instruments.** `m1 >> MidiOut([0, 2, 4], channel=0)` plays a hardware synth, a drum machine or a DAW instead of a synth of Renardo's, on the same clock. Where it plays, the set says: `midi_out(amsynth=0, helm=[1, 2])` sends channel 0 to the MIDI output whose name holds "amsynth" (any case, spaces and signs left out), 1 and 2 to Helm; `midi_out("scarlett", amsynth=0)` sends the other channels to the Scarlett. Run the line again after starting a synth. A name not found is said in the log with the outputs there are; its notes fall away. Without `midi_out`, MIDI goes to *SuperCollider's own* output, as in Renardo: on Linux connect it once, e.g. `aconnect SuperCollider:0 "MySynth"` (`aconnect -o` lists the outputs). The completion after `>>` offers `MidiOut`; its notes light up in the code like any other. `channel` counts from 0, `amp` is the velocity, `Clock.midi_nudge` moves all MIDI notes in time (seconds). Fixed note numbers, for a drum machine, need the chromatic scale: `scale=Scale.chromatic, oct=3, root=0` makes degree 0 note 36. Lesson 12 shows it step by step. **Its sound back:** to give the synth's sound effects, a mixer channel and the recording, bring it in as audio and play it with `audioin` (section *Live input* above): on Linux connect the synth's outputs to SuperCollider's inputs once, in qpwgraph or with `pw-link "Helm:out_1" "SuperCollider:in_1"`; on Windows and macOS a loopback device (BlackHole, VB-Cable) is the audio input. The example *Live input* (Help > Examples) has the three lines.

**Keyboard.** `F9` shows and hides a piano, docked or in a window.

![The keyboard](images/keyboard.png)

**Docked or in a window.** The keyboard can be docked below the editor or have a window of its own: settings, page *General*, *in a window*, or View > Arrange > *Keyboard in a window*. A docked keyboard plays the letter keys while it has the focus (click it); `Escape` or its `×` closes it. A view opens above it; while no view is open, the keyboard carries the view tabs *mixer*, *player*, *controls* and *launcher* itself.

You play with the letter keys, the mouse or a MIDI keyboard. On Linux the letter keys count by where they lie, as in DAWs, not by what they type: on any layout (QWERTZ, QWERTY, AZERTY …) the middle row from the left plays the white keys, the row above the black ones. Each key's label shows what it typed once you pressed it; before that the labels are QWERTZ on a German system, else QWERTY. A key you hold shows its number as you would write it in Renardo. The numbers count in `Scale.default` from `Root.default`, as your code sets them: in C major C4 is `0`, D4 `1`, and a key between two steps lies halfway, so C#4 is `0.5`. Keys outside the scale fade, a mark on top shows the root. `Shift+F9` and `Ctrl+Shift+F9` step to the next and the previous synth, with the window open or not; the status line shows which one plays. In the lists for *synth*, *scale* and *root* a letter jumps to the entries that start with it (again: the next one). *scale* and *root* in the window choose another one; it holds until your code changes `Scale.default` or `Root.default`. `←` and `→` move the letter keys by an octave; the keys shown move along. *velocity* (1 to 127) is how hard the letter keys and the mouse play. *length* says how long a note sounds: *key* (the default) as long as you hold the key; *controls* the synth's own length, as in a pattern. With *key*, `pads`, `keys`, `saw`, `bass`, `ambi` and `viola` hold their sound until you let go and then end as they would in a pattern; `pluck`, `blip`, `piano`, `epiano` and `sinepad` die away by themselves, and letting go fades out what is left in 0.2 s; most other synths are drawn out while you hold and fade out in 0.2 s. Synths that a long note would distort (such as `bbass`, `dbass`, `squish`, or those whose attack grows with the length) play their own length instead, like `pluck`. Synths without a pitch (noise, `audioin`, `loop`) are not in the list. The keyboard's volume fader sets how loud the keyboard plays (with the curve of `.amp()`; full until it is moved). It can steer something else instead, like a knob of the nanoKONTROL2: `jckey.own_volume = False`, then `amp=jckey.volume.amp()`, `room=jckey.volume.f(0, 1)`. `jckey.volume` is CC 7, the fader of the Keystation and most keyboards; any other knob is `jckey.cc(number)`, e.g. `lpf=jckey.cc(74).hz(400, 6000)`. Until it is moved a mapping gives its middle (or its `default=`). A sustain pedal (CC 64) on a MIDI keyboard keeps let go keys sounding until it comes up. The pitch wheel bends all notes of the keyboard, sounding and new, by up to 2 semitones (`jckey.bend_range = 12` for an octave); the mod wheel adds a vibrato of up to half a semitone. Both need a moment after Renardo starts, and a recording does not keep them. The space bar starts a recording with a count-in, as does `REC` on the nanoKONTROL2 (the `record` button of a device file), which lights while it records. The recording arrives in the editor as a new player and runs in time after `Ctrl+Enter`. *grid* quantizes it: each note goes to the nearest step (*off*: as played). Missed the entry? Empty whole bars at the start and the end are left out, so a take begun a bar late needs no rest. After a take, another *grid* writes it anew in its place, and it is heard so at once if it plays; once you change its text, it stays as you made it.

**Live effects.** *fx*, the line under the keys, takes effects and parameters as code, as the looper's: `lpf=800, room=0.4`. Enter (or leaving the field) makes them sound at once on what you play, on top of the synth; a recording, *→ code* of the arpeggio and the code of a take get them in the player's call, all but what the synth does not hear and what the code sets itself (the arpeggio's `sus`, `amp`). Another synth takes out of *fx* what it does not hear, such as the parameters of the synth before; the effects stay. Without code they go: the synth plays as it is. JamCoder keeps them for the next start; while they are not code, *fx* is red and its tooltip says why. While you type in *fx* the keys write and play no notes; `Ctrl+A` chooses the whole line, `Ctrl+End` and `Ctrl+Home` go to its end and start (as in every field of JamCoder); `Escape` takes you back to the piano.

**Presets.** The box beside *synth* lists the synth's presets (see *Presets: sounds by name*): one chosen puts its values into *fx*, the others there stay; its `oct` is left out, the keys play where they are. `+` and `-` step through the synth's presets, wherever the focus is in the keyboard window (not while you type in *fx*), and on: past the last one to the next synth's first (`-`: the synth before, its last). A synth without presets is chosen alone. Each preset goes onto the *fx* from before the first, so you hear one after another, not a mix; a synth alone plays with that *fx*. Drum patterns and effects presets are left out.

**Chord → code.** Hold a chord (on a MIDI keyboard or the letter keys) and press `Enter`, or click *chord → code*: it goes into the editor. With the cursor in a note list, `p1 >> pluck([0, |`, it is written there, `(0, 2, 4)`, in the line's scale, root and `oct` (inside an open `(` its notes alone). Anywhere else it becomes a new player below the cursor's block, `k1 >> pluck([(0, 2, 4)], dur=4)`, with the keyboard's synth and *fx*; `Ctrl+Enter` plays it.

**Recording.** The space bar in the keyboard window (or the record button of your fader box, the one its device file calls `record`) records what you play, from the next bar (the status line's `●` on the one shows it as you hear it). The **metronome** (`F12`, Run > *Metronome on / off*, or its button, which you can add to the toolbar) clicks on every beat, higher on the one, until `F12` again, recording or not; while it runs a take adds no clicks of its own. *click* says what you hear meanwhile: *count-in* (the default) clicks each beat up to the take, higher on the one; *through* goes on clicking all through the take, as a metronome; *off* is silent. What you play before that is not recorded, except a first note up to half a beat early, which counts as on the one. The space bar again stops. Stopped in the first half of a bar, the take ends on the bar line before: a stop a little late adds no bar of silence, and what you struck after the line (mostly the next round's first note) is left out; a note held over the line ends on it. **bars** gives the take a length (1, 2, 4 or 8; *free*, the default, until you stop): it stops by itself after so many bars, keeps them whole (no *trim*), and with **loop** goes on at once without a gap: as in a DAW or a looper, the loop counts from the take's first bar (Renardo would count it from beat 0 of the song and start it in the middle), whichever bar it began on. Renardo would start the new player only at the next bar; until it comes in, half a second later, the keyboard itself plays the take on, so its next round starts on the one. The piano roll follows that player's count, for its playhead, ▶ and ● rec. The take goes into the editor on a line of its own after the cursor's, as a new player with a free name, in the synth and with the *fx* you played: `k1 >> keys([0, 2, (0, 4), 4], dur=[1, 1, 1/2, 3/2], amp=[0.8, 0.7, 1, 0.8])`; `Ctrl+Enter` loops it. Empty whole bars at the start and the end are left out (*trim*, on by default): start one, play the first note after a bar and a half, and the take begins with the second bar, its first half a silent `None`; a last bar half played stays whole, so the loop keeps its length. With *trim* off the take keeps every bar from where it started. Switched after a take, *trim* writes it anew, as *grid* does. *grid* puts the notes on a grid counted in beats: *off* as played (to 1/48 of a beat, the default), `1/4` on sixteenths, `1/2` eighths, `1/3` triplets, `1/1` quarters, `1/8` thirty-seconds. To tighten a take on purpose afterwards, open it in the piano roll and use *quantize*, also only part of the way. Another grid chosen after a take writes the last take anew in its place, as long as its text is as it was written; a take that plays is heard so at once.

Two switches say what follows a take, and stay as set:

- **loop** plays it at once, from the next bar, as a live looper would: play, press the space bar, and your phrase goes on by itself, from its first bar and without a gap.
- **roll** opens it in the piano roll, to fix a note or *quantize*.

**Arpeggiator.** Tick *arp* (or press `Alt+F9`, with the window open or not) and the keys you hold play one after another, in step with the clock. It works with the letter keys, the mouse and a MIDI keyboard alike.

![The keyboard with the arpeggiator on](images/keyboard_arp.png)

All notes fall on the clock's grid, the first one too: it waits for the next step (struck just after a step, it sounds at once). A row of settings shows while the arpeggiator is on:

- **The pattern.** *up*, *down*, *up-down* (the top and the bottom note only once), *random*, *played* (in the order you pressed the keys) and *chord* (all held keys together on every step), then the riffs (below).
- ***step*.** The note value: `1/4` to `1/32`, and triplets (`1/8T` …).
- ***oct*.** How many octaves it climbs through, 1 to 4.
- ***gate*.** How long each note sounds, from short to the whole step.
- ***swing*.** Moves every second step later, by up to half a step.
- ***vel*.** Each note as loud as you struck its key (*played*), or all alike (*fixed*).
- ***latch*.** The chord plays on when you let go; the next chord you hold replaces it. A sustain pedal holds the keys you let go, too.

**Riffs** are ready-made figures of 4, 8 or 16 steps. Numbers are your held keys from low to high, `'` is an octave up:

| Pattern | Steps | Good for |
| --- | --- | --- |
| *disco* | 1 1' 1 1' 2 2' 3 3' | bass in octaves that walks up the chord |
| *alberti* | 1 3 2 3 | calm accompaniment, like a piano's left hand |
| *ballad* | 1 3 1' 2' 3' 2' 1' 3 | wide broken chords, slow pieces |
| *tresillo* | 1 2 3 1 2 3 1 2 | syncopation: groups of 3, 3 and 2 |
| *pedal* | 1 2 1 3 1 1' 1 3 | a line above a note that stays |
| *zigzag* | 1 3 2 1' 3 2' 1' 3' | a climb that always takes one step back |
| *trance* | 1' 3 2 1' 3 2 1' 3 2 1' 3 2 1' 3 1 2 | fast leads: falling threes against the beat |
| *acid* | 1 1 1' 1 2 1 1' 3 1 1 1' 1 3 1' 2 1' | bass that stays on one note and leaps |

A riff plays only notes of the chord you hold. It is built on three keys. With two, the lowest key an octave up stands in for the third; a single key plays itself and its octave. With more than three, the riff plays again for the next two keys, over the same lowest one, until every key had its turn. With *oct* above 1 the whole riff plays again, an octave higher each time.

**→ code** (`Alt+Shift+F9`) puts the arpeggio you hold into the editor as a player, such as `a1 >> pluck([4, 0, 2], dur=1/4, sus=1/8, scale=Scale.major)`. The list starts where the beat is, so the player takes over from the arpeggiator at the next bar without a seam, and your keys are free for the next idea. A long list over several octaves (more than 8 steps, or 3 octaves and up) becomes Renardo's `.arp()` where that is shorter and plays exactly the same: `P[0, 7, 14].arp([0, 2, 4])` is the chord 0 2 4 in three octaves; `.rotate(4)` after it starts the list at its fifth step, where the beat is. In the menu `⋯` you can choose *only insert* instead: then the line waits for `Ctrl+Enter`. The same menu says what a recording (space bar) of the arpeggio becomes:

- *its notes*: every note on its step, as with any recording.
- *short, with repeats*: what repeats is written once, e.g. `P[0, 2, 4, 2].duplicate(4) | P[1, 3].duplicate(8)`.

A knob can move *step* and *gate*. Right-click either one (or use `⋯`), choose *learn a knob* and turn a knob on the keyboard or on any controller; JamCoder remembers it. In code the arpeggiator is `jckey.arp`: `jckey.arp.on = True`, `jckey.arp.set(pattern="up-down", rate="1/16", octaves=2)`.

**Any MIDI keyboard.** The keyboard is not made for one model: it plays from any keyboard that sends notes, from every input set to *keyboard* in the settings (two keyboards play the same piano). It understands what keyboards have in common: notes with their velocity, the sustain pedal (CC 64), the mod wheel (CC 1), the pitch wheel, *all notes off* (CC 120, 123), and every other knob or fader through `jckey.cc(number)` (`jckey.volume` is CC 7). There is nothing more to set up. Pads and buttons of a keyboard are a device of their own: a device file, or *MIDI* in the settings and `jcmidi` in your code.

## 9. Projection

![The projection window: code, a Markdown text and the camera in panels over the wallpaper](images/projection_video.png)

`F5` opens a second window for a projector or a stream. It shows the code in large letters over a wallpaper, a camera or a video, with tempo and bar. So that a slip of the finger does not close it on stage, `F5` closes it only when pressed twice within two seconds (View > Projection closes it at once).

| Key in the projection window | What it does |
| --- | --- |
| `f`, `F11`, `Shift+F5` or a double click | fullscreen |
| `m` | code / the picture alone |
| `+` `-` | larger, smaller letters |
| `Shift+F12` | the recording window |
| `Esc` | out of fullscreen, then close |

Lines with a comment that starts with `#!` stay private and do not appear in the projection.

**KDE Plasma: the projection vanishes during `Alt+Tab`.** KWin's task switcher hides every window but the one selected while it is open, the fullscreen projection on the second screen too; it comes back once you have switched. To keep it in sight: System Settings > Window Management > Task Switcher, untick *Show selected window*.

Tools > Projection settings sets the look:

![Projection settings](images/projection_settings.png)

At the top, **saved look** keeps the whole look under a name (`save…`); picking a name loads it again, `delete` forgets it. Below are five pages; the dialog shows only the fields that the choices made so far use.

- **layout:** The window can be split into areas. Each area shows code, the log, the OSC stream, a picture, a Markdown file, the camera or nothing, and next to its kind where the content comes from: a code area shows the current tab or a tab you choose (code in one tab, messages to the audience in another), a picture or Markdown area its file. A folder in a picture area is a slideshow, timed like the wallpaper's (background page). Every code area follows its tab as it is scrolled in the editor; the cursor stays in view while it is on screen. `first column` and `first row` say how much of the width and height the first part takes, in per cent (pick a value or type one, 10–90); the other parts share the rest, `even` splits evenly. They apply to every split of their direction. The camera's `fit` does the same for a camera area.
- **panels:** The panels' style (`dots` lays a dot pattern over the picture), opacity, corners, frosted-glass blur, and how pictures fill their panels: `cover` fills the whole panel, cut to its round corners, `contain` shows the whole picture with a margin. Also the opacity of the whole window (needs a compositor).
- **background:** The wallpaper. JamCoder brings six of its own: dark sandpaper with the JamCoder mark (`pressed`, `printed`, `pressed orange`, `neon`, `edge`, `wave`). `default` is `pressed` on dark themes; light themes stay plain. `pressed` and `edge` carry name and mark in a corner, behind the panels (`logo`: the corner, top right unless chosen otherwise; `logo size` in per cent of the height). `logo in front` puts the logo over everything, panels included, on any background. `own picture` takes any picture (JPEG and others need Pillow). `slideshow` shows the pictures of a folder in turn, in time with the music: a new one every few bars, fading over a number of beats (0 is a cut; fades need Pillow). Without Renardo's clock a bar counts as two seconds. A slideshow costs far less than a video: only the fade itself mixes pictures. `camera / video` puts the camera or a video behind the panels. `none` shows only the background colour. `dim` darkens the wallpaper so the code stays readable.
- **camera / video:** The webcam, or a **video file** in its place. It shows in one place only: as the wallpaper (background page) or in the first `camera` area of the layout. A video plays at its own pace, without sound, in a loop or once (then its last picture stays). For both: turn (some cameras are mounted on their side), mirror, fill the place (`cover`) or show it whole (`contain`), zoom into the middle, tint in shades of one colour, dim. Fewer pictures per second spare the computer. The camera is only on while the projection shows it. It needs OpenCV, which the install script adds; on macOS the system asks once for permission to use the camera. Decoding a video costs more than the camera: every frame of a video must be decoded at its full size, a Full HD video at 30 frames a second takes about half of one processor core for that alone. So JamCoder makes a light copy with ffmpeg in the background, at the size the video is shown in and at the pictures per second set here, and plays that once it is ready (in a 640×360 panel at 15 pictures a second: about a tenth of the cost). The copies are kept in `~/.cache/jamcoder/video`. Without ffmpeg the original plays.
- **text:** A theme of its own (empty: the editor's; any theme, also one made with Tools › Theme…), font, size (empty: as many lines as `+` `-` ask for; a number: the letters' height in pixels, for the log and the OSC stream too), *long lines* (`shrink`: a line wider than its panel makes all letters of that panel smaller; `cut`: the size stays and the line ends at the panel's edge with `…`; `fold`: the size stays and the line goes on in the next row, indented, broken after a blank or a comma; selections, the notes that light up and the cursor stay inside the panel) and colours (`syntax` as in the editor, `mono` one colour, `cycle` round the colour wheel), the notes that light up, the cursor (its line, a caret and what is selected, as in the editor; on by default), the clock. The projection follows the editor's cursor and scrolling; *follows* lets it go elsewhere for a moment: *pads* (on by default) to the block a pad or a scene starts while the editor stays where it is (settings, page *Devices*, *the editor*: *stays where it is*), *controls* to the line whose value a knob or fader moves. As soon as you move the cursor or scroll, it follows the editor again.

Changes apply at once; there is nothing to confirm.

## 10. Files, scenes and versions

- **Files:** `Ctrl+N`, `Ctrl+O`, `Ctrl+S` and `Ctrl+Shift+S` (save as) as usual, in your desktop's file dialog. Should it not come up (KDE's waits for a network folder that does not answer), `Escape` gives it up and opens a simple one instead. File > Open recent lists the last ten files; the files open when you quit open again at the next start (settings, page *General*, *reopen tabs*). JamCoder also saves automatically in the background. Quitting asks first while players are running, unless Run > Keep engine running on quit is on. After a crash, File > Restore autosave brings the text back.
- **Snapshots:** `Ctrl+Alt+S` saves the whole tab as a snapshot, without asking. File > Snapshots shows the list. `Enter` opens a snapshot as a new tab, `F2` renames it, `Del` deletes it.

  ![The list of scenes](images/scenes.png)

- **Versions of a block:** Every version of a block you ran is kept until you quit. `Alt+PgUp` brings back the older one, `Alt+PgDn` the newer one.
- **Text files:** File > New text file (`Ctrl+Shift+N`) opens one; a tab saved as `.txt` or `.md` is one too. It is plain text: no colours, no completion, and nothing runs. Use one for messages to the audience in a projection panel.
- **Header for new files:** In the settings you set a text that every new file starts with.
- **Recording:** Tools > Recording (`Shift+F12`, also in the projection) opens the recording window. *sound* records what is heard, *video* records the projection window with the sound (it opens the projection if needed). Start and stop are buttons in the window, not keys, so nothing starts or ends a recording by mistake. While it records, a red **■ stop** button with the time sits at the bottom left of the main window as well; click it to stop. Closing the window (`Shift+F12` again) leaves the recording running, and JamCoder does not quit while one runs: it asks you to stop it first and opens the window. While a video records, its picture and sound are written to a hidden folder `.parts`; when it stops they become one `.mp4`, and only that is kept. SuperCollider writes the sound itself, without any loss; with ffmpeg installed it is then kept as FLAC (or MP3, or WAV: settings, page *Samples & recording*). Video needs ffmpeg and works on Linux (also under Wayland) and Windows, not yet on macOS. To install ffmpeg: `winget install ffmpeg` (Windows), `brew install ffmpeg` (macOS), `sudo apt install ffmpeg` (Debian, Ubuntu); JamCoder finds it there even when the PATH does not have it yet. The install script says whether it found it. Set the projection's size or fullscreen before you start; the video keeps the size it started with. Files go to `JamCoder` in your music folder (`~/Music`, or `~/Musik` and the like, as your desktop names it) unless you choose another folder; the log says where each one went.
- **The recording window:** *sound* or *video*, **● rec** and **■ stop**, the time of the running recording in large red figures, and where the file goes: a *folder* (*choose…*) and a *name* (empty: date and time; a name that is taken gets `-2`). The line below shows the file it will write and, after a stop, the last one kept. Folder and format are the same settings as on the page *Samples & recording*.

![The recording window: sound, running for 12:34, into a folder under the name gig](images/record_window.png)

## 11. Playing together

![Two JamCoders in one session](images/session.png)

One person hosts a session, the others join over the network. Everyone edits the same code at the same time, and the sound comes from the host's computer.

1. The host chooses Session > Host session. The status line and the console show one line with address, port and token.
2. The others choose Session > Join session and enter that line. The host is asked for each: *let in* or *not now* (Settings > session > *ask before one joins*).
3. Session > Leave session ends taking part. The host sends someone out with Session > Remove guest.

The line holds the computer's address as a number (`192.168.178.20:57990 …`), since many networks do not know the computers' names.

Everyone sees the others' cursors, each in their own colour. A guest also sees what the host plays: the notes light up in the code, the launcher shows which clips play or wait, a line that failed is marked for everyone until it runs again, the visuals show what the host's players send and sound like, and the mixer is the host's, meters included: a fader moved by anyone moves for all. A MIDI mixer at a guest's computer moves the host's mixer too, once its fader meets the host's value (soft takeover). In the projection everyone gets an area of their own.

A guest is a remote control: writing code, running it and working the host's sound all work, also `Alt+I` and the player view's values, which the host works out. What needs a sound or files of one's own stays at the host: the keyboard, the looper, recording, the sample editor, loading `.scd` synths, importing DX7 sounds and MIDI learn say *not as guest*, and the cue is the host's. Samples and synths are not sent along: a guest plays what the host has. Previews in the browser, the piano roll and the beat editor play on the guest's own computer, if it runs Renardo, as a MIDI keyboard there does: only in the guest's headphones.

**Safety.** A guest runs Python on the host's computer, with the host's rights. Nobody joins without the token and the host's yes, and the host checks each block of a guest before it runs: imports, files, `os`, `sys`, `eval` and Python's insides (`__…`) do not run, the line is marked and the console says why. Renardo code needs none of that. This check is a hurdle against slips, not a sandbox: whoever wants to can get round it.

A session is made for one room: the sound comes from one machine. From different places, the host passes the sound on with a tool such as [SonoBus](https://sonobus.net/), and a private network such as [Tailscale](https://tailscale.com/) or WireGuard connects the machines. Every guest runs code on the host's machine: play like this only with people you trust.

## 12. Settings

![Settings](images/settings.png)

`Ctrl+,` opens the settings. Their pages:

- **General:** the theme, the *UI size*, *reopen tabs* (at the start, the files that were open when JamCoder closed; on by default), where the console and the OSC stream are, what goes *in a window* (the views, the keyboard; else they are docked, and `dock=` in code wins), and which edges hide their panels (they come up when the pointer rests at the edge; at the right, the editor's scrollbar does not count, so you can scroll without them), and which windows *stay on top* of the main window (keyboard, looper, sample editor, beat editor, piano roll, circle of fifths, recording, bounce, browser, OSC stream, views): handy on one screen, so the window you play with does not vanish behind the editor.
- **Editor:** when completion opens, *typing* (brackets in pairs, the note heights, the line at the line length, longer lines folded), *left of the code* (line numbers, the coloured line beside each block), what commenting out does, and the text every new file starts with.
- **Colours:** the tracks' colours, a colour a line (`cyan = ["d*", "drums"]`); a line that is no such rule is named below the field. The palette is shown underneath.
- **Views:** under *Player*, the order of the controls (synth below and effects above, or mixed as in code, row by row or column by column), which parameters never get one, and where *+ parameter* puts a new one in the line. Under *Pages*, for mixer, Player, controls and launcher: one page at a time or all **side by side**, and whether a device's ◀ ▶ move a page or a column (see *Pages*). The launcher always shows all its columns. Under *Launcher*, for the mouse and a device alike: what *a playing pad* does when pressed again, and whether *the editor* goes to the block a pad runs.
- **Engine:** where Renardo is (empty: found by itself; the settings open on this page when it is not found; a python works too, it is started with `-m renardo`), which `sclang` (empty: found on PATH or where SuperCollider usually installs), whether the *sc3-plugins* are installed (then Renardo also loads its synths that need them), the *startup code*, and whether Renardo keeps running when JamCoder quits. The startup code runs once Renardo is ready, each time JamCoder starts it: lines every set needs, such as `Clock.bpm = 120` or a `jcmidi` knob, can live there instead of in each file. It does not run again when JamCoder connects to a Renardo that kept running; an error in it shows in the console with its line. JamCoder starts SuperCollider itself, before Renardo, and keeps its messages in `sclang.log` next to `renardo.log`; the console shows what matters of them, such as errors, and a known problem, such as Renardo's SuperCollider classes missing or the audio device being busy, is told in a line of its own. A SuperCollider already running is used as it is. Under *synths to read* are the folders of Renardo's synths and effects (once Renardo runs) and of your own synths, each with **open**: their `.scd` files are good to learn from. What is marked `*` applies when Renardo starts again; once you change one, **restart now** saves and starts it again (the music stops).
- **Audio:** on Windows and macOS the *audio device* (empty: the system's; the list offers what SuperCollider lists, **list** asks again, and a name can be typed in) and the *audio input* (empty: the same device; set it when the input is another, such as a USB microphone next to the speakers). On Linux the *audio device* lists every pair of playback ports PipeWire has (*Scarlett 2i4 Pro AUX0/AUX1*; empty: the desktop's own device); it changes as soon as you apply it, while the music plays. The input is connected in PipeWire there, e.g. in qpwgraph. Below them the *cue output*, *cue volume* and, on Linux, the *cue device* (see *Cueing*).
- **Samples & recording:** more sample folders (add, remove), the JamCoder pack that `bounce()` fills, and where and how recordings are saved (*sound as*, and *video fps*: 15, 25 or 30).
- **Devices:** under *MIDI*, every MIDI input with what it is: *not used*, *keyboard*, *device* (a device file) or *MIDI* (its controls only in code: `jcmidi.cc(n)`, `jcmidi.note(n)`); a *device* has ticks for its modes *mixer*, *player*, *controls* and *launcher* (see *Devices*). Without *mixer* a grid controller's faders are free for MIDI learn (see *One device mixes, another plays the effects*). JamCoder starts a device itself once it is plugged in, without a line in your set. Next to an input not used yet it says what it looks like; a click there takes it. At the end of each line is what the input sent last (`cc 74 = 64`, `note 36 ch 10`), also for inputs not used: that is how you find a control's number. Where `MidiOut` players play is set in the set itself, with `midi_out(...)` (see *MIDI instruments*). *look again* finds a device plugged in later. *colours* gives devices their colours (`orange = nano, sky = apc`, see *Pages*). Under *Launcher*: how bright *a waiting clip* lights on the device (*dark*, *dim*, *medium*, *bright*; playing clips are always full).
- **Session:** your name, the port, and whether you are asked before someone joins.

![Settings, devices: the APC mini launches, the nanoKONTROL2 mixes and plays, the Keystation plays](images/settings_devices.png)

Resting the pointer on a field's name says what it does; only the colour fields explain themselves below. Console, OSC stream and auto-hide change at once, *cancel* (or `Esc`) puts them back. Everything else applies with *OK*, or with *apply*, which leaves the window open to try another setting (*cancel* then keeps what was applied); the theme builds the window again. With many MIDI inputs, the list on *Devices* scrolls after six. The menus View › Arrange and Run › Keep engine running on quit change the same settings.

**UI size** makes the whole window larger or smaller, from 90 to 200 %, on top of what the desktop scales; the window is built again. The code has its own size: `Ctrl++`, `Ctrl+-` and `Ctrl+0` change it, and JamCoder keeps it for the next start.

![Tools › Theme…: colours from a photo](images/theme_maker.png)

**Tools › Theme…** makes a theme of your own. *from* starts with a saved theme, the built-in ones or your own; *reset* goes back to it as it was saved, photo and changes gone. Choose *dark* or *light*, *normal* or *high* contrast, and up to three colours: the *accent* (knobs, focus, what is active), the *ground* that tints the backgrounds, and a *second* colour for the selection; the last two may stay *auto*. The preview shows the result at once, and a line below it says what JamCoder changed to keep everything readable ("accent made darker to stay readable"). *apply* shows the whole window in the new theme and leaves the dialog open, *save* keeps it and closes, *cancel* goes back to the theme you had. *export…* and *import…* pass a theme on as a file.

The colours can come from a picture: *photo…* takes any picture (JPEG needs Pillow), *from wallpaper* the projection's background picture. JamCoder reads the photo's mood, and *try again* offers another reading of the same photo. A colour you pick by hand stays when you try again, and so does *dark* or *light* once you click it: one photo gives a dark and a light theme. A photo with no strong colour, such as fog, gives the ground only; pick the accent yourself.

Themes of your own are JSON files in the folder `themes` of the configuration folder. On Linux that is `~/.config/jamcoder/themes`. A theme need not list its colours: a *recipe* names a mode, a contrast and one to three colours, and JamCoder makes the rest, readable whatever the colours are:

```json
{"mode": "light", "contrast": "normal", "accent": "#f0a020", "ground": "#1e1f24", "second": "#5b78b8"}
```

`mode` is `dark` or `light`, `contrast` `normal` or `high`. `accent` colours knobs, focus and what is active; `ground` (optional) tints the backgrounds; `second` (optional) colours the selection. Of a colour JamCoder takes the hue and how vivid it is, the lightness comes from the mode. *light* and *contrast* are such recipes. What lights as on a device is the same in every theme: the track colours (as the grid controllers light them), the pads, the LEDs and the level meters. Knobs take the accent, made vivid enough to light.

## 13. When something does not work

| What you see | What helps |
| --- | --- |
| The status line says "offline · no sound" | Renardo was not found, or JamCoder runs with `--offline`. See "If JamCoder does not find Renardo" in section 1. |
| No sound, but no error | Help › Check setup: is everything there? The console (`F4`) shows Renardo's messages and SuperCollider's (`sclang:`). Is the right audio device set (settings, page *Audio*; on Linux: connected in qpwgraph)? |
| Linux: "found no sound server", or SuperCollider crashes at the start | SuperCollider finds neither JACK nor PipeWire: see [the sound server](#linux-the-sound-server) below. |
| macOS: "input and output have different sample rates" | SuperCollider does not start then, e.g. with a Bluetooth headset as the input. Set both devices to the same rate in *Audio MIDI Setup*, or choose another *audio input* (settings, page *Audio*), then Run › Restart engine. |
| Notes that hang | `Ctrl+Shift+.` (panic). |
| A synth is silent, in patterns too | Renardo loses synths while starting, and a few of its synth files are broken. JamCoder checks for them after the start and loads them again (mending the broken ones where it can); what is still missing is named in the log, often for want of the sc3-plugins (section 1). |
| "agent code changed: Run > Restart engine" | JamCoder was updated (or its files changed) while Renardo kept running: Renardo still runs the old part of JamCoder that lives inside it. Run > Restart engine starts Renardo again with the new one. |
| No *midi* in the status line, a device does nothing | No MIDI device is connected. Check that the device is set on the settings' page *Devices* (and is plugged in; *look again* finds it). The views on screen work all the same. |
| Pictures or blur are missing in the projection | The library Pillow is missing: run the install script again. |
| A dialog does not fit on the screen | It is never taller than the main window and scrolls (mouse wheel, PgUp, PgDn). |

Renardo's full output is in `~/.cache/jamcoder/renardo.log`.

### Linux: the sound server

SuperCollider on Linux plays to JACK, or to PipeWire in JACK's place; it knows no other way. Help › Check setup says under *audio* what is there.

- **PipeWire** (nearly every current distribution): the package `pipewire-jack` is needed (Fedora: `pipewire-jack-audio-connection-kit`). On Ubuntu and Debian the system goes on loading the library of JACK all the same; JamCoder puts PipeWire's in front for the SuperCollider it starts. If you start SuperCollider yourself, do it with `pw-jack`, e.g. `pw-jack scide`.
- **JACK:** start it before JamCoder, e.g. with QjackCtl. JamCoder leaves it alone, also when PipeWire runs beside it.
- **PulseAudio or plain ALSA:** SuperCollider needs a JACK server on top. Without one it tries to start JACK itself, often on the wrong card (HDMI), and PulseAudio may hold the card. Start it yourself with the right card: `aplay -l` lists them, `jackd -d alsa -d hw:1` takes the second. With PulseAudio, other programs may be silent meanwhile; moving to PipeWire is easier.

In sclang.log, "jack server is not running or cannot be started" is the sign that none was found; a crash of scsynth right after it only follows from that.

### Linux: crackles and latency

Patterns are planned a quarter of a second ahead and do not suffer from a busy computer; crackles and the lag of a MIDI keyboard depend on the audio buffer. PipeWire calls its size the *quantum*: 1024 samples at 48 kHz (21 ms) is safe for code, 256 (5 ms) suits playing a keyboard, 128 (2.7 ms) needs a fast computer.

- **Look:** `pw-top` while Renardo runs. In the line *SuperCollider*, `QUANT` is the quantum and `ERR` counts dropouts; if it climbs, the quantum is too small.
- **Try:** `pw-metadata -n settings 0 clock.force-quantum 256` (until you log out; `… 0` gives the choice back).
- **Keep:** SuperCollider asks as a JACK program. A file `~/.config/pipewire/jack.conf.d/latency.conf` with `jack.properties = { node.latency = 256/48000 }`, then Run › Restart engine. On Ubuntu Studio set it in *Ubuntu Studio Audio Configuration*, whose file wins.
- **Realtime rights:** `ulimit -r` should print a number such as 95, not 0. Debian and Ubuntu: `/etc/security/limits.d/audio.conf` with `@audio - rtprio 95` and `@audio - memlock unlimited`, then `sudo usermod -aG audio $USER` and log in again; Arch: the package `realtime-privileges`.
- **Kernel:** no realtime kernel needed; `preempt=full threadirqs` on the kernel command line switches Ubuntu's kernel to low latency (Ubuntu Studio sets it in `/etc/default/grub.d/ubuntustudio.cfg`, active after `sudo update-grub` and a restart; check with `cat /proc/cmdline`).
- **Power:** on mains, `powerprofilesctl set performance`; no Bluetooth headphones for playing (100–200 ms).

`jckey.stats()` shows JamCoder's own part, from the key to SuperCollider: usually under 10 ms. The handbook explains all of this step by step (Appendix G).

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
| | `Ctrl+Shift+F10` | restart the players of before the last stop all or panic |
| | `F12` | metronome on / off (Run > *Metronome on / off*) |
| | `Ctrl+Shift+R` twice | restart the engine (Renardo and SuperCollider; the music stops) |
| Players | `F10` / `Shift+F10` | stop, start / at the bar |
| | `Ctrl+M` / `Ctrl+Shift+M` | mute / solo |
| | `Alt+Shift+Enter` | run the block into the cue (headphones) |
| | `Ctrl+Shift+H` / `Ctrl+Alt+.` | cue ↔ main / stop the cued players |
| | `Ctrl+/` (or `Ctrl+#`) | comment lines out and in |
| Writing | `Ctrl+Space` | completion |
| | `Ctrl+K` / `Ctrl+Alt+N` | snippets / new snippet from the selection |
| | `F1` / `Alt+I` | help for a word / inspect a pattern |
| | `Ctrl+D` | duplicate the block |
| | `Ctrl+F` / `Ctrl+R` (or `Ctrl+H`) / `Ctrl+G` | find / replace / next (in the find field too) |
| | `Alt+G` / `Ctrl+Shift+O` | go to a line / to a player |
| | `Ctrl+Shift+G` | find previous |
| | `Ctrl+I` / `Ctrl+Shift+I` | indent / unindent |
| | `Ctrl+Shift+↑` / `Ctrl+Shift+↓` | move lines up / down |
| | `Ctrl+Shift+K` / `Ctrl+Shift+D` | delete lines / duplicate lines |
| | `Ctrl+J` | arguments one per line / on one line |
| | `Ctrl+Backspace` / `Ctrl+Delete` | delete a word back / forward |
| | `Ctrl+Z` / `Ctrl+Shift+Z` (or `Ctrl+Y`) | undo / redo |
| | `Ctrl+X` / `Ctrl+C` / `Ctrl+V` / `Ctrl+A` | cut / copy / paste / select all |
| | `Ctrl+B` / `F3` / `Shift+F3` | set a bookmark / next / previous bookmark |
| Numbers | `Alt+↑` / `Alt+↓` | number up, down; on the synth's name: the next synth of its role (`Enter` keep, `Esc` back) |
| | `Alt+Shift+↑` / `Alt+Shift+↓` | a number in finer steps |
| | `Ctrl+Alt+H` | try synths on the player line: `↑` `↓` hear, `→` presets, `Enter` keep, `Esc` back, `Tab` this line / all |
| | `Ctrl+Shift+P` / `Ctrl+Shift+W` | preset for this line / save the line's sound as a preset |
| | `Ctrl+Shift+U` | remove the parameters the line's synth does not hear |
| | `Ctrl+Shift+B` | bounce the players of the selection or the block into a sample |
| | `Ctrl+E` | slider |
| | `Ctrl+L` | MIDI learn |
| View | `F2` | browser |
| | `F4` / `Shift+F4` | console / OSC stream |
| | `F5` / `Shift+F5` | projection (closing: press twice) / its fullscreen |
| | `F6` / `F7` / `Shift+F7` / `F8` / `Ctrl+F8` | mixer / player / controls / launcher / sequence (again: fold / unfold); `Shift+F6` the next |
| | `Ctrl+Shift+F8` | play / pause the sequence (`after`) |
| | `Ctrl+Alt+M` / `Ctrl+Alt+P` / `Ctrl+Alt+C` / `Ctrl+Alt+G` / `Ctrl+Alt+A` | the same: **m**ixer / **p**layer / **c**ontrols / launcher **g**rid / **a**rrangement (sequence) |
| | `Ctrl+Alt+V` | fold or unfold the view shown |
| | `Ctrl+Alt+U` | visuals on or off: what the players play, at the code |
| | `Ctrl+Alt+B` / `Ctrl+Alt+K` / `Ctrl+Alt+J` | browser / keyboard / console, as `F2` / `F9` / `F4` |
| | `Ctrl++` / `Ctrl+-` / `Ctrl+0` | larger / smaller / reset code font (kept) |
| | `F9` | keyboard (show / hide) |
| | `Shift+F8` / `Ctrl+Alt+W` | sample editor (**w**aveform) for the `loop(…)` line at the cursor (elsewhere: a file) |
| | `Ctrl+Alt+E` | the editor for the player at the cursor: beat editor for `play("…")`, piano roll for notes, sample editor for `loop(…)` |
| | `Ctrl+Alt+D` / `Ctrl+Alt+I` | beat editor / piano roll |
| | `Ctrl+Alt+F` (or `Ctrl+Alt+Q`) | circle of **f**ifths (in it: `←` `→` a fifth, `R` relative, `P` parallel, `Space` hear, `1`–`7` chords, `Enter` or `Ctrl+Enter` apply) |
| | `F11` | the window over the whole screen |
| | `Shift+F9` / `Ctrl+Shift+F9` | next / previous synth for the keyboard |
| | `Alt+F9` / `Alt+Shift+F9` (Tools > Keyboard options) | arpeggiator on / off · the arpeggio as a player |
| | `Ctrl+P` | all commands |
| | `Ctrl+Tab` / `Ctrl+Shift+Tab` (or `Ctrl+PgDn` / `Ctrl+PgUp`) | next / previous tab |
| | `Ctrl+Shift+A` | all tabs, as a list |
| | `Ctrl+1` … `Ctrl+9` | tab 1 to 8, `Ctrl+9` the last |
| Files | `Ctrl+N` / `Ctrl+O` / `Ctrl+S` | new / open / save |
| | `Ctrl+Shift+N` | new text file |
| | `Ctrl+Shift+S` | save as |
| | `Ctrl+Alt+S` | save a snapshot |
| | `Alt+PgUp` / `Alt+PgDn` | older / newer version of the block |
| | `Shift+F12` | recording window (open / close) |
| | `Shift+F11` | looper; while it is open: record, throw away (waiting), stop (recording) |
| | `Ctrl+Alt+R` / `Ctrl+Alt+O` | as `Shift+F12` / `Shift+F11`: **r**ecording, l**o**oper |
| | `Ctrl+W` | close the tab |
| | `Ctrl+,` | settings |
| | `Ctrl+Q` | quit |
| In the editors | `Ctrl+Enter` | apply: beat editor, piano roll, sample editor, circle of fifths |
| | `Ctrl+Space` | hear it, again: stop (beat editor, piano roll, sample editor) |
| | `Ctrl+Z` / `Ctrl+Shift+Z` (or `Ctrl+Y`) | undo / redo in the editor |
| | `Esc` | in a field: back to the grid; changes not applied: a second `Esc` discards them; else it closes the window (every tool window) |
| Everywhere | `Ctrl+.`, the F keys, `Ctrl+S`, `Ctrl+P` … | the keys that are not about the text at the cursor work in every window, also in the console, keyboard and tool windows; with Caps Lock on, a key does what it does without |

## Licence

© 2026 Sebastian Stetter. This text and its pictures are licensed under [Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)](https://creativecommons.org/licenses/by-sa/4.0/) ([licence text](LICENSE-CC-BY-SA-4.0.txt)). The code examples are also released under [CC0](https://creativecommons.org/publicdomain/zero/1.0/): use them without any conditions.
