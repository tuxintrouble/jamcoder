from pathlib import Path

from jamcoder import paths


def test_xdg_variables_win_and_home_is_the_fallback(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    assert paths.user_dir("config") == tmp_path / "cfg" / "jamcoder"
    for name in ("XDG_STATE_HOME", "XDG_CACHE_HOME"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    assert paths.user_dir("state") == Path(tmp_path, ".local", "state", "jamcoder")
    assert paths.user_dir("cache") == Path(tmp_path, ".cache", "jamcoder")


def test_the_folder_of_the_old_name_moves_along(tmp_path, monkeypatch):
    from jamcoder import paths

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    (tmp_path / "renardo-ide").mkdir()
    (tmp_path / "renardo-ide" / "settings.json").write_text("{}")
    folder = paths.user_dir("config")
    assert folder == tmp_path / "jamcoder" and (folder / "settings.json").exists()
    assert not (tmp_path / "renardo-ide").exists()
    (tmp_path / "renardo-ide").mkdir()  # both there: the new one counts
    assert paths.user_dir("config") == tmp_path / "jamcoder"
