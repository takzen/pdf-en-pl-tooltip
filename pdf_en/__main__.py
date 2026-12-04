"""Uruchomienie: python -m pdf_en [--start | --stop | --shortcut] [--quiet]

Bez argumentów działa jak przełącznik (tak działa ikona na pulpicie):
jeśli aplikacja już działa - zamyka ją, jeśli nie - uruchamia.
  --start     tylko uruchom (gdy już działa: nic nie rób) - używane przy autostarcie
  --stop      tylko zamknij działającą instancję
  --shortcut  utwórz/odśwież skrót "PDF EN-PL" na pulpicie
  --quiet     bez powiadomienia "włączony/wyłączony"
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
    if sys.stderr is not None:  # pythonw nie ma konsoli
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
    show_toast(root, on, Config().get("theme", "light"), on_done=root.quit)
    root.mainloop()


def _stop_running(quiet: bool) -> None:
    from . import winapi

    winapi.NamedEvent(QUIT_EVENT_NAME).set()
    deadline = time.monotonic() + 5
    while winapi.instance_running(MUTEX_NAME) and time.monotonic() < deadline:
        time.sleep(0.1)
    if winapi.instance_running(MUTEX_NAME):
        # np. instancja ze starszej wersji, która nie zna sygnału zamknięcia
        logging.warning("Działająca instancja nie odpowiada - zamknij ją z menu w zasobniku")
        return
    logging.info("Zamknięto działającą instancję")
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
    p.add_argument("--quiet", action="store_true")
    args, _ = p.parse_known_args(argv)

    winapi.set_dpi_aware()  # przed utworzeniem okien Tk
    _setup_logging(APP_DIR)

    if args.shortcut:
        from .desktop import create_desktop_shortcut

        print(create_desktop_shortcut())
        return

    if winapi.instance_running(MUTEX_NAME):
        if not args.start:
            _stop_running(args.quiet)
        return
    if args.stop:
        return
    if not winapi.single_instance(MUTEX_NAME):  # wyścig dwóch startów
        return
    from .app import App

    App(quit_event_name=QUIT_EVENT_NAME, show_toast=not args.quiet).run()


if __name__ == "__main__":
    main()
