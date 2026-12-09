"""Finding Renardo (no process is started here)."""


def test_renardo_is_found_off_the_path_on_windows_too(tmp_path):
    from jamcoder.backends.renardo.launch import renardo_places

    assert renardo_places(tmp_path, False) == [tmp_path / ".local" / "bin" / "renardo"]
    user = tmp_path / "Roaming" / "Python" / "Python313" / "Scripts"
    user.mkdir(parents=True)
    places = renardo_places(tmp_path, True, {"APPDATA": str(tmp_path / "Roaming")})
    assert places[0] == tmp_path / ".local" / "bin" / "renardo.exe"
    assert user / "renardo.exe" in places
