"""Main application: watches the mouse over a PDF viewer (PDF-XChange, Acrobat Reader,
Foxit, SumatraPDF...), grabs the text (the selection via Ctrl+C, or the word under the
cursor via OCR) and shows the popup."""
from __future__ import annotations

import logging
import math
import os
import queue
import re
import threading
import time
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor

from . import desktop, winapi
from .config import APP_DIR, CONFIG_PATH, Config, resolve_theme
from .offline import DiskCache, OfflineEngine
from .phonetics import Phonetics
from .popup import Popup, PopupState
from .settings_ui import SettingsWindow
from .speech import (
    EDGE_VOICES_EXTRA,
    EDGE_VOICES_UK,
    EDGE_VOICES_US,
    Speech,
    list_windows_voices,
)
from .translate import Translator, clean_selection

log = logging.getLogger(__name__)

PKG_DIR = os.path.dirname(os.path.abspath(__file__))
DICT_PATH = os.path.join(PKG_DIR, "data", "cmudict.dict")
WORD_RE = re.compile(r"[A-Za-z]+(?:['’\-][A-Za-z]+)*")


class App:
    def __init__(self, quit_event_name: str | None = None, show_toast: bool = True) -> None:
        self.cfg = Config()
        self.show_toast = show_toast
        self.quit_event = winapi.NamedEvent(quit_event_name) if quit_event_name else None
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("PDF EN→PL")
        self.root.report_callback_exception = (
            lambda *exc: log.error("UI error", exc_info=exc))
        self.q: queue.Queue = queue.Queue()
        self.pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="work")
        self.clip_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="clip")
        self._clipboard: winapi.Clipboard | None = None
        self.offline = OfflineEngine()
        self.disk_cache = DiskCache()
        self.translator = Translator(self.cfg, offline=self.offline, disk_cache=self.disk_cache)
        self.phon = Phonetics(DICT_PATH)
        self.speech = Speech(self.cfg)
        winapi.set_app_dark_mode(resolve_theme(self.cfg.get("theme", "auto")))
        self.popup = Popup(self.root, self.cfg, self)
        self.settings_ui = SettingsWindow(
            self.root,
            self.cfg,
            self.speech,
            on_apply=self._on_settings_applied,
            offline=self.offline,
        )
        self.ocr = None
        try:
            from .ocr import Ocr
            self.ocr = Ocr("en-US")
        except Exception:  # noqa: BLE001
            log.exception("OCR unavailable - only selection translation will work")
        self.req = 0
        self.selection_pending = False
        self._selection_req = 0
        self.synthetic_until = 0.0  # ignore our own Ctrl+C in hover=ctrl mode
        self.monitor = InputMonitor(self)
        self.tray = Tray(self)

    # --- main loop -------------------------------------------------------
    def run(self) -> None:
        self.monitor.start()
        self.tray.start()
        self.pool.submit(self._warm_up)
        if self.quit_event is not None:
            self.quit_event.reset()  # a stale signal must not close a fresh instance
            threading.Thread(target=self._wait_for_quit, daemon=True, name="quit").start()
        if desktop.autostart_enabled():
            desktop.set_autostart(True)  # refresh the command after an update/move
        if self.show_toast:
            self.root.after(300, lambda: desktop.show_toast(
                self.root, True, self.cfg.get("theme", "auto")))
        self.root.after(30, self._pump)
        log.info("Started. Settings: %s", CONFIG_PATH)
        self.root.mainloop()
        self.tray.stop()  # otherwise a "dead" icon stays in the tray

    def _wait_for_quit(self) -> None:
        """Clicking the desktop icon while the app is running sets this event."""
        if self.quit_event.wait():
            log.info("Quit signal received from another instance")
            self.post("quit")

    def _warm_up(self) -> None:
        """Prepares offline indexes/model and (when online) opens HTTPS connections up front."""
        try:
            if self.offline.dictionary.available():
                self.offline.dictionary._ensure_indexes()
        except Exception as e:  # noqa: BLE001
            log.debug("Offline dictionary warm-up skipped: %s", e)

        if self.cfg.get("offline_mode") or self.cfg.get("translator") == "offline":
            try:
                if self.offline.neural.available():
                    self.offline.neural._ensure_loaded()
            except Exception as e:  # noqa: BLE001
                log.warning("Offline neural model warm-up failed: %s", e)
            return

        try:
            self.translator.translate("hello")
            if self.cfg.get("online_dictionary", True):
                self.phon.online("hello")
        except Exception as e:  # noqa: BLE001
            log.warning("No connection to the translator at startup: %s", e)

    def post(self, kind: str, *args) -> None:
        self.q.put((kind, args))

    def _pump(self) -> None:
        try:
            while True:
                kind, args = self.q.get_nowait()
                getattr(self, f"_on_{kind}")(*args)
        except queue.Empty:
            pass
        except Exception:  # noqa: BLE001
            log.exception("Event handler error")
        self._auto_hide()
        self.root.after(30, self._pump)

    def _auto_hide(self) -> None:
        p = self.popup
        if not p.visible:
            return
        if not self.cfg.get("enabled"):
            p.hide()
            return
        x, y = winapi.cursor_pos()
        s = p.geo.scale
        if p.mode == "hover":
            l, t, r, b = p.geo.anchor
            m = int(14 * s)
            if not p.contains(x, y, int(6 * s)) and not (l - m <= x <= r + m and t - m <= y <= b + m):
                p.hide()
        elif p.mode == "selection":
            # switching to another program (Alt+Tab etc.) hides the selection popup
            fg = winapi.foreground_window()
            if fg and fg != p.hwnd and not self.cfg.is_target(winapi.window_process(fg)):
                p.hide()

    # --- events from the mouse monitor -----------------------------------
    def _on_escape(self) -> None:
        if self.popup.visible:
            self.popup.hide()
            self.speech.stop()

    def _on_click_outside(self, pos) -> None:
        if self.popup.visible and not self.popup.contains(*pos):
            self.popup.hide()

    def _on_hover(self, pos) -> None:
        if self.ocr is None or self.selection_pending:
            return
        if self.popup.visible and self.popup.mode == "selection":
            return
        self.req += 1
        req = self.req
        log.debug("hover req=%d pos=%s", req, pos)
        fut = self.pool.submit(self.ocr.word_at, *pos)
        fut.add_done_callback(lambda f: self.post("hover_hit", req, pos, _result(f)))

    def _on_hover_hit(self, req, pos, hit) -> None:
        log.debug("hover_hit req=%d/%d hit=%s", req, self.req, hit)
        if req != self.req or hit is None or isinstance(hit, Exception):
            if isinstance(hit, Exception):
                log.warning("OCR: %s", hit)
            return
        x, y = winapi.cursor_pos()
        l, t, r, b = hit.rect
        m = int(12 * winapi.monitor_scale(x, y))
        if not (l - m <= x <= r + m and t - m <= y <= b + m):
            return  # the cursor has already moved elsewhere
        p = self.popup
        if p.visible and p.mode == "hover" and p.state and p.state.text == hit.word \
                and p.geo.anchor == hit.rect:
            return
        self._show(hit.word, hit.rect, "hover", req)

    def _on_selection(self, pos, press_pos) -> None:
        self.req += 1
        req = self.req
        log.debug("selection req=%d pos=%s press=%s", req, pos, press_pos)
        self.selection_pending = True
        self._selection_req = req
        restore = bool(self.cfg.get("restore_clipboard", True))

        def job():
            time.sleep(0.12)  # let the program finish selecting (e.g. a double-click)
            t0 = time.monotonic()
            while winapi.any_modifier_down() and time.monotonic() - t0 < 1.5:
                time.sleep(0.02)  # Shift+click: wait for the key to be released
            if winapi.any_modifier_down() or req != self.req:
                return None
            fg = winapi.foreground_window()
            if not self.cfg.is_target(winapi.window_process(fg)):
                return None
            if self._clipboard is None:
                self._clipboard = winapi.Clipboard()
            self.synthetic_until = time.monotonic() + 0.8
            return self._clipboard.copy_selection(restore=restore)

        fut = self.clip_pool.submit(job)
        fut.add_done_callback(
            lambda f: self.post("selection_text", req, pos, press_pos, _result(f)))

    def _on_selection_text(self, req, pos, press_pos, text) -> None:
        if req == self._selection_req:
            self.selection_pending = False
        if req != self.req or not text or isinstance(text, Exception):
            if isinstance(text, Exception):
                log.warning("Copying the selection failed: %s", text)
            return
        text = clean_selection(text)
        if not WORD_RE.search(text):
            return
        if WORD_RE.fullmatch(text) and text[0].islower() and not text.islower():
            text = text.lower()  # PDF-XChange sometimes copies e.g. "methOdology"
        limit = int(self.cfg.get("max_selection_chars", 1500))
        if len(text) > limit:
            text = text[:limit].rsplit(" ", 1)[0] + " …"
        s = winapi.monitor_scale(*pos)
        x1, y1 = press_pos
        x2, y2 = pos
        anchor = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2) + int(10 * s))
        self._show(text, anchor, "selection", req)

    # --- lookups and results ---------------------------------------------
    def _show(self, text: str, anchor, mode: str, req: int) -> None:
        is_word = bool(WORD_RE.fullmatch(text)) and len(text) <= 45
        state = PopupState(text=text, is_word=is_word)
        self.popup.show(state, anchor, mode)
        fut = self.pool.submit(self.translator.translate, text)
        fut.add_done_callback(lambda f: self.post("translation", req, _result(f)))
        fut2 = self.pool.submit(self._phonetics_job, text, is_word)
        fut2.add_done_callback(lambda f: self.post("phonetics", req, _result(f)))
        if self.cfg.get("auto_speak"):
            self.speak(self.cfg.get("accent", "us"), False)
        elif len(text) <= 200:
            self.speech.prefetch(text)  # so that clicking "▶" plays immediately

    def _phonetics_job(self, text: str, is_word: bool):
        offline = self.phon.ipa_text(text, int(self.cfg.get("max_ipa_words", 25)))
        online = None
        if is_word and self.cfg.get("online_dictionary", True) and not self.cfg.get("offline_mode"):
            online = self.phon.online(text)  # None => the offline IPA is used
        return offline, online

    def _on_translation(self, req, result) -> None:
        st = self.popup.state
        log.debug("translation req=%d/%d visible=%s result=%r", req, self.req,
                  self.popup.visible, result)
        if req != self.req or st is None or not self.popup.visible:
            return
        if isinstance(result, Exception):
            st.error = f"Nie udało się przetłumaczyć: {result}"
        else:
            st.translation = result
        self.popup.render()

    def _on_phonetics(self, req, result) -> None:
        st = self.popup.state
        log.debug("phonetics req=%d/%d result=%r", req, self.req, result)
        if req != self.req or st is None or not self.popup.visible:
            return
        st.phon_loading = False
        if not isinstance(result, Exception):
            st.ipa_offline, st.online = result
        self.popup.render()

    # --- popup actions ---------------------------------------------------
    def speak(self, accent: str, slow: bool) -> None:
        if self.popup.state:
            self.speech.say(self.popup.state.text, accent, slow)

    def close_popup(self) -> None:
        self.popup.hide()
        self.speech.stop()

    def open_settings(self) -> None:
        self.settings_ui.show()

    # --- tray menu actions -----------------------------------------------
    def _on_open_settings(self) -> None:
        self.settings_ui.show()

    def _on_settings_applied(self) -> None:
        self._on_theme_changed()
        self.tray.update_icon()

    def _on_enabled_changed(self) -> None:
        self.tray.update_icon()

    def _on_theme_changed(self) -> None:
        winapi.set_app_dark_mode(resolve_theme(self.cfg.get("theme", "auto")))
        self.popup.rebuild_theme()
        self.settings_ui.refresh_theme(sync_from_cfg=True)
        self.speech.reset_backoff()
        self.translator.reset_backoff()

    def _on_quit(self) -> None:
        self.monitor.stop()
        self.speech.shutdown()
        self.disk_cache.close()
        self.popup.hide()
        self.settings_ui.close()
        self.pool.shutdown(wait=False)
        self.clip_pool.shutdown(wait=False)
        self.root.quit()

    def _on_shortcut_created(self, path) -> None:
        log.info("Desktop shortcut: %s", path)


def _result(fut):
    try:
        return fut.result()
    except Exception as e:  # noqa: BLE001
        return e


class InputMonitor(threading.Thread):
    """Polls the mouse state every 15 ms (no global hooks): detects the end of a drag
    or a double-click in a PDF viewer, and the cursor resting over text."""

    def __init__(self, app: App) -> None:
        super().__init__(daemon=True, name="input")
        self.app = app
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        app, cfg = self.app, self.app.cfg
        prev_lb = prev_esc = prev_ctrl = False
        press = None
        last_up_t, last_up_pos = 0.0, (0, 0)
        last_pos, still_since, hover_done = None, time.monotonic(), False
        while not self._stop.wait(0.015):
            try:
                now = time.monotonic()
                pos = winapi.cursor_pos()
                lb = winapi.key_down(winapi.VK_LBUTTON)
                enabled = cfg.get("enabled")

                esc = winapi.key_down(winapi.VK_ESCAPE)
                if esc and not prev_esc:
                    app.post("escape")
                prev_esc = esc

                if lb and not prev_lb:
                    press = (pos, now)
                elif not lb and prev_lb and press is not None:
                    if enabled:
                        last_up_t, last_up_pos = self._released(press[0], pos, now,
                                                                last_up_t, last_up_pos)
                    press = None
                prev_lb = lb

                if pos != last_pos:
                    last_pos, still_since, hover_done = pos, now, False
                mode = cfg.get("hover_mode", "auto")
                ctrl = winapi.key_down(winapi.VK_CONTROL)
                if mode == "ctrl" and ctrl and not prev_ctrl:
                    hover_done = False
                prev_ctrl = ctrl
                if not enabled or hover_done or lb or mode == "off" or now < app.synthetic_until:
                    continue
                if mode == "auto":
                    ready = (now - still_since >= cfg.get("hover_delay_ms", 700) / 1000
                             and not winapi.any_modifier_down())
                else:
                    ready = ctrl and now - still_since >= 0.12 and not (
                        winapi.key_down(winapi.VK_SHIFT) or winapi.key_down(winapi.VK_MENU))
                if ready:
                    hover_done = True
                    self._hover(pos)
            except Exception:  # noqa: BLE001
                log.exception("Mouse monitor error")
                time.sleep(0.5)

    def _target_window_at(self, pos):
        hwnd = winapi.root_window_at(*pos)
        if not hwnd or hwnd == self.app.popup.hwnd:
            return None
        if not self.app.cfg.is_target(winapi.window_process(hwnd)):
            return None
        return hwnd

    def _is_target_at(self, pos) -> bool:
        return self._target_window_at(pos) is not None

    def _hover(self, pos) -> None:
        if self.app.popup.contains(*pos):
            return
        if self._is_target_at(pos):
            self.app.post("hover", pos)

    def _released(self, press_pos, pos, now, last_up_t, last_up_pos):
        app = self.app
        if app.popup.contains(*press_pos):
            return last_up_t, last_up_pos  # clicks inside the popup are handled by Tk
        app.post("click_outside", pos)
        if not app.cfg.get("selection"):
            return now, pos
        hwnd = self._target_window_at(press_pos)
        if not hwnd or not winapi.is_in_client_area(hwnd, *press_pos):
            return now, pos
        s = winapi.monitor_scale(*pos)
        is_drag = math.dist(press_pos, pos) >= 6 * s
        is_double = (now - last_up_t <= winapi.double_click_time()
                     and math.dist(pos, last_up_pos) <= 6 * s)
        if is_drag or is_double:
            app.post("selection", pos, press_pos)
        return now, pos


class Tray:
    """System tray icon and menu (the menu labels are Polish: that is the app's UI)."""

    def __init__(self, app: App) -> None:
        self.app = app
        self.icon = None

    def start(self) -> None:
        import pystray
        from pystray import Menu, MenuItem as Item

        cfg = self.app.cfg

        def setter(key, value, post=None):
            def f(icon, item):
                cfg.set(key, value)
                if post:
                    self.app.post(post)
            return f

        def toggle(key, post=None):
            def f(icon, item):
                cfg.set(key, not cfg.get(key))
                if post:
                    self.app.post(post)
            return f

        def is_(key, value):
            return lambda item: cfg.get(key) == value

        def radio(text, key, value, post=None):
            return Item(text, setter(key, value, post), checked=is_(key, value), radio=True)

        def open_file(path: str):
            def f(icon, item):
                try:
                    if os.path.exists(path):
                        os.startfile(path)
                except OSError:
                    log.exception("Could not open %s", path)
            return f

        win_voice_items = [radio("Automatyczny (domyślny)", "windows_voice", "",
                                 post="settings_applied")]
        for name, lang in list_windows_voices():
            win_voice_items.append(radio(f"{name} ({lang})", "windows_voice", name,
                                         post="settings_applied"))

        menu = Menu(
            Item("Włączony", toggle("enabled", post="enabled_changed"),
                 checked=lambda i: cfg.get("enabled"), default=True),
            Item("Ustawienia i głosy…", lambda icon, item: self.app.post("open_settings")),
            Menu.SEPARATOR,
            Item("Po najechaniu kursorem", Menu(
                radio("Automatycznie (po zatrzymaniu kursora)", "hover_mode", "auto"),
                radio("Tylko z wciśniętym Ctrl", "hover_mode", "ctrl"),
                radio("Wyłączone", "hover_mode", "off"))),
            Item("Tłumacz zaznaczony tekst", toggle("selection"),
                 checked=lambda i: cfg.get("selection")),
            Item("Wymowa i głosy", Menu(
                radio("Automatycznie (Edge online, Windows offline)", "tts_engine", "auto",
                      post="settings_applied"),
                radio("Tylko Edge (neuralny, online)", "tts_engine", "edge",
                      post="settings_applied"),
                radio("Tylko głos Windows (offline)", "tts_engine", "windows",
                      post="settings_applied"),
                Menu.SEPARATOR,
                Item("Głos US (Edge)", Menu(*(
                    radio(lbl, "voice_us", val, post="settings_applied")
                    for val, lbl in EDGE_VOICES_US))),
                Item("Głos UK (Edge)", Menu(*(
                    radio(lbl, "voice_uk", val, post="settings_applied")
                    for val, lbl in EDGE_VOICES_UK))),
                Item("Dodatkowy głos (Edge)", Menu(*(
                    radio(lbl, "voice_extra", val, post="settings_applied")
                    for val, lbl in EDGE_VOICES_EXTRA))),
                Item("Głos Windows (offline)", Menu(*win_voice_items)),
                Menu.SEPARATOR,
                radio("Wolno: akcent amerykański (US)", "accent", "us", post="settings_applied"),
                radio("Wolno: akcent brytyjski (UK)", "accent", "uk", post="settings_applied"),
                radio("Wolno: dodatkowy głos", "accent", "extra", post="settings_applied"),
                Menu.SEPARATOR,
                Item("Czytaj automatycznie", toggle("auto_speak"),
                     checked=lambda i: cfg.get("auto_speak")))),
            Item("Tłumacz", Menu(
                radio("Google (bez klucza, fallback offline)", "translator", "google",
                      post="settings_applied"),
                radio("Offline (słownik + model lokalny)", "translator", "offline",
                      post="settings_applied"),
                radio("DeepL (klucz w ustawieniach)", "translator", "deepl",
                      post="settings_applied"),
                radio("MyMemory", "translator", "mymemory", post="settings_applied"))),
            Item("Tryb całkowicie offline (bez sieci)",
                 toggle("offline_mode", post="settings_applied"),
                 checked=lambda i: cfg.get("offline_mode")),
            Item("Motyw aplikacji", Menu(
                radio("Systemowy (Windows)", "theme", "auto", post="theme_changed"),
                radio("Ciemny (Dark)", "theme", "dark", post="theme_changed"),
                radio("Jasny (Light)", "theme", "light", post="theme_changed"))),
            Item("Działaj we wszystkich programach", toggle("all_apps"),
                 checked=lambda i: cfg.get("all_apps")),
            Item("Uruchamiaj z Windows",
                 lambda icon, item: desktop.set_autostart(not desktop.autostart_enabled()),
                 checked=lambda i: desktop.autostart_enabled()),
            Item("Utwórz ikonę na pulpicie (włącz/wyłącz)", self._shortcut),
            Menu.SEPARATOR,
            Item("Otwórz ustawienia (config.json)", open_file(CONFIG_PATH)),
            Item("Wczytaj ustawienia ponownie", lambda icon, item: (
                cfg.reload(), self.app.post("settings_applied"))),
            Item("Otwórz log", open_file(os.path.join(APP_DIR, "app.log"))),
            Menu.SEPARATOR,
            Item("Zakończ", self._quit),
        )
        enabled = bool(cfg.get("enabled", True))
        offline_mode = bool(cfg.get("offline_mode", False))
        self.icon = pystray.Icon(
            "pdf_en",
            desktop.make_icon(enabled=enabled),
            self._tooltip(enabled, offline_mode),
            menu,
        )
        self._thread = threading.Thread(target=self.icon.run, daemon=True, name="tray")
        self._thread.start()

    @staticmethod
    def _tooltip(enabled: bool, offline_mode: bool = False) -> str:
        if not enabled:
            return "PDF EN→PL (wstrzymany)"
        if offline_mode:
            return "PDF EN→PL: tryb offline (bez sieci)"
        return "PDF EN→PL: tłumaczenie i wymowa"

    def update_icon(self) -> None:
        if self.icon is None:
            return
        enabled = bool(self.app.cfg.get("enabled", True))
        offline_mode = bool(self.app.cfg.get("offline_mode", False))
        try:
            self.icon.icon = desktop.make_icon(enabled=enabled)
            self.icon.title = self._tooltip(enabled, offline_mode)
        except Exception:  # noqa: BLE001
            pass

    def stop(self) -> None:
        if self.icon is not None:
            try:
                self.icon.stop()
            except Exception:  # noqa: BLE001 - already stopped
                pass
            self._thread.join(timeout=2)
            self.icon = None

    def _quit(self, icon, item) -> None:
        self.app.post("quit")

    def _shortcut(self, icon, item) -> None:
        try:
            path = desktop.create_desktop_shortcut()
            icon.notify("Kliknij ją, aby włączyć lub wyłączyć tłumacza.",
                        "Ikona PDF EN-PL jest na pulpicie")
            self.app.post("shortcut_created", path)
        except Exception:  # noqa: BLE001
            log.exception("Could not create the desktop shortcut")
