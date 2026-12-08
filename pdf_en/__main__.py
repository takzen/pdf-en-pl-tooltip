"""Usage: python -m pdf_en [--start | --stop | --shortcut | --download-offline] [--quiet]

With no arguments it works as a toggle (this is what the desktop icon does):
if the app is already running it is stopped, otherwise it is started.
  --start             only start (do nothing if already running) - used for autostart
  --stop              only stop the running instance
  --shortcut          create/refresh the "PDF EN-PL" desktop shortcut
  --download-offline  download the offline EN->PL dictionary and neural model (~81 MB)
  --quiet             no on/off message
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from logging.handlers import RotatingFileHandler

MUTEX_NAME = "Local\\pdf_en_pl_tooltip"
QUIT_EVENT_NAME = "Local\\pdf_en_pl_quit"


def _setup_logging(app_dir: str) -> None:
    os.makedirs(app_dir, exist_ok=True)
    handlers: list[logging.Handler] = [
        RotatingFileHandler(os.path.join(app_dir, "app.log"), maxBytes=1_000_000,
                            backupCount=1, encoding="utf-8")]
    if sys.stderr is not None:  # pythonw has no console
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.DEBUG if os.environ.get("PDF_EN_DEBUG") else logging.INFO,
        handlers=handlers, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def _toast_and_exit(on: bool) -> None:
    import tkinter as tk

    from .config import Config
    from .desktop import show_toast

    root = tk.Tk()
    root.withdraw()
    show_toast(root, on, Config().get("theme", "auto"), on_done=root.quit)
    root.mainloop()


def _stop_running(quiet: bool) -> None:
    from . import winapi

    winapi.NamedEvent(QUIT_EVENT_NAME).set()
    deadline = time.monotonic() + 5
    while winapi.instance_running(MUTEX_NAME) and time.monotonic() < deadline:
        time.sleep(0.1)
    if winapi.instance_running(MUTEX_NAME):
        # e.g. an instance of an older version that doesn't know the quit signal
        logging.warning("The running instance doesn't respond - quit it from the tray menu")
        return
    logging.info("Stopped the running instance")
    if not quiet:
        _toast_and_exit(on=False)


def main(argv: list[str] | None = None) -> None:
    from . import winapi
    from .config import APP_DIR

    p = argparse.ArgumentParser(prog="pdf_en", add_help=True)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--start", action="store_true")
    g.add_argument("--stop", action="store_true")
    g.add_argument("--shortcut", action="store_true")
    g.add_argument("--download-offline", action="store_true")
    p.add_argument("--quiet", action="store_true")
    args, _ = p.parse_known_args(argv)

    winapi.set_dpi_aware()  # before any Tk window is created
    _setup_logging(APP_DIR)

    if args.shortcut:
        from .desktop import create_desktop_shortcut

        print(create_desktop_shortcut())
        return

    if args.download_offline:
        from .offline import OfflineEngine

        eng = OfflineEngine()
        if eng.status()["full_ready"]:
            print("Offline EN->PL dictionary and neural model are already installed.")
            return
        last = {"stage": "", "pct": -1}

        def progress(stage: str, done: int, total: int) -> None:
            pct = int(done * 100 / total) if total > 0 else -1
            if stage != last["stage"] or (pct >= 0 and pct - last["pct"] >= 10):
                last["stage"], last["pct"] = stage, pct
                label = "WikDict EN->PL dictionary" if stage == "dict" else "EN->PL neural model"
                if pct >= 0:
                    print(f"Downloading {label}: {pct}%", flush=True)
                else:
                    print(f"Downloading {label}: {done // (1024 * 1024)} MB", flush=True)

        st = eng.download_all(on_progress=progress)
        print(f"Offline pack ready: dictionary={st['dict_ready']}, model={st['model_ready']}")
        return

    if winapi.instance_running(MUTEX_NAME):
        if not args.start:
            _stop_running(args.quiet)
        return
    if args.stop:
        return
    if not winapi.single_instance(MUTEX_NAME):  # two starts racing each other
        return
    from .app import App

    App(quit_event_name=QUIT_EVENT_NAME, show_toast=not args.quiet).run()


if __name__ == "__main__":
    main()
