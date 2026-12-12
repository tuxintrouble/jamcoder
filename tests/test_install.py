import importlib.util
import shutil
from pathlib import Path, PurePosixPath, PureWindowsPath

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
SCRIPT = SCRIPTS / "install.py"


def load():
    spec = importlib.util.spec_from_file_location("install", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_venvs_python_per_system():
    module = load()
    project = PurePosixPath("/home/x/jam")
    assert str(module.venv_python(project, "linux")) == "/home/x/jam/.venv/bin/python"
    assert str(module.venv_python(project, "macos", windowed=True)).endswith("bin/python")
    windows = PureWindowsPath("C:/jam")
    assert str(module.venv_python(windows, "windows")) == r"C:\jam\.venv\Scripts\python.exe"
    assert module.venv_python(windows, "windows", windowed=True).name == "pythonw.exe"


def test_pip_installs_the_checkout_with_its_extras():
    module = load()
    python, project = Path("/p/.venv/bin/python"), Path("/p")
    command = module.pip_command(python, project, ("collab", "images"))
    assert command == [str(python), "-m", "pip", "install", "--editable", "/p[collab,images]"]
    assert module.pip_command(python, project, ())[-1] == "/p"
    # the extras the script asks for exist in pyproject.toml
    text = (SCRIPT.parent.parent / "pyproject.toml").read_text()
    assert all(f"\n{extra} = [" in text for extra in module.EXTRAS)


def test_starters_for_windows_and_macos():
    module = load()
    path, text = module.starter(
        "windows", PureWindowsPath("C:/my jam"), PureWindowsPath("C:/Users/x"), "C:/Users/x/Roam"
    )
    assert path == PureWindowsPath(
        "C:/Users/x/Roam/Microsoft/Windows/Start Menu/Programs/JamCoder.lnk"
    )  # the start menu shows shortcuts, not .cmd files
    assert "CreateShortcut('C:\\Users\\x\\Roam\\Microsoft" in text
    assert r"$s.TargetPath = 'C:\my jam\.venv\Scripts\pythonw.exe'" in text
    assert "$s.Arguments = '-m jamcoder'" in text and "icon.ico" in text
    _, quoted = module.starter("windows", PureWindowsPath("C:/Bob's jam"), PureWindowsPath("C:/U"))
    assert "'C:\\Bob''s jam\\.venv" in quoted  # a quote in a path is doubled
    path, _ = module.starter("windows", PureWindowsPath("C:/j"), PureWindowsPath("C:/Users/x"))
    assert "AppData" in path.parts and "Roaming" in path.parts  # without APPDATA
    path, text = module.starter(
        "macos", PurePosixPath("/Users/x/my jam"), PurePosixPath("/Users/x")
    )
    assert str(path) == "/Users/x/Applications/JamCoder.command"
    assert text.startswith("#!/bin/sh\n") and 'cd "/Users/x/my jam"' in text
    assert 'exec "/Users/x/my jam/.venv/bin/python" -m jamcoder "$@"' in text
    assert module.starter("linux", PurePosixPath("/p"), PurePosixPath("/h")) is None


def test_what_stops_the_installation_and_what_only_the_sound():
    module = load()
    assert module.problems((3, 12), True, True, "linux") == []
    found = module.problems((3, 9), False, False, "linux")
    assert "too old" in found[0] and "3.11" in found[0]
    assert "python3-tk" in found[1] and "venv" in found[2]
    assert "tcl/tk" in module.problems((3, 12), False, True, "windows")[0]
    assert module.advice("/usr/bin/renardo", "/usr/bin/sclang") == []
    lines = module.advice(None, None)
    assert "https://renardo.org" in lines[0] and "engine > Renardo" in lines[1]
    assert "sclang" in lines[2] and "--offline" in lines[3]
    without = module.advice("/r", "/s", None, "windows")  # sound, but nothing to record with
    assert len(without) == 1 and "winget install ffmpeg" in without[0]
    assert "--offline" not in without[0]
    assert module.find_ffmpeg("linux") in (None, shutil.which("ffmpeg"))


def test_ffmpeg_is_found_where_windows_and_macos_put_it(tmp_path):
    from pathlib import Path

    from jamcoder import programs

    local = tmp_path / "Local"
    winget = local / "Microsoft" / "WinGet" / "Packages" / "Gyan.FFmpeg_x" / "ffmpeg-8.0" / "bin"
    winget.mkdir(parents=True)
    (winget / "ffmpeg.exe").write_text("")
    environ = {"LOCALAPPDATA": str(local), "ProgramData": str(tmp_path / "PD")}
    places = programs.ffmpeg_places(tmp_path, "windows", environ)
    assert places[0] == local / "Microsoft" / "WinGet" / "Links" / "ffmpeg.exe"
    assert winget / "ffmpeg.exe" in places
    assert tmp_path / "scoop" / "shims" / "ffmpeg.exe" in places
    assert tmp_path / "PD" / "chocolatey" / "bin" / "ffmpeg.exe" in places
    assert Path("/opt/homebrew/bin/ffmpeg") in programs.ffmpeg_places(tmp_path, "macos", {})
    assert programs.beside(r"C:\f\bin\ffmpeg.exe", "ffprobe").endswith("ffprobe.exe")
    assert programs.beside("/usr/bin/ffmpeg", "ffprobe") == "/usr/bin/ffprobe"


def test_the_zip_holds_program_installer_starters_and_manual(tmp_path):
    import zipfile

    spec = importlib.util.spec_from_file_location("make_release", SCRIPTS / "make_release.py")
    release = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(release)
    root = SCRIPTS.parent
    target = tmp_path / f"jamcoder-{release.version(root)}.zip"
    names = release.pack(root, target)
    folder = target.stem
    for name in (
        "INSTALL.txt",
        "install.sh",
        "install.command",
        "install.bat",
        "pyproject.toml",
        "LICENSE",
        "scripts/install.py",
        "scripts/install_desktop.py",
        "src/jamcoder/__main__.py",
        "src/jamcoder_agent/protocol.py",
        "src/jamcoder/themes/dark.json",
        "docs/manual.md",
        "docs/images/window.png",
    ):
        assert f"{folder}/{name}" in names, name
    assert all(name.startswith(folder + "/") for name in names)
    assert not [name for name in names if "__pycache__" in name or "/tests/" in name]
    assert f"{folder}/docs/images/grid.png" not in names  # only what the manual shows (book only)
    assert not [name for name in names if name.endswith(".pdf")]  # downloads of their own
    assert f"{folder}/README.md" not in names  # German and for developers: INSTALL.txt is the entry
    with zipfile.ZipFile(target) as archive:
        rights = lambda name: archive.getinfo(f"{folder}/{name}").external_attr >> 16 & 0o777  # noqa: E731
        assert rights("install.sh") == 0o755 and rights("install.command") == 0o755
        assert rights("install.bat") == 0o644
        assert b"\r\n" in archive.read(f"{folder}/install.bat")  # cmd wants its line ends
        notes = archive.read(f"{folder}/INSTALL.txt").decode()
        project = archive.read(f"{folder}/pyproject.toml").decode()
    assert "README" not in project and 'name = "jamcoder"' in project
    assert "https://renardo.org" in notes


def test_the_installer_looks_where_jamcoder_looks(tmp_path, monkeypatch):
    module = load()
    monkeypatch.setattr("shutil.which", lambda name: None)
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    starter = tmp_path / ".local" / "share" / "pipx" / "venvs" / "renardo" / "bin" / "renardo"
    starter.parent.mkdir(parents=True)
    starter.write_text("")
    assert module.find_renardo("linux") == str(starter)
