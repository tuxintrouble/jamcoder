from pathlib import Path

from jamcoder import documents as d


def test_titles():
    assert d.Document(number=2).title == "untitled 2"
    assert d.Document(path=Path("/x/set.py"), dirty=True).title == "set.py •"


def test_write_file_is_atomic_and_creates_dirs(tmp_path):
    target = tmp_path / "sub" / "a.py"
    d.write_file(target, "d1 >> play('x')\n")
    assert d.read_file(target) == "d1 >> play('x')\n"
    assert [p.name for p in target.parent.iterdir()] == ["a.py"]


def test_backup_cycle(tmp_path):
    doc = d.Document(path=tmp_path / "set.py")
    assert d.write_backup(doc, "x", tmp_path / "bk") is None  # clean: nothing to do
    doc.dirty, doc.backed_up = True, False
    backup = d.write_backup(doc, "changed", tmp_path / "bk")
    assert backup.read_text() == "changed" and backup.name.endswith("-set.py")
    assert d.write_backup(doc, "changed", tmp_path / "bk") is None  # no new changes
    assert d.load_backup(doc, "on disk", tmp_path / "bk") == "changed"
    assert d.load_backup(doc, "changed", tmp_path / "bk") is None  # identical
    d.remove_backup(doc, tmp_path / "bk")
    assert d.load_backup(doc, "on disk", tmp_path / "bk") is None


def test_same_name_in_two_folders_gets_two_backups(tmp_path):
    a = d.Document(path=tmp_path / "a" / "set.py").backup_path(tmp_path)
    b = d.Document(path=tmp_path / "b" / "set.py").backup_path(tmp_path)
    assert a != b


def test_each_ide_has_its_own_folder_for_untitled_backups(tmp_path):
    first, second = d.Instance(tmp_path), d.Instance(tmp_path)
    first.claim()
    second.claim()
    assert first.dir != second.dir and first.dir.parent == tmp_path
    doc = d.Document(number=1, dirty=True, backed_up=False)
    d.write_backup(doc, "text 1", first.dir)
    (tmp_path / "untitled-3.py").write_text("from before there were folders")
    (tmp_path / "abc-set.py").write_text("not untitled")
    # the first IDE runs: its backup is not up for grabs
    assert [p.name for p in second.orphans()] == ["untitled-3.py"]
    first._lock.close()  # it crashed: the lock is gone, the folder stays
    found = second.orphans()
    assert [p.read_text() for p in found] == ["from before there were folders", "text 1"]
    for path in found:
        second.discard(path)
    assert not first.dir.exists() and second.orphans() == []
    second.release()
    assert [p.name for p in tmp_path.iterdir()] == ["abc-set.py"]
    assert d.next_untitled([1, 3]) == 2


def test_file_keeps_encoding_line_ends_and_mode(tmp_path):
    latin = tmp_path / "alt.py"
    latin.write_bytes("# größer\r\nd1 >> play('x')\r\n".encode("latin-1"))
    latin.chmod(0o755)
    doc, text = d.read_document(latin)
    assert text == "# größer\nd1 >> play('x')\n"
    assert (doc.encoding, doc.newline) == ("latin-1", "\r\n")
    d.write_file(latin, text + "x = 1\n", doc.encoding, doc.newline)
    assert latin.read_bytes() == "# größer\r\nd1 >> play('x')\r\nx = 1\r\n".encode("latin-1")
    assert latin.stat().st_mode & 0o777 == 0o755
    d.write_file(latin, "# 😀\n", doc.encoding)  # not in Latin-1: UTF-8 rather than lost
    assert latin.read_text(encoding="utf-8") == "# 😀\n"
    plain = tmp_path / "neu.py"
    d.write_file(plain, "# größer\n")
    assert d.read_document(plain)[0].encoding == "utf-8"


def test_clamp_font():
    assert (d.clamp_font(1), d.clamp_font(14), d.clamp_font(99)) == (d.FONT_MIN, 14, d.FONT_MAX)


def test_clock_text():
    payload = {"bpm": 120.0, "bar": 3, "beat": 1, "beats_per_bar": 4}
    assert d.clock_text(payload) == "120 BPM  bar 3  ○●○○"
    assert d.clock_text({"bpm": 90, "bar": 1, "beat": 0}) == "90 BPM  bar 1  ●○○○"


def test_header_of_a_new_file():
    import datetime

    from jamcoder.documents import header_text

    now = datetime.datetime(2026, 12, 7, 21, 5)
    template = "# {title} – {date} {time}\n# by {name}, {unknown}\n\n\n"
    text = header_text(template, now, "Seb", "untitled 2")
    assert text == "# untitled 2 – 2026-12-07 21:05\n# by Seb, {unknown}\n\n"
    assert header_text("  \n", now) == ""  # nothing set: an empty file


def test_recent_files_newest_first_each_once():
    recent = d.recent_files(["/a.py", "/b.py"], "/b.py")
    assert recent == ["/b.py", "/a.py"]
    assert d.recent_files(recent, "/c.py", limit=2) == ["/c.py", "/b.py"]
    assert d.recent_files("nonsense") == [] and d.recent_files(None, "/a") == ["/a"]


def test_line_number_stays_within_the_text():
    assert d.line_number(" 12 ", 40) == 12
    assert d.line_number("400", 40) == 40 and d.line_number("0", 40) == 1
    assert d.line_number("x", 40) is None and d.line_number("", 40) is None
