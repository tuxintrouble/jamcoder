"""Finding Renardo (no process is started here)."""

from jamcoder.backends.renardo.places import find_renardo, renardo_places


def test_renardo_is_found_off_the_path_on_linux_and_macos(tmp_path):
    places = renardo_places(tmp_path, False, {})
    assert places[0] == tmp_path / ".local" / "bin" / "renardo"
    assert tmp_path / ".local/share/pipx/venvs/renardo/bin/renardo" in places
    mac = tmp_path / "Library" / "Python" / "3.12" / "bin"
    mac.mkdir(parents=True)
    assert mac / "renardo" in renardo_places(tmp_path, False, {})
    assert renardo_places(tmp_path, False, {"PIPX_BIN_DIR": "/x"})[0].as_posix() == "/x/renardo"


def test_renardo_is_found_where_windows_pythons_put_it(tmp_path):
    local, roaming = tmp_path / "Local", tmp_path / "Roaming"
    user = roaming / "Python" / "Python313" / "Scripts"
    org = local / "Programs" / "Python" / "Python312" / "Scripts"
    store = (
        local
        / "Packages"
        / "PythonSoftwareFoundation.Python.3.13_qbz5n2kfra8p0"
        / "LocalCache"
        / "local-packages"
        / "Python313"
        / "Scripts"
    )
    manager = local / "Python" / "pythoncore-3.15-64" / "Scripts"  # py install
    for folder in (user, org, store, manager):
        folder.mkdir(parents=True)
    environ = {"APPDATA": str(roaming), "LOCALAPPDATA": str(local)}
    places = renardo_places(tmp_path, True, environ)
    assert places[0] == tmp_path / ".local" / "bin" / "renardo.exe"
    pipx = local / "pipx" / "pipx" / "venvs" / "renardo" / "Scripts" / "renardo.exe"
    for place in (pipx, user, org, store, manager):
        place = place if place == pipx else place / "renardo.exe"
        assert place in places


def test_find_takes_the_first_place_that_has_it(tmp_path, monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: None)
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    local = tmp_path / "Local"
    environ = {"LOCALAPPDATA": str(local)}
    assert find_renardo(True, environ) is None
    starter = local / "Programs" / "Python" / "Python313" / "Scripts" / "renardo.exe"
    starter.parent.mkdir(parents=True)
    starter.write_text("")
    assert find_renardo(True, environ) == str(starter)
