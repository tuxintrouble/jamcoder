"""The music folder as the desktop names it."""

from jamcoder_agent import userdirs


def test_a_localised_music_folder_is_taken(tmp_path):
    (tmp_path / ".config").mkdir()
    (tmp_path / "Musik").mkdir()
    (tmp_path / ".config" / "user-dirs.dirs").write_text('XDG_MUSIC_DIR="$HOME/Musik"\n')
    assert userdirs.music_folder({}, tmp_path) == tmp_path / "Musik"
    assert userdirs.jamcoder_folder({}, tmp_path) == tmp_path / "Musik" / "JamCoder"


def test_without_it_music_or_home(tmp_path):
    assert userdirs.music_folder({}, tmp_path) is None
    assert userdirs.jamcoder_folder({}, tmp_path) == tmp_path / "JamCoder"
    (tmp_path / "Music").mkdir()
    assert userdirs.jamcoder_folder({}, tmp_path) == tmp_path / "Music" / "JamCoder"
    (tmp_path / "cfg").mkdir()
    (tmp_path / "cfg" / "user-dirs.dirs").write_text('XDG_MUSIC_DIR="$HOME/"\n')  # none set
    assert userdirs.music_folder({"XDG_CONFIG_HOME": str(tmp_path / "cfg")}, tmp_path) == (
        tmp_path / "Music"
    )
