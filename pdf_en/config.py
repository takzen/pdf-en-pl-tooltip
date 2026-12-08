"""Settings stored in %APPDATA%\\pdf_en\\config.json (also changed from the tray menu)."""
from __future__ import annotations

import json
import logging
import os
import threading

log = logging.getLogger(__name__)

APP_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "pdf_en")
CONFIG_PATH = os.path.join(APP_DIR, "config.json")

# PDF viewers supported out of the box (process names, lower case). Programs listed
# in the "target_processes" setting are added to these.
KNOWN_VIEWERS = frozenset({
    "pdfxcview.exe", "pdfxedit.exe",                              # PDF-XChange Viewer / Editor
    "acrobat.exe", "acrord32.exe",                                # Adobe Acrobat / Acrobat Reader
    "foxitpdfreader.exe", "foxitreader.exe", "foxitpdfeditor.exe",  # Foxit
    "sumatrapdf.exe",                                             # SumatraPDF
    "okular.exe",                                                 # Okular
})

DEFAULTS: dict = {
    "enabled": True,
    # translate on hover: "auto" (cursor at rest), "ctrl" (while Ctrl is held), "off"
    "hover_mode": "auto",
    "hover_delay_ms": 700,
    "selection": True,               # translate the selected text
    "all_apps": False,               # False = only KNOWN_VIEWERS + target_processes
    "target_processes": [],          # extra programs, e.g. "msedge.exe" for PDFs in Edge
    "offline_mode": False,           # True = disable all network calls (local translator, IPA & Windows TTS)
    "translator": "google",          # google | deepl | mymemory | offline
    "deepl_api_key": "",
    "tts_engine": "auto",            # auto (Edge, Windows when offline) | edge | windows
    "accent": "us",                  # default accent for "slow" and auto-speak (us | uk | extra)
    "voice_us": "en-US-AriaNeural",
    "voice_uk": "en-GB-SoniaNeural",
    "voice_extra": "en-AU-NatashaNeural",  # optional 3rd Edge voice ("" disables 3rd button)
    "windows_voice": "",             # part of a voice name, e.g. "Zira"
    "slow_rate": "-40%",
    "auto_speak": False,             # read aloud as soon as the popup appears
    "restore_clipboard": True,       # restore the clipboard after copying a selection
    "max_selection_chars": 1500,
    "max_ipa_words": 25,
    "online_dictionary": True,       # British IPA from dictionaryapi.dev
    "theme": "auto",                 # auto (Windows) | light | dark
    "font_size": 11,
}


def resolve_theme(theme: str | None) -> str:
    """Resolves 'auto' / 'light' / 'dark' to 'light' or 'dark'."""
    if theme in ("light", "dark"):
        return theme
    from . import winapi
    return "dark" if winapi.system_uses_dark_theme() else "light"


def _coerce_value(key: str, value):
    """Validates a config value against the expected type in DEFAULTS; returns default on mismatch."""
    default = DEFAULTS[key]
    if isinstance(default, bool):
        return value if isinstance(value, bool) else default
    if isinstance(default, int):
        if isinstance(value, bool) or not isinstance(value, int):
            return default
        return value
    if isinstance(default, str):
        return value if isinstance(value, str) else default
    if isinstance(default, list):
        if isinstance(value, list):
            return [str(p).strip() for p in value if isinstance(p, str) and p.strip()]
        return list(default)
    return value


class Config:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._save_lock = threading.Lock()
        self._data = dict(DEFAULTS)
        self.reload()

    def reload(self) -> None:
        data = dict(DEFAULTS)
        try:
            with open(CONFIG_PATH, encoding="utf-8") as f:
                user = json.load(f)
            if not isinstance(user, dict):
                log.warning("Invalid %s (expected JSON object) - using the defaults", CONFIG_PATH)
                return
            for k, v in user.items():
                if k in DEFAULTS:
                    data[k] = _coerce_value(k, v)
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            log.exception("Invalid %s - using the defaults", CONFIG_PATH)
            return  # don't overwrite a file the user is in the middle of fixing
        with self._lock:
            self._data = data
        self.save()  # writes out any new keys so they can be edited

    def get(self, key: str, default=None):
        with self._lock:
            return self._data.get(key, default)

    def set(self, key: str, value) -> None:
        with self._lock:
            self._data[key] = _coerce_value(key, value) if key in DEFAULTS else value
        self.save()

    def update(self, values: dict) -> None:
        with self._lock:
            for k, v in values.items():
                if k in DEFAULTS:
                    self._data[k] = _coerce_value(k, v)
        self.save()

    def save(self) -> None:
        os.makedirs(APP_DIR, exist_ok=True)
        with self._save_lock:
            with self._lock:
                data = json.dumps(self._data, ensure_ascii=False, indent=2)
            tmp = f"{CONFIG_PATH}.{threading.get_ident()}.tmp"
            try:
                with open(tmp, "w", encoding="utf-8") as f:
                    f.write(data)
                os.replace(tmp, CONFIG_PATH)
            finally:
                if os.path.exists(tmp):
                    try:
                        os.remove(tmp)
                    except OSError:
                        pass

    def is_target(self, process_name: str) -> bool:
        if not process_name:
            return False
        proc = process_name.lower()
        if self.get("all_apps") or proc in KNOWN_VIEWERS:
            return True
        extras = self.get("target_processes", [])
        if not isinstance(extras, list):
            return False
        return proc in {p.lower() for p in extras if isinstance(p, str)}
