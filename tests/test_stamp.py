"""The agent's code stamp: the IDE says when Renardo runs older agent code."""

from jamcoder_agent.stamp import code_stamp


def test_the_stamp_follows_the_files(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\n")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.py").write_text("y = 2\n")
    (tmp_path / "__pycache__").mkdir()
    first = code_stamp(tmp_path)
    (tmp_path / "__pycache__" / "a.cpython.py").write_text("noise")
    (tmp_path / "notes.txt").write_text("not code")
    assert code_stamp(tmp_path) == first
    (tmp_path / "sub" / "b.py").write_text("y = 3\n")
    assert code_stamp(tmp_path) != first


def test_the_ide_says_when_renardo_runs_older_agent_code(monkeypatch):
    from jamcoder.backends.renardo import RenardoBackend

    posted = []
    backend = RenardoBackend(lambda name, payload: posted.append(name))
    monkeypatch.setattr("jamcoder_agent.stamp.code_stamp", lambda: "new")
    backend.info = {"code": "new"}
    backend._check_code()
    assert "stale" not in posted
    backend.info = {"code": "old"}
    backend._check_code()
    assert "stale" in posted
    posted.clear()
    backend.info = {}  # an agent from before the stamp
    backend._check_code()
    assert "stale" in posted
