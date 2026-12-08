import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "install_desktop.py"


def load():
    spec = importlib.util.spec_from_file_location("install_desktop", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_desktop_entry_points_into_the_checkout(tmp_path, monkeypatch):
    module = load()
    project = tmp_path / "my jam"
    lines = module.entry(project).split("\n")
    assert lines[0] == "[Desktop Entry]" and "Name=JamCoder" in lines
    assert f'Exec="{project}/.venv/bin/python" -m jamcoder %F' in lines  # blanks survive
    assert f"Icon={project}/src/jamcoder/assets/icon_256.png" in lines
    assert "StartupWMClass=JamCoder" in lines
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    assert module.target_dir() == tmp_path / "data" / "applications"
    assert (module.PROJECT / "src" / "jamcoder" / "assets" / "icon_256.png").exists()


def test_the_command_is_linked_but_nothing_else_is_replaced(tmp_path):
    module = load()
    link = tmp_path / "bin" / "jamcoder"
    assert module.link_command(tmp_path / "proj", link).startswith("linked")
    assert link.readlink() == tmp_path / "proj" / ".venv" / "bin" / "jamcoder"
    module.link_command(tmp_path / "other", link)  # an old link is renewed
    assert link.readlink() == tmp_path / "other" / ".venv" / "bin" / "jamcoder"
    link.unlink()
    link.write_text("my own script")
    assert module.link_command(tmp_path / "proj", link).startswith("left")
    assert link.read_text() == "my own script"
