"""Ustawienia w %APPDATA%\\pdf_en\\config.json (zmieniane też z menu w zasobniku)."""
from __future__ import annotations

import json
import logging
import os
import threading

log = logging.getLogger(__name__)

APP_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "pdf_en")
CONFIG_PATH = os.path.join(APP_DIR, "config.json")

DEFAULTS: dict = {
    "enabled": True,
    # tłumaczenie po najechaniu: "auto" (kursor zatrzymany), "ctrl" (z wciśniętym Ctrl), "off"
    "hover_mode": "auto",
    "hover_delay_ms": 700,
    "selection": True,               # tłumaczenie zaznaczonego tekstu
    "all_apps": False,               # False = tylko programy z listy poniżej
    "target_processes": ["pdfxcview.exe", "pdfxedit.exe"],
    "translator": "google",          # google | deepl | mymemory
    "deepl_api_key": "",
    "tts_engine": "auto",            # auto (Edge, a offline Windows) | edge | windows
    "accent": "us",                  # domyślny akcent dla "wolno" i autoodczytu
    "voice_us": "en-US-AriaNeural",
    "voice_uk": "en-GB-SoniaNeural",
    "windows_voice": "",             # fragment nazwy, np. "Zira"
    "slow_rate": "-40%",
    "auto_speak": False,             # czytaj automatycznie po pokazaniu dymka
    "restore_clipboard": True,       # przywróć schowek po skopiowaniu zaznaczenia
    "max_selection_chars": 1500,
    "max_ipa_words": 25,
    "online_dictionary": True,       # IPA brytyjska z dictionaryapi.dev
    "theme": "light",                # light | dark
    "font_size": 11,
}


class Config:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._data = dict(DEFAULTS)
        self.reload()

    def reload(self) -> None:
        data = dict(DEFAULTS)
        try:
            with open(CONFIG_PATH, encoding="utf-8") as f:
                user = json.load(f)
            data.update({k: v for k, v in user.items() if k in DEFAULTS})
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            log.exception("Uszkodzony %s - używam domyślnych", CONFIG_PATH)
            return  # nie nadpisujemy pliku, który użytkownik właśnie poprawia
        with self._lock:
            self._data = data
        self.save()  # dopisuje nowe klucze, żeby było co edytować

    def get(self, key: str, default=None):
        with self._lock:
            return self._data.get(key, default)

    def set(self, key: str, value) -> None:
        with self._lock:
            self._data[key] = value
        self.save()

    def save(self) -> None:
        os.makedirs(APP_DIR, exist_ok=True)
        with self._lock:
            data = json.dumps(self._data, ensure_ascii=False, indent=2)
        tmp = CONFIG_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(data)
        os.replace(tmp, CONFIG_PATH)

    def is_target(self, process_name: str) -> bool:
        if not process_name:
            return False
        if self.get("all_apps"):
            return True
        return process_name in {p.lower() for p in self.get("target_processes", [])}
