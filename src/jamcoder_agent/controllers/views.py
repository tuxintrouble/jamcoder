"""The views of the IDE as names in live code, whatever device there is:

- `jcmix`: the mixer. `jcmix.strips(d1, b1, drums)` or `jcmix[3].bind(drums)`
  say which player or group is on which strip, for the view and every device
  that mixes (a device with the role Mixer, the faders of an APC mini).
  `jcmix.levels(b1=-3, mute=["d2"])` is the saved mix, read by the IDE.
- `jcpar`: the player view. `jcpar.focus(b1)`, `jcpar.page(2)`.
- `jcctl`: the fixed controls. `jcctl.page(1, knobs=["b1.lpf"], faders=[…])`
  is a page of them; the IDE reads these lines from the text (fixed.py),
  so here they only have to run.
- `jclaunch`: the launcher. `jclaunch.launch(1, 2)` (column, row),
  `jclaunch.scene(2)`, `jclaunch.stop(3)`, `jclaunch.stop_all()`.
- `jckey`: the keyboard (LivePlay), one with `pluck` if code made none.

Runs in the Renardo process: standard library only, Renardo through the
namespace.
"""

from __future__ import annotations

import importlib
import threading
from typing import Any

from . import ALIASES, active_keyboard, keyboard, name_of

_hook: Any = None  # the agent's way to the IDE: hook({"event": …, …})


def set_hook(hook: Any) -> None:
    global _hook
    _hook = hook


def _nav(action: str, column: str = "") -> None:
    """To the IDE as a device's nav button would."""
    if _hook is not None:
        _hook({"event": "nav", "device": "code", "action": action, "mode": "", "column": column})


class _Slot:
    """`jcmix[3]`: one strip."""

    def __init__(self, mix: JcMix, number: int) -> None:
        self.mix, self.number = mix, number

    def bind(self, target):
        """This strip is `target`, a player or a group, whatever the text says."""
        self.mix._bind(self.number, target)
        return self

    def unbind(self):
        self.mix._bind(self.number, None)
        return self

    def __repr__(self) -> str:
        return f"jcmix[{self.number}] = {name_of(self.mix.bound.get(self.number)) or '-'}"


class JcMix:
    """The mixer's strips as code binds them; the rest follow the text, as
    the launcher's columns."""

    def __init__(self) -> None:
        self._bound: dict[int, Any] = {}
        self._lock = threading.Lock()

    def __getitem__(self, number: int) -> _Slot:
        if int(number) < 1:
            raise IndexError("strips count from 1")
        return _Slot(self, int(number))

    def strips(self, *targets):
        """Strips 1, 2, … are these players or groups (None: leave one free)."""
        with self._lock:
            for number, target in enumerate(targets, start=1):
                self._put(number, target)
        return self

    def levels(self, mute=(), **levels):
        """The mix the set was saved with: faders in dB or (dB, pan). The IDE
        writes and reads this line (mix_line.py); running it only checks it."""
        for name, level in levels.items():
            for value in level if isinstance(level, tuple) else (level,):
                if value is not None and not isinstance(value, int | float):
                    raise ValueError(f"{name}: dB, (dB, pan) or None, not {level!r}")
        return self

    def clear(self):
        """No strip bound in code: all follow the text."""
        with self._lock:
            self._bound.clear()
        return self

    @property
    def bound(self) -> dict[int, Any]:
        """{strip: player or group} bound in code."""
        with self._lock:
            return dict(self._bound)

    def names(self) -> dict[str, str]:
        """{"3": "drums"} for the IDE: what it puts at those columns."""
        return {str(n): name_of(t) for n, t in sorted(self.bound.items()) if name_of(t)}

    def _bind(self, number: int, target) -> None:
        with self._lock:
            self._put(number, target)

    def _put(self, number: int, target) -> None:
        if target is None:
            self._bound.pop(number, None)
        else:
            self._bound[number] = target

    def __repr__(self) -> str:
        shown = ", ".join(f"{n}: {name}" for n, name in self.names().items())
        return f"jcmix({shown or 'all from the text'})"


class JcPar:
    """The player view from code."""

    def focus(self, player):
        """Show this player (or the player of this name)."""
        name = player if isinstance(player, str) else name_of(player)
        if name:
            _nav("focus", name)
        return self

    def page(self, number: int):
        """Turn to page `number` (1-based) of the player shown."""
        _nav("page_to", str(max(1, int(number))))
        return self

    def __repr__(self) -> str:
        return "jcpar: focus(player), page(n)"


class JcCtl:
    """The fixed controls from code: the IDE reads the pages from the text;
    running a line checks it and keeps it for `repr`."""

    def __init__(self) -> None:
        self._pages: dict[int, tuple[list, list]] = {}

    @staticmethod
    def _row(items) -> list:
        out = []
        for item in list(items or [])[:8]:
            if item is not None and not (isinstance(item, str) and item.count(".") == 1):
                raise ValueError(f'a fixed control is "player.parameter" or None, not {item!r}')
            out.append(item)
        return out

    def page(self, number: int, knobs=(), faders=()):
        """Page `number` (from 1): up to 8 knobs and 8 faders, each
        "player.parameter" or None."""
        if int(number) < 1:
            raise IndexError("pages count from 1")
        self._pages[int(number)] = (self._row(knobs), self._row(faders))
        return self

    def __repr__(self) -> str:
        if not self._pages:
            return "jcctl: page(n, knobs=[…], faders=[…])"
        shown = "; ".join(
            f"{n}: " + ", ".join(i for i in (*k, *f) if i)
            for n, (k, f) in sorted(self._pages.items())
        )
        return f"jcctl({shown})"


class JcLaunch:
    """The launcher from code: what a click in the launcher view does."""

    def _launch(self, what: dict) -> None:
        module = importlib.import_module(ALIASES["launch_grid"])
        hook = getattr(module, "_launch_hook", None)
        if hook is not None:
            hook({"other": False, "device": "", **what})

    def launch(self, column: int, row: int):
        """The block at this place, at the next bar."""
        self._launch({"pad": [int(column), int(row)]})
        return self

    def scene(self, row: int):
        """A whole row, at the next bar."""
        self._launch({"scene": int(row)})
        return self

    def stop(self, column: int):
        """The player of this column, at the bar."""
        self._launch({"track": int(column)})
        return self

    def stop_all(self):
        """Every column, at the bar."""
        self._launch({"stop_all": True})
        return self

    def __repr__(self) -> str:
        return "jclaunch: launch(column, row), scene(row), stop(column), stop_all()"


class JcKey:
    """The keyboard (LivePlay), made when first used."""

    def _keyboard(self) -> Any:
        return keyboard()

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__"):
            raise AttributeError(name)
        return getattr(self._keyboard(), name)

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(self._keyboard(), name, value)

    def __repr__(self) -> str:
        keyboard = active_keyboard()
        return f"jckey: {keyboard!r}" if keyboard is not None else "jckey: no keyboard yet"


jcmix = JcMix()
jcpar = JcPar()
jcctl = JcCtl()
jclaunch = JcLaunch()
jckey = JcKey()
