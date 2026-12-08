from pathlib import Path

from jamcoder.backends.renardo import bootstrap_line


def test_bootstrap_is_one_line_and_valid_python():
    line = bootstrap_line(50123, "abc", Path("/home/x/src"))
    assert "\n" not in line
    compile(line, "bootstrap", "exec")
    assert "jamcoder_agent.start(port=50123, token='abc')" in line


def test_installed_the_agent_gets_a_folder_of_its_own(tmp_path):
    """Renardo runs another Python: it must not find the IDE's packages."""
    from jamcoder.backends.renardo.launch import SRC_DIR, agent_path

    assert agent_path(SRC_DIR, tmp_path / "cache") == SRC_DIR  # a checkout: only ours
    assert not (tmp_path / "cache").exists()
    site = tmp_path / "site-packages"
    for name in ("jamcoder", "jamcoder_agent", "jamcoder_agent/__pycache__", "psutil"):
        (site / name).mkdir(parents=True)
    (site / "jamcoder-0.0.1.dist-info").mkdir()
    (site / "jamcoder_agent" / "__init__.py").write_text("VERSION = 2")
    (site / "jamcoder_agent" / "__pycache__" / "x.pyc").write_text("")
    stale = tmp_path / "cache" / "agent" / "jamcoder_agent" / "gone.py"
    stale.parent.mkdir(parents=True)
    stale.write_text("")
    path = agent_path(site, tmp_path / "cache")
    assert path == tmp_path / "cache" / "agent"
    assert sorted(p.name for p in path.iterdir()) == ["jamcoder_agent"]
    assert [p.name for p in (path / "jamcoder_agent").iterdir()] == ["__init__.py"]
    assert agent_path(tmp_path / "missing", tmp_path / "cache") == tmp_path / "missing"
