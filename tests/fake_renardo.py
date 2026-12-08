"""Stand-in for `renardo --pipe`, used to test the backend without Renardo.

Behaves like renardo_lib's handle_stdin(): reads blocks up to a blank line,
executes them, and leaves with "Quitting" on EOF. It provides a stub
`renardo_lib` so the real bootstrap line and the real agent run unchanged.
"""

import sys
import time
import types

T0 = time.time()


class Clock:
    meter = (4, 4)
    latency = 0.25
    bpm = 120.0
    waiting_for_sync = False
    now_flag = False
    playing = []

    def get_bpm(self):
        return self.bpm

    def now(self):
        return (time.time() - T0) * 2

    def next_bar(self):
        return self.now() // 4 * 4 + 4

    def schedule(self, fn, beat=None):
        fn()

    def clear(self):
        print("clock cleared", flush=True)


class Server:
    def freeAllNodes(self):
        print("nodes freed", flush=True)


class FoxDotCode:
    namespace = {"Clock": Clock(), "Server": Server(), "SynthDefs": {"pluck": object()}}
    namespace["_Clock"] = namespace["Clock"]

    @staticmethod
    def _compile(code):
        return compile(code, "FoxDot", "exec")


def install_stub():
    main_lib = types.ModuleType("renardo_lib.Code.main_lib")
    main_lib.FoxDotCode = FoxDotCode
    main_lib.clean = lambda code: code
    for name in ("renardo_lib", "renardo_lib.Code"):
        sys.modules[name] = types.ModuleType(name)
    sys.modules["renardo_lib.Code.main_lib"] = main_lib


def main():
    if "--die" in sys.argv:
        sys.exit(3)
    install_stub()
    print("fake renardo ready", " ".join(sys.argv[1:]), flush=True)
    if "--deaf" in sys.argv:  # never reads stdin: the agent never starts
        time.sleep(60)
    while True:
        lines = []
        try:
            while True:
                line = input("")
                if not line:
                    break
                lines.append(line)
        except EOFError:
            sys.exit("Quitting")
        try:
            exec(compile("\n".join(lines), "FoxDot", "exec"), FoxDotCode.namespace)
        except Exception as exc:
            print(repr(exc), flush=True)


if __name__ == "__main__":
    main()
