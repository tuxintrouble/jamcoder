"""One JamCoder (offline) as its own process, for tests of two together:
each line on stdin is Python (a JSON string) run with `app` at hand, in the GUI thread; the
answer is one JSON line on stdout, the value of `out` (or the error).

    python tests/session_peer.py NAME   (needs a display; see scripts/headless.sh)
"""

import json
import queue
import sys
import tempfile
import threading
import tkinter as tk
import traceback
from pathlib import Path

from jamcoder import library
from jamcoder.app import App
from jamcoder.backends.fake import FakeBackend


def main() -> None:
    name = sys.argv[1]
    home = Path(tempfile.mkdtemp(prefix=f"jamcoder-{name}-"))
    library.save_settings(home / "config", {"name": name, "splash": False, "session_ask": False})
    root = tk.Tk()
    root.geometry("900x600+0+0")
    app = App(root, FakeBackend, autosave_dir=home / "autosave", config_dir=home / "config")
    lines: queue.Queue = queue.Queue()
    threading.Thread(target=lambda: [lines.put(line) for line in sys.stdin], daemon=True).start()

    def answer(value) -> None:
        print(json.dumps(value, default=str), flush=True)

    def tick() -> None:
        while not lines.empty():
            code = lines.get()
            scope = {"app": app, "root": root, "out": None}
            try:
                exec(json.loads(code), scope)  # noqa: S102 - the test's own lines
                answer({"ok": True, "out": scope["out"]})
            except Exception:
                answer({"ok": False, "error": traceback.format_exc()})
        root.after(20, tick)

    root.after(20, tick)
    answer({"ok": True, "out": "ready"})
    root.mainloop()


if __name__ == "__main__":
    main()
