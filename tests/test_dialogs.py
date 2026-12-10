from jamcoder import dialogs

TYPES = [("Python", "*.py"), ("All files", "*")]


def test_tool_prefers_the_desktops_own_program():
    both = lambda name: f"/usr/bin/{name}"  # noqa: E731
    kde = {"DISPLAY": ":0", "XDG_CURRENT_DESKTOP": "KDE"}
    assert dialogs.tool(kde, both) == "kdialog"
    assert (
        dialogs.tool({"WAYLAND_DISPLAY": "wayland-0", "XDG_CURRENT_DESKTOP": "GNOME"}, both)
        == "zenity"
    )
    only_zenity = lambda name: "/usr/bin/zenity" if name == "zenity" else None  # noqa: E731
    assert dialogs.tool(kde, only_zenity) == "zenity"
    assert dialogs.tool(kde, lambda name: None) is None
    assert dialogs.tool({**kde, "JAMCODER_DIALOGS": "tk"}, both) is None
    assert dialogs.tool({"XDG_CURRENT_DESKTOP": "KDE"}, both) is None  # no screen


def test_file_commands():
    assert dialogs.file_command("kdialog", "open", "/home/x/", TYPES, "Open", True) == [
        "kdialog",
        "--getopenfilename",
        "/home/x/",
        "*.py|Python (*.py)\n*|All files (*)",
        "--multiple",
        "--separate-output",
        "--title",
        "Open",
    ]
    assert dialogs.file_command("kdialog", "save", "/home/x/a.py")[:3] == [
        "kdialog",
        "--getsavefilename",
        "/home/x/a.py",
    ]
    assert dialogs.file_command("zenity", "save", "/home/x/a.py", TYPES, "Save as") == [
        "zenity",
        "--file-selection",
        "--filename=/home/x/a.py",
        "--save",
        "--confirm-overwrite",
        "--file-filter=Python | *.py",
        "--file-filter=All files | *",
        "--title=Save as",
    ]
    assert "--multiple" in dialogs.file_command("zenity", "open", "/x/", multiple=True)


def test_paths_and_extension():
    assert dialogs.start_path("/home/x") == "/home/x/"
    assert dialogs.start_path("/home/x/", "a.py") == "/home/x/a.py"
    assert dialogs.with_extension("/home/x/set", ".py") == "/home/x/set.py"
    assert dialogs.with_extension("/home/x/set.txt", ".py") == "/home/x/set.txt"
    assert dialogs.with_extension("/home/x/set", "") == "/home/x/set"


def test_colours():
    assert dialogs.colour_command("kdialog", "#33ff66") == [
        "kdialog",
        "--getcolor",
        "--default",
        "#33ff66",
    ]
    assert dialogs.colour_command("zenity") == ["zenity", "--color-selection"]
    assert dialogs.parse_colour("#33FF66\n") == "#33ff66"
    assert dialogs.parse_colour("rgb(51,255,102)") == "#33ff66"
    assert dialogs.parse_colour("rgba(51, 255, 102, 0.5)") == "#33ff66"
    assert dialogs.parse_colour("#3333ffff6666") == "#33ff66"
    assert dialogs.parse_colour("") is None


def test_a_tall_form_scrolls_instead_of_leaving_the_screen():
    from jamcoder.settings_dialog import fitted_height

    assert fitted_height(600, 1080, 120) == (600, False)
    assert fitted_height(1300, 1080, 120) == (960, True)
    assert fitted_height(900, 250, 120) == (200, True)  # never a tiny window


def test_a_form_is_no_taller_than_the_main_window():
    from jamcoder.settings_dialog import fitted_height

    # two monitors, one above the other: Tk says 2160, the window shows the truth
    assert fitted_height(900, 2160, 120, window=700, fixed=50) == (650, True)
    assert fitted_height(600, 2160, 120, window=700, fixed=50) == (600, False)
    assert fitted_height(900, 1080, 120, window=100, fixed=50) == (370, True)  # a tiny window
    assert fitted_height(900, 768, 120, window=1400, fixed=50) == (598, True)  # the screen wins


def test_what_the_devices_page_says_about_a_port():
    from jamcoder.settings_dialog import port_state

    ports = ["nanoKONTROL2:nanoKONTROL2 _ CTRL 16:0", "Keystation Mini 32"]
    assert port_state("", ports) == "default"
    assert port_state("keystation", ports) == "found"
    assert port_state("Launchpad", ports) == "not connected"
    assert port_state("x", []) == "no ports seen yet"
