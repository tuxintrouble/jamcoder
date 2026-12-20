# Install JamCoder

## One command

One command installs JamCoder with everything around it: [uv](https://docs.astral.sh/uv/) (it brings its own Python), Renardo 0.9.13, JamCoder itself, SuperCollider where it can, then it checks the rest (Renardo's SuperCollider classes, the samples, MIDI, sc3-plugins) and adds JamCoder to your start menu.

Windows, in PowerShell:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/tuxintrouble/jamcoder/main/packaging/get-jamcoder.ps1 | iex"
```

macOS and Linux, in a terminal:

```bash
curl -LsSf https://raw.githubusercontent.com/tuxintrouble/jamcoder/main/packaging/get-jamcoder.sh | sh
```

Nothing needs administrator rights, except SuperCollider: on Windows `winget` asks once; on Linux the script asks whether to install it with `sudo` (`apt install supercollider sc3-plugins-server`, Arch: `pacman -S supercollider sc3-plugins`; on other systems use your package manager first). With PipeWire it also asks for `pipewire-jack`, through which SuperCollider plays. On macOS SuperCollider comes with [Homebrew](https://brew.sh/) if you have it. What is there already stays: a Renardo or SuperCollider you installed before, Renardo's classes, the samples.

## Update and remove

Run the same command again to update JamCoder; Renardo and SuperCollider stay as they are. `jamcoder --uninstall` takes out the start menu entry and JamCoder, and asks before it removes a Renardo the script installed. `jamcoder --uninstall --all` also offers, one by one and with their size, JamCoder's settings, Renardo's settings with its samples, Renardo's SuperCollider classes and the sc3-plugins JamCoder unpacked. Your sets and the JamCoder sample pack in your music folder always stay, and so does SuperCollider (`winget uninstall SuperCollider.SuperCollider`, `brew uninstall --cask supercollider`). You can read the scripts first: [get-jamcoder.ps1](../packaging/get-jamcoder.ps1), [get-jamcoder.sh](../packaging/get-jamcoder.sh).

Later, Help › Check setup (or `jamcoder --setup` in a terminal) shows the same list and puts right what is missing.

## Linux: the sound server

SuperCollider on Linux plays to JACK, or to PipeWire, which takes JACK's place. Nearly every current distribution comes with PipeWire: there you only need the package `pipewire-jack` (Fedora: `pipewire-jack-audio-connection-kit`), and JamCoder sees to it that SuperCollider finds it. With JACK itself, or PulseAudio or plain ALSA below it, start JACK before JamCoder. Help › Check setup says under *audio* what it found; more in the [manual](manual.md#linux-the-sound-server) (section 13).

## From PyPI

JamCoder is a Python package too: `uv tool install jamcoder` or `pipx install jamcoder` (with extras: `"jamcoder[collab,images,camera,banners]"` for sessions, pictures, the camera in the projection and more banner fonts). Renardo and SuperCollider you install yourself then; `jamcoder --setup` checks the rest and `jamcoder --install-starter` adds the start menu entry. The one-command install takes JamCoder from PyPI as well.

## From the zip file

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

## The newest version, straight from git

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

On Linux, crackles or a MIDI keyboard that answers late usually come from the audio buffer: see "Linux: crackles and latency" in the [manual](manual.md) (section 13).

JamCoder is developed on Linux and runs on Windows. macOS has not been tried yet: reports are welcome.
