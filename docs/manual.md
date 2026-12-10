# JamCoder – User Manual

JamCoder is an editor for live coding with [Renardo](https://renardo.org/). You write code, start it with one key and see in the text what is sounding. This manual walks through the main moves. Every key is also in the menus; `Ctrl+P` opens the list of all commands, Help > Keys the list of all keys.

The pictures show offline mode. `scripts/headless.sh .venv/bin/python scripts/manual_shots.py` takes them again.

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

**If JamCoder does not find Renardo.** JamCoder looks for the program `renardo` on the PATH and in the folders where pipx, pip and uv usually put it. If it is somewhere else, or was installed only after the terminal was opened, enter its full path under Settings > Renardo path and choose Engine > Start. To find it, type `where renardo` (Windows) or `which renardo` (macOS, Linux) in a new terminal. If that finds nothing on Windows, `dir /s /b %USERPROFILE%\renardo.exe` searches all your folders (it takes a while). Usual places:

| System, installed with | Renardo is in |
| --- | --- |
| Windows, pipx | `C:\Users\<you>\.local\bin\renardo.exe` |
| Windows, pip | `C:\Users\<you>\AppData\Local\Programs\Python\Python313\Scripts\renardo.exe` |
| Windows, pip --user | `C:\Users\<you>\AppData\Roaming\Python\Python313\Scripts\renardo.exe` |
| macOS, Linux | `~/.local/bin/renardo` |

On Windows, pipx adds its folder to the PATH only for windows opened after `pipx ensurepath`; logging out and in again helps too.

To update, unpack the new version over the folder and run the script again. `python3 scripts/install.py --remove` takes the start menu entry out again; `--check` only looks and changes nothing.

| Command | What it does |
| --- | --- |
| `jamcoder` | starts JamCoder and Renardo |
| `jamcoder my_set.py` | opens a file right away |
| `jamcoder --offline` | without Renardo and without sound, for trying things out and writing |
| `jamcoder --theme retro --projection` | picks a theme and opens the projection window |

On start JamCoder looks for a Renardo still running from the last session and connects to it again. If there is none, it starts Renardo itself. The state is at the bottom right of the status line.

## 2. The window

![The main window](images/window.png)

- **At the top** are the menus and the tabs with the open files.
- **Left of the text** is the player strip: channel number, state and the switches `S`, `M`, `B` for each player (section 4).
- **In the middle** is the editor. What is sounding is highlighted in the text.
- **At the right or the bottom** is the console with Renardo's messages (`F4`, with a `clear` button) and, if you want it, the OSC stream (`Shift+F4`).
- **Below**, when it is shown, is the controller: the nanoKONTROL2 mirrored on screen (section 8). It appears by itself when the device is connected; `F6` shows it without one.
- **At the very bottom** is the status line: the last message, CPU and RAM, MIDI, tempo, bar, the `panic` switch and the state of the connection.

View > Arrange sets where the console, the OSC stream and the controller sit: at the bottom, at the right or in a window of their own.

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

While a player runs, the step that is sounding lights up in the text. That shows where the music is, even in long patterns.

New to Renardo? The [tutorial](tutorial.md) explains the ideas, from players and patterns to a jam with others. Help > Tutorials leads in seven short lessons from the first sound to the keyboard. Help > Examples has finished pieces, Help > Cheat sheet an overview. Help > JamCoder on GitHub opens the project's page in your browser: new versions, the source and a place for questions.

## 4. Controlling players

Every line that starts a player gets three switches at the left:

| Switch | Key | What it does |
| --- | --- | --- |
| `S` | `F8` | stop or start the player |
| `M` | `Ctrl+M` | mute and unmute |
| `B` | `Shift+F8` | stop or start at the next bar |
| – | `Ctrl+Shift+M` | solo |

The dot in front shows whether the player runs. The number is its channel on the controller.

`Ctrl+/` comments the lines out or back in. Players of these lines stop when you do. To work on the text only, turn that off with Settings > "Commenting out stops players".

## 5. Help while writing

![Completion](images/completion.png)

- **Completion:** The list opens by itself at the first letter you type (Settings: after 1–3 letters, or off). `Ctrl+Space` opens it any time, a blank closes it. It knows synths, parameters, effects, scales and free player names. `Tab` or `Enter` takes an entry, `Esc` closes the list.
- **Help for a word:** `F1` explains the word under the cursor. Resting the mouse on it does the same.
- **Inspect a pattern:** `Alt+I` shows the first values of a pattern without playing anything.
- **Snippets:** `Ctrl+K` inserts building blocks. `Tab` jumps through their gaps. Code > Snippets > New snippet makes your own.
- **Banner:** Code > Insert banner puts a large heading into a comment, to structure long sets.
- **Find and replace:** `Ctrl+F` and `Ctrl+H`, on with `Ctrl+G`. `Alt+G` goes to a line.
- **Bookmarks:** `Ctrl+B` sets or removes one, `F7` jumps to the next.
- **Duplicate a block:** `Ctrl+D`. Indent selected lines with `Tab` or `Ctrl+I`, back with `Shift+Tab` or `Ctrl+Shift+I`.

The status line warns when something is wrong, for example an unknown synth.

## 6. Changing numbers live

![A slider at a number](images/slider.png)

- **In steps:** Put the cursor on a number and press `Alt+↑` or `Alt+↓`. If the player runs, you hear the change at once.
- **Slider:** `Ctrl+E` opens a slider at a parameter such as `lpf=800`. Drag it with the mouse or use the arrow keys.
- **MIDI learn:** Press `Ctrl+L`, then move a knob or fader on the controller. That control replaces the number in the code.

## 7. Browser for samples, synths, effects, scales

![The sample browser](images/browser.png)

`F2` opens the browser at the tab it showed last: samples, synths, effects or scales. The Tools menu opens each one directly. In the browser you can listen first (`play` or the space bar) and insert the choice at the cursor (`insert`). The star marks favourites.

## 8. Controller and keyboard

![The controller below the editor](images/controller.png)

**nanoKONTROL2.** With the device connected, the controller appears at the bottom of the window. Without one, `F6` shows it and you work it with the mouse. In mixer mode every player has a channel with volume, pan and the buttons S, M, R. In parameter mode there are freely assignable controls on several pages. The MIDI port is chosen in the settings. Lesson 6 of the tutorials shows the setup in code.

**Keyboard.** `F9` opens a piano.

![The keyboard](images/keyboard.png)

You play with the letter keys, the mouse or a MIDI keyboard. A key you hold shows its number as you would write it in Renardo. The numbers count in `Scale.default` from `Root.default`, as your code sets them: in C major C4 is `0`, D4 `1`, and a key between two steps lies halfway, so C#4 is `0.5`. Keys outside the scale fade, a mark on top shows the root. *scale* and *root* in the window choose another one; it holds until your code changes `Scale.default` or `Root.default`. `←` and `→` move the letter keys by an octave; the keys shown move along. *length* says how long a note sounds: *key* (the default) as long as you hold the key, then it fades out in 0.2 s; *fixed* the synth's own length, as in a pattern. The space bar starts a recording with a count-in. The recording arrives in the editor as a new player and runs in time after `Ctrl+Enter`.

**Plugging in and out.** Both devices may be plugged in while JamCoder runs. A MIDI keyboard chosen in the settings starts playing (with `pluck`) a moment after it is plugged in; pulled out and plugged in again, it carries on. The controller is found as soon as your code has created it. The settings remember a device by its name, not by the numbers the system puts behind it, so it is found again after a restart.

## 9. Projection

![The projection window](images/projection.png)

`F5` opens a second window for a projector or a stream. It shows the code in large letters and, if you want, visuals, tempo and bar.

| Key in the projection window | What it does |
| --- | --- |
| `f` or `F11` | fullscreen |
| `m` | next mode |
| `+` `-` | larger, smaller letters |

Lines with a comment that starts with `#!` stay private and do not appear in the projection.

Settings > Projection settings sets the look:

![Projection settings](images/projection_settings.png)

- **layout:** The window can be split into areas. Each area shows code, the log, the OSC stream, a picture, a Markdown file, the camera or nothing. A code area shows the current tab or a tab you choose next to it: code in one tab, messages to the audience in another. Every code area follows its tab as it is scrolled in the editor; the cursor stays in view while it is on screen.
- **text:** Font, size and colours.
- **background:** Background picture, dimming and the look of the panels. The style `dots` lays a dot pattern over the picture.
- **visuals:** What moves. `spectrum`, `scope` and `meter` show the sound, `rings` and `flow` the notes played.
- **camera:** A webcam, either as the wallpaper behind the panels or in the `camera` areas of the layout, never both. Turn it (some cameras are mounted on their side), mirror it, let it fill its place (`cover`) or show it whole (`contain`), zoom into the middle, tint it in shades of one colour and dim it so the code stays readable. Fewer pictures per second spare the computer. The camera is only on while the projection shows it. It needs OpenCV, which the install script adds; on macOS the system asks once for permission to use the camera.

Changes apply at once. **Saved looks** at the bottom keep the whole look under a name (`save…`); picking a name loads it again, `delete` forgets it.

## 10. Files, scenes and versions

- **Files:** `Ctrl+N`, `Ctrl+O`, `Ctrl+S` and `Ctrl+Shift+S` (save as) as usual. File > Open recent lists the last ten files. JamCoder also saves automatically in the background. Quitting asks first while players are running, unless Engine > Keep running on quit is on. After a crash, File > Restore autosave brings the text back.
- **Scenes:** `Ctrl+Alt+S` saves the whole tab as a snapshot, without asking. File > Scenes shows the list. `Enter` opens a scene as a new tab, `F2` renames it, `Del` deletes it.

  ![The list of scenes](images/scenes.png)

- **Versions of a block:** Every version of a block you ran is kept until you quit. `Alt+PgUp` brings back the older one, `Alt+PgDn` the newer one.
- **Text files:** File > New text file (`Ctrl+Shift+N`) opens one; a tab saved as `.txt` or `.md` is one too. It is plain text: no colours, no completion, and nothing runs. Use one for messages to the audience in a projection panel.
- **Header for new files:** In the settings you set a text that every new file starts with.
- **Recording:** File > Record sound (`F12`) records what is heard, File > Record video (`Shift+F12`) records the projection window with the sound (it opens the projection if needed). While it records, a red **■ stop** button with the time sits at the bottom left of the main window; click it, or press the same key again (in the main window or the projection), to stop. While a video records, its picture and sound are written to a hidden folder `.parts`; when it stops they become one `.mp4`, and only that is kept. SuperCollider writes the sound itself, without any loss; with ffmpeg installed it is then kept as FLAC (or MP3, or WAV: Settings > recording). Video needs ffmpeg and works on Linux (also under Wayland) and Windows, not yet on macOS. Set the projection's size or fullscreen before you start; the video keeps the size it started with. Files go to `~/Music/JamCoder` unless you choose another folder; the log says where each one went.

## 11. Playing together

![Two JamCoders in one session](images/session.png)

Several people write in the same text, and the sound comes from the host's machine. This needs the extra `collab`; the install script takes care of it.

1. The host chooses Session > Host session. The status line and the console show one line with address, port and token.
2. The others choose Session > Join session and enter that line.
3. Session > Leave session ends taking part.

Everyone sees the cursors of the others. In the projection everyone gets an area of their own. Without a token anyone in the network can join and run code, which is why the token is on in the settings.

## 12. Settings

![Settings](images/settings.png)

`Ctrl+,` opens the settings: name and port for sessions, theme, place of the console, how the editor behaves and the options for Renardo (path, arguments, SuperCollider, more sample folders, MIDI ports). The Settings menu also has the themes and the projection.

Themes of your own are JSON files in the folder `themes` of the configuration folder. On Linux that is `~/.config/jamcoder/themes`.

## 13. When something does not work

| What you see | What helps |
| --- | --- |
| The status line says "offline · no sound" | Renardo was not found, or JamCoder runs with `--offline`. See "If JamCoder does not find Renardo" in section 1. |
| No sound, but no error | Is SuperCollider running? The console (`F4`) shows Renardo's messages. |
| Notes that hang | `Ctrl+Shift+.` (panic). |
| A synth is silent, in patterns too | Renardo loses synths while starting, and a few of its synth files are broken. JamCoder checks for them after the start and loads them again (mending the broken ones where it can); what is still missing is named in the log, often for want of the sc3-plugins (section 1). |
| "midi off" | No MIDI device found. Check the port in the settings. The on-screen controller works all the same. |
| Pictures or blur are missing in the projection | The extra `images` (Pillow) is not installed. |
| A dialog does not fit on the screen | It is never taller than the main window and scrolls (mouse wheel, PgUp, PgDn). |

Renardo's full output is in `~/.cache/jamcoder/renardo.log`.

## 14. Keys at a glance

| Area | Key | What it does |
| --- | --- | --- |
| Playing | `Ctrl+Enter` | run the block |
| | `Alt+Enter` | run the line |
| | `Ctrl+Alt+Enter` | run the block at the next bar |
| | `Ctrl+↓` / `Ctrl+↑` | next / previous block |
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
| | `Ctrl+B` / `F7` | set a bookmark / next bookmark |
| Numbers | `Alt+↑` / `Alt+↓` | number up, down |
| | `Ctrl+E` | slider |
| | `Ctrl+L` | MIDI learn |
| View | `F2` | browser |
| | `F4` / `Shift+F4` | console / OSC stream |
| | `F5` | projection |
| | `F6` | controller |
| | `F9` | keyboard |
| | `Ctrl+P` | all commands |
| | `Ctrl+PgDn` / `Ctrl+PgUp` | next / previous tab |
| Files | `Ctrl+N` / `Ctrl+O` / `Ctrl+S` | new / open / save |
| | `Ctrl+Shift+N` | new text file |
| | `Ctrl+Shift+S` | save as |
| | `Ctrl+Alt+S` | save a scene |
| | `Alt+PgUp` / `Alt+PgDn` | older / newer version of the block |
| | `F12` / `Shift+F12` | record sound / video |
| | `Ctrl+,` | settings |

## Licence

© 2026 Sebastian Stetter. This text and its pictures are licensed under [Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)](https://creativecommons.org/licenses/by-sa/4.0/) ([licence text](LICENSE-CC-BY-SA-4.0.txt)). The code examples are also released under [CC0](https://creativecommons.org/publicdomain/zero/1.0/): use them without any conditions.
