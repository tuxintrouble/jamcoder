"""Where a controller's or the keyboard's panel goes: docked in the main
window or in a window of its own (no Tk, unit-tested).

What the code says wins (`ApcMini(dock=True)`, `LivePlay(dock=False)`,
`NanoKontrol2(dock=…)`, `Controller(…, dock=…)`); then what the user chose
for that device (View > Arrange, kept in the settings under "docked"); then
the device's own default: big panels (the APC mini, the keyboard) get a
window, flat ones (the nanoKONTROL2, any other controller) are docked.
"""

from __future__ import annotations

WINDOW_FIRST = frozenset({"grid", "apc_mini", "keyboard"})
KEYBOARD = "keyboard"  # the key for the keyboard's choice


# a role of the settings' devices page -> the key its choice is kept under
# (the device's name, as its state says it; the agent's classes' `device`)
ROLE_KEYS = {
    "keyboard": KEYBOARD,
    "nanoKONTROL2": "nanoKONTROL2",
    "APC mini": "APC mini mk2",
    "Launchpad X": "Launchpad X (experimental)",
    "Launchpad Mini": "Launchpad Mini MK3 (experimental)",
}
ROLE_KINDS = {  # else a grid
    "keyboard": "keyboard",
    "nanoKONTROL2": "nanokontrol2",
}


def base_role(role: str) -> str:
    """ "APC mini" for "APC mini (no mixer)": the device behind a role."""
    return str(role or "").removesuffix(" (no mixer)")


def role_docked(role: str, remembered: dict | None) -> bool | None:
    """Where the panel of a device with this role goes, as the settings
    page shows it; None: the role has no panel of its own."""
    role = base_role(role)
    key = ROLE_KEYS.get(role)
    if key is None:
        return None
    choice = (remembered or {}).get(key)
    if isinstance(choice, bool):
        return choice
    return ROLE_KINDS.get(role, "grid") not in WINDOW_FIRST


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
    return (kind or state.get("kind") or "") not in WINDOW_FIRST


def from_code(state: dict) -> bool:
    """Did the code decide (then the menu cannot)?"""
    return state.get("dock") is not None
