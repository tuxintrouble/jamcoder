# Develop JamCoder

JamCoder is written in Python with Tkinter. It starts Renardo as a subprocess and talks to a small agent inside the Renardo process over a local socket.

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/python -m jamcoder --offline src/jamcoder/learn/examples/demo_set.py    # without Renardo
.venv/bin/python -m pytest
.venv/bin/ruff check src tests
python3 scripts/make_release.py                                # dist/jamcoder-<version>.zip
```

The GUI tests open windows and run on a virtual screen: `scripts/headless.sh .venv/bin/python -m pytest -m gui`.

The protocol between the editor and the agent is described in [`docs/agent-protocol.md`](agent-protocol.md).
