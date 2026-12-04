"""Windows desktop integration: the app icon, the desktop shortcut (one click turns
the app on or off), the on/off message in the corner of the screen, autostart."""
from __future__ import annotations

import logging
import os
import subprocess
import sys
import tkinter as tk
import winreg
from tkinter import font as tkfont

from . import winapi
from .config import resolve_theme

log = logging.getLogger(__name__)

PKG_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(PKG_DIR)
ICON_PATH = os.path.join(PKG_DIR, "data", "app.ico")
SHORTCUT_NAME = "PDF EN-PL.lnk"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "PDF_EN_PL_Tooltip"


# --- icon --------------------------------------------------------------------
def make_icon(size: int = 64, enabled: bool = True):
    """A blue (or dimmed slate when paused) tile reading EN / PL."""
    from PIL import Image, ImageDraw, ImageFont

    k = size / 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    bg = (37, 99, 235, 255) if enabled else (100, 116, 139, 255)
    pl_fg = (255, 214, 102, 255) if enabled else (203, 213, 225, 255)
    d.rounded_rectangle((2 * k, 2 * k, 62 * k, 62 * k), radius=12 * k, fill=bg)
    try:
        f = ImageFont.truetype("segoeuib.ttf", int(22 * k))
    except OSError:
        f = ImageFont.load_default()
    d.text((32 * k, 19 * k), "EN", font=f, fill="white", anchor="mm")
    d.text((32 * k, 44 * k), "PL", font=f, fill=pl_fg, anchor="mm")
    return img


def ensure_ico() -> str:
    if not os.path.exists(ICON_PATH):
        make_icon(256).save(ICON_PATH, sizes=[(16, 16), (24, 24), (32, 32), (48, 48),
                                              (64, 64), (128, 128), (256, 256)])
    return ICON_PATH


# --- launch command ----------------------------------------------------------
def launch_command(*args: str) -> tuple[str, str]:
    """(program, arguments) that start the app without a console window."""
    extra = " ".join(args)
    if getattr(sys, "frozen", False):
        return sys.executable, extra
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    run_pyw = os.path.join(PROJECT_DIR, "run.pyw")
    if os.path.exists(run_pyw):
        return pyw, f'"{run_pyw}" {extra}'.strip()
    return pyw, f"-m pdf_en {extra}".strip()


# --- desktop shortcut --------------------------------------------------------
_PS_SHORTCUT = r"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$d = [Environment]::GetFolderPath('Desktop')
$p = Join-Path $d $env:PDFEN_NAME
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($p)
$s.TargetPath = $env:PDFEN_TARGET
$s.Arguments = $env:PDFEN_ARGS
$s.WorkingDirectory = $env:PDFEN_WD
$s.IconLocation = $env:PDFEN_ICON + ',0'
$s.Description = 'PDF EN-PL: kliknij, aby włączyć lub wyłączyć tłumacza'
$s.Save()
Write-Output $p
"""


def create_desktop_shortcut() -> str:
    """Creates/updates the "PDF EN-PL" desktop shortcut and returns its path."""
    target, args = launch_command()
    env = dict(os.environ, PDFEN_NAME=SHORTCUT_NAME, PDFEN_TARGET=target, PDFEN_ARGS=args,
               PDFEN_WD=PROJECT_DIR, PDFEN_ICON=ensure_ico())
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS_SHORTCUT],
                       env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or "could not create the shortcut")
    return r.stdout.strip()


# --- autostart (HKCU\...\Run) ------------------------------------------------
def autostart_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, RUN_NAME)
            return True
    except OSError:
        return False


def set_autostart(on: bool) -> None:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            # --start: at logon it only starts the app (never stops it)
            target, args = launch_command("--start", "--quiet")
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, f'"{target}" {args}')
        else:
            try:
                winreg.DeleteValue(k, RUN_NAME)
            except OSError:
                pass


# --- on/off message in the corner of the screen ------------------------------
TOAST_THEMES = {
    "light": dict(bg="#FFFFFF", border="#C4CBD3", fg="#1F2328", muted="#656D76"),
    "dark": dict(bg="#1F2329", border="#3B424C", fg="#E6EDF3", muted="#9AA3AD"),
}


def show_toast(root: tk.Misc, on: bool, theme: str = "auto", duration_ms: int = 2200,
               on_done=None) -> None:
    """A short "on"/"off" message above the clock that doesn't steal focus.
    (The message text is Polish: that is the app's UI language.)"""
    t = TOAST_THEMES.get(resolve_theme(theme), TOAST_THEMES["light"])
    top = tk.Toplevel(root)
    top.overrideredirect(True)
    top.attributes("-topmost", True)
    top.attributes("-alpha", 0.0)
    top.geometry("+-32000+-32000")
    outer = tk.Frame(top, bg=t["border"], padx=1, pady=1)
    outer.pack()
    body = tk.Frame(outer, bg=t["bg"])
    body.pack()
    stripe = "#16A34A" if on else "#9CA3AF"
    tk.Frame(body, bg=stripe, width=5).pack(side="left", fill="y")
    box = tk.Frame(body, bg=t["bg"], padx=14, pady=10)
    box.pack(side="left")
    title = tkfont.Font(family="Segoe UI", size=12, weight="bold")
    small = tkfont.Font(family="Segoe UI", size=10)
    tk.Label(box, text=f"PDF EN→PL: {'włączony' if on else 'wyłączony'}", bg=t["bg"],
             fg=t["fg"], font=title, anchor="w").pack(anchor="w")
    hint = ("Najedź na słowo albo zaznacz tekst w dokumencie PDF" if on
            else "Kliknij ikonę na pulpicie, aby włączyć ponownie")
    tk.Label(box, text=hint, bg=t["bg"], fg=t["muted"], font=small,
             anchor="w").pack(anchor="w")
    top.update_idletasks()
    winapi.make_noactivate(top.winfo_id())
    w, h = top.winfo_reqwidth(), top.winfo_reqheight()
    left, wtop, right, bottom = winapi.primary_work_area()
    margin = int(16 * winapi.monitor_scale(right - 1, bottom - 1))
    top.geometry(f"{w}x{h}+{right - w - margin}+{bottom - h - margin}")
    top.attributes("-alpha", 1.0)

    def done():
        if top.winfo_exists():
            top.destroy()
        if on_done:
            on_done()

    top.after(duration_ms, done)
