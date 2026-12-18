"""JamCoder entry point: python -m jamcoder [--offline] [file ...]"""

from __future__ import annotations

import argparse
import sys
import tkinter as tk
from pathlib import Path


def _dpi_aware() -> None:
    """On Windows, draw at the screen's own resolution: else Windows blows the
    window up blurred on a scaled desktop. Tk then scales itself (tk scaling)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # per monitor at start
    except (AttributeError, OSError):
        pass


def main() -> None:
    parser = argparse.ArgumentParser(prog="jamcoder")
    parser.add_argument("files", nargs="*", help="files to open")
    parser.add_argument("--offline", action="store_true", help="run without Renardo")
    parser.add_argument("--no-boot", action="store_true", help="do not boot SuperCollider")
    parser.add_argument("--sc3-plugins", action="store_true", help="enable sc3-plugins synths")
    parser.add_argument(
        "--keep-renardo", action="store_true", help="leave Renardo playing when JamCoder closes"
    )
    parser.add_argument(
        "--quit-after", type=int, metavar="MS", help="close after MS milliseconds (headless checks)"
    )
    parser.add_argument(
        "--screenshot", metavar="PNG", help="save the window as an image before --quit-after"
    )
    parser.add_argument("--theme", help="dark, light, contrast or a theme of your own")
    parser.add_argument("--projection", action="store_true", help="open the projection window")
    parser.add_argument("--no-splash", action="store_true", help="start without the splash screen")
    parser.add_argument(
        "--setup", action="store_true", help="check SuperCollider, Renardo, samples and put right"
    )
    parser.add_argument("--check", action="store_true", help="with --setup: only look")
    parser.add_argument("--install-starter", action="store_true", help="put it in the start menu")
    parser.add_argument("--remove-starter", action="store_true", help="take it out again")
    parser.add_argument(
        "--uninstall", action="store_true", help="take out what the one-command install put in"
    )
    parser.add_argument(
        "--all", action="store_true", help="with --uninstall: settings, samples, classes too"
    )
    parser.add_argument("--yes", action="store_true", help="with --uninstall: ask nothing")
    parser.add_argument(
        "--audio-devices", action="store_true", help="list SuperCollider's audio devices"
    )
    parser.add_argument("--autosave-dir", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.install_starter or args.remove_starter:
        from . import starter

        print(starter.install() if args.install_starter else starter.remove())
        return
    if args.audio_devices:
        from .backends.renardo import sclang

        sys.exit(sclang.print_devices())
    if args.uninstall:
        from . import uninstall

        sys.exit(uninstall.main(everything=args.all, yes=args.yes))
    if args.setup:
        from . import setup_check

        sys.exit(setup_check.main(put_right=not args.check))

    from . import icon, library, splash, theme
    from .app import SIZE, App

    if args.offline:
        from .backends.fake import FakeBackend as factory
    else:
        from .backends.renardo import RenardoBackend

        def factory(post):
            forced = {"boot": False} if args.no_boot else {}
            if args.sc3_plugins:
                forced["sc3_plugins"] = True
            return RenardoBackend(post, forced=forced)

    _dpi_aware()
    root = tk.Tk(className="JamCoder")
    images = icon.apply(root)  # kept: Tk drops an icon whose image is gone
    wanted = not (args.no_splash or args.quit_after)
    settings = library.load_settings(library.config_dir())
    wanted = wanted and settings.get("splash", True)
    opening = None
    if wanted:
        # the empty window first: the desktop decides where it goes, and the
        # splash is in its middle from the start
        root.title("JamCoder")
        root.geometry(SIZE)
        try:
            colours = theme.load(args.theme or settings.get("theme") or theme.DEFAULT)
            root.configure(bg=colours["bg"])
        except (OSError, ValueError, KeyError, tk.TclError):
            pass
        opening = splash.Splash(root, over=root)
    app = App(
        root,
        factory,
        keep_runtime=args.keep_renardo,
        autosave_dir=args.autosave_dir,
        theme=args.theme,
    )
    root.protocol("WM_DELETE_WINDOW", app.close)  # before anything below may process events
    # a headless check shows only what it was given
    app.open_at_start(args.files, reopen=not args.quit_after)
    if args.projection:
        app.toggle_projection()
    app.icon_images = images
    if opening is not None:
        opening.centre_on(root)
        opening.close_soon()
    if args.quit_after:
        if args.screenshot:
            root.after(max(0, args.quit_after - 500), lambda: app.screenshot(args.screenshot))
        root.after(args.quit_after, lambda: app.close(force=True))
    root.mainloop()


if __name__ == "__main__":
    main()
