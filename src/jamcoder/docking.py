"""Where the keyboard's panel goes: docked in the main window or in a
window of its own (no Tk, unit-tested).

What the code says wins (`LivePlay(dock=False)`); then what the user chose
(View > Arrange, kept in the settings under "docked"); then the choice for
its kind of panel (the settings' page general, kept as "group:keyboard");
then the default: a window.
"""

from __future__ import annotations

KEYBOARD = "keyboard"  # the key for the keyboard's choice


# the kinds of panel the settings place (with or without a device)
GROUPS = {"keyboard": "keyboard"}
# the devices whose own choice a new choice for their kind replaces
GROUP_DEVICES = {
    "keyboard": (KEYBOARD,),
}


def group_of(kind: str) -> str:
    """The kind of panel a kind of device has."""
    return "keyboard" if kind == KEYBOARD else "controllers"


def group_docked(group: str, remembered: dict | None) -> bool:
    """Where panels of this kind go, as the settings show it."""
    choice = (remembered or {}).get(f"group:{group}")
    if isinstance(choice, bool):
        return choice
    return group == "controllers"


def with_groups(remembered: dict | None, chosen: dict[str, bool]) -> dict:
    """The "docked" setting after the settings chose `chosen` ({group:
    docked}): a kind that changed replaces its devices' own choices."""
    out = dict(remembered or {})
    for group, docked_now in chosen.items():
        if docked_now != group_docked(group, remembered):
            out[f"group:{group}"] = docked_now
            for key in GROUP_DEVICES.get(group, ()):
                out.pop(key, None)
    return out


def device_key(state: dict) -> str:
    """The name a device's choice is kept under."""
    return str(state.get("device") or state.get("kind") or "controller")


def docked(state: dict, remembered: dict | None, kind: str | None = None) -> bool:
    """Is the panel for this `controller` or `keyboard` state docked?"""
    explicit = state.get("dock")
    if explicit is not None:
        return bool(explicit)
    choice = (remembered or {}).get(device_key(state) if kind is None else kind)
    if isinstance(choice, bool):
        return choice
    return group_docked(group_of(kind or state.get("kind") or ""), remembered)


def from_code(state: dict) -> bool:
    """Did the code decide (then the menu cannot)?"""
    return state.get("dock") is not None
