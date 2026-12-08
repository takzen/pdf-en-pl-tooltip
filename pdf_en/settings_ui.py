"""Settings & Voices window (Tkinter) with full Light / Dark / System theme support."""
from __future__ import annotations

import logging
import threading
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from . import desktop, winapi
from .config import resolve_theme
from .offline import OfflineEngine
from .speech import (
    EDGE_VOICES_EXTRA,
    EDGE_VOICES_UK,
    EDGE_VOICES_US,
    list_windows_voices,
    normalize_slow_rate,
)

log = logging.getLogger(__name__)

UI_THEMES = {
    "light": dict(
        bg="#F6F8FA",
        card="#FFFFFF",
        border="#D0D7DE",
        fg="#1F2328",
        muted="#656D76",
        input_bg="#FFFFFF",
        input_fg="#1F2328",
        btn="#EEF1F4",
        btn_hover="#DCE3EA",
        btn_fg="#1F2328",
        accent="#2563EB",
        accent_hover="#1D4ED8",
        accent_fg="#FFFFFF",
        tab_bg="#E8ECF0",
        select_bg="#DBEAFE",
        select_fg="#1E3A8A",
    ),
    "dark": dict(
        bg="#161B22",
        card="#1F242C",
        border="#30363D",
        fg="#E6EDF3",
        muted="#9AA3AD",
        input_bg="#0D1117",
        input_fg="#E6EDF3",
        btn="#2C333C",
        btn_hover="#3A434E",
        btn_fg="#E6EDF3",
        accent="#2563EB",
        accent_hover="#3B82F6",
        accent_fg="#FFFFFF",
        tab_bg="#161B22",
        select_bg="#1E3A5F",
        select_fg="#E6EDF3",
    ),
}

THEME_CHOICES = (
    ("auto", "Systemowy (Windows)"),
    ("dark", "Ciemny (Dark)"),
    ("light", "Jasny (Light)"),
)

ENGINE_CHOICES = (
    ("auto", "Automatyczny (Edge online, Windows offline)"),
    ("edge", "Tylko Edge (neuralny, online)"),
    ("windows", "Tylko Windows (offline)"),
)

ACCENT_CHOICES = (
    ("us", "Amerykański (US)"),
    ("uk", "Brytyjski (UK)"),
    ("extra", "Dodatkowy głos"),
)

HOVER_CHOICES = (
    ("auto", "Automatycznie (po zatrzymaniu kursora)"),
    ("ctrl", "Tylko z wciśniętym Ctrl"),
    ("off", "Wyłączone"),
)

TRANSLATOR_CHOICES = (
    ("google", "Google Translate (online + fallback offline)"),
    ("offline", "Offline (słownik + model lokalny)"),
    ("deepl", "DeepL (wymaga klucza API)"),
    ("mymemory", "MyMemory (zapasowy)"),
)

SLOW_RATES = ("-20%", "-30%", "-40%", "-50%", "-60%")


class SettingsWindow:
    """Modal-like settings & voice audition window that adapts to Light and Dark mode."""

    def __init__(self, root: tk.Tk, cfg, speech, on_apply, offline: OfflineEngine | None = None) -> None:
        self.root = root
        self.cfg = cfg
        self.speech = speech
        self.on_apply = on_apply
        self.offline = offline if offline is not None else OfflineEngine()
        self.win: tk.Toplevel | None = None
        self._pos: tuple[int, int] | None = None
        self._vars: dict[str, tk.Variable] = {}
        self._win_voices: list[tuple[str, str]] = []
        self._status_label: tk.Label | None = None
        self._offline_label: tk.Label | None = None
        self._downloading_offline = False

    def show(self) -> None:
        if self.win is not None and self.win.winfo_exists():
            self.win.deiconify()
            self.win.lift()
            self.win.focus_force()
            return
        self._win_voices = list_windows_voices()
        self._pos = None
        self._init_vars()
        self._build(tab_index=0)

    def close(self) -> None:
        if self.win is not None and self.win.winfo_exists():
            self.win.destroy()
        self.win = None
        self._pos = None

    def refresh_theme(self, sync_from_cfg: bool = False) -> None:
        if self.win is None or not self.win.winfo_exists():
            return
        nb = getattr(self, "_nb", None)
        idx = nb.index(nb.select()) if nb is not None else 0
        try:
            self._pos = (self.win.winfo_x(), self.win.winfo_y())
        except tk.TclError:
            self._pos = None
        if sync_from_cfg:
            self._init_vars()
        self.win.destroy()
        self.win = None
        self._build(tab_index=idx)

    # --- state variables -------------------------------------------------
    def _init_vars(self) -> None:
        c, r = self.cfg, self.root
        self._vars = {
            "theme": tk.StringVar(r, value=c.get("theme", "auto")),
            "font_size": tk.IntVar(r, value=int(c.get("font_size", 11))),
            "enabled": tk.BooleanVar(r, value=bool(c.get("enabled", True))),
            "all_apps": tk.BooleanVar(r, value=bool(c.get("all_apps", False))),
            "autostart": tk.BooleanVar(r, value=desktop.autostart_enabled()),
            "target_processes": tk.StringVar(
                r, value=", ".join(c.get("target_processes", []))
            ),
            "tts_engine": tk.StringVar(r, value=c.get("tts_engine", "auto")),
            "voice_us": tk.StringVar(r, value=c.get("voice_us", "en-US-AriaNeural")),
            "voice_uk": tk.StringVar(r, value=c.get("voice_uk", "en-GB-SoniaNeural")),
            "voice_extra": tk.StringVar(r, value=c.get("voice_extra", "")),
            "windows_voice": tk.StringVar(r, value=c.get("windows_voice", "")),
            "accent": tk.StringVar(r, value=c.get("accent", "us")),
            "slow_rate": tk.StringVar(r, value=normalize_slow_rate(c.get("slow_rate", "-40%"))),
            "auto_speak": tk.BooleanVar(r, value=bool(c.get("auto_speak", False))),
            "offline_mode": tk.BooleanVar(r, value=bool(c.get("offline_mode", False))),
            "translator": tk.StringVar(r, value=c.get("translator", "google")),
            "deepl_api_key": tk.StringVar(r, value=c.get("deepl_api_key", "")),
            "hover_mode": tk.StringVar(r, value=c.get("hover_mode", "auto")),
            "hover_delay_ms": tk.IntVar(r, value=int(c.get("hover_delay_ms", 700))),
            "selection": tk.BooleanVar(r, value=bool(c.get("selection", True))),
            "restore_clipboard": tk.BooleanVar(r, value=bool(c.get("restore_clipboard", True))),
            "online_dictionary": tk.BooleanVar(r, value=bool(c.get("online_dictionary", True))),
        }

    def _theme_dict(self) -> tuple[str, dict]:
        resolved = resolve_theme(self._vars["theme"].get())
        return resolved, UI_THEMES[resolved]

    # --- UI construction -------------------------------------------------
    def _build(self, tab_index: int = 0) -> None:
        resolved, t = self._theme_dict()
        win = tk.Toplevel(self.root)
        self.win = win
        win.title("Ustawienia — PDF EN→PL")
        win.resizable(False, False)
        win.configure(bg=t["bg"])
        win.protocol("WM_DELETE_WINDOW", self.close)
        try:
            win.iconbitmap(desktop.ensure_ico())
        except Exception:  # noqa: BLE001
            pass

        self._apply_ttk_style(win, t)
        win.update_idletasks()
        winapi.set_window_dark_mode(win.winfo_id(), resolved == "dark")

        f_title = tkfont.Font(family="Segoe UI", size=12, weight="bold")
        f_body = tkfont.Font(family="Segoe UI", size=10)
        f_small = tkfont.Font(family="Segoe UI", size=9)
        self._fonts = (f_title, f_body, f_small)

        outer = tk.Frame(win, bg=t["bg"], padx=14, pady=12)
        outer.pack(fill="both", expand=True)

        header = tk.Frame(outer, bg=t["bg"])
        header.pack(fill="x", pady=(0, 10))
        tk.Label(
            header, text="PDF EN→PL — Ustawienia", bg=t["bg"], fg=t["fg"], font=f_title
        ).pack(side="left")
        tk.Label(
            header,
            text="Motyw: Ciemny" if resolved == "dark" else "Motyw: Jasny",
            bg=t["bg"],
            fg=t["muted"],
            font=f_small,
        ).pack(side="right")

        nb = ttk.Notebook(outer, style="PdfEn.TNotebook")
        nb.pack(fill="both", expand=True)
        self._nb = nb

        tab_app = tk.Frame(nb, bg=t["card"], padx=14, pady=12)
        tab_voices = tk.Frame(nb, bg=t["card"], padx=14, pady=12)
        tab_tr = tk.Frame(nb, bg=t["card"], padx=14, pady=12)
        nb.add(tab_app, text=" Wygląd i aplikacja ")
        nb.add(tab_voices, text=" Głosy i wymowa ")
        nb.add(tab_tr, text=" Tłumaczenie ")
        nb.select(tab_index)

        self._build_app_tab(tab_app, t, f_body, f_small)
        self._build_voices_tab(tab_voices, t, f_body, f_small)
        self._build_translation_tab(tab_tr, t, f_body, f_small)

        # bottom bar
        foot = tk.Frame(outer, bg=t["bg"])
        foot.pack(fill="x", pady=(12, 0))
        self._status_label = tk.Label(foot, text="", bg=t["bg"], fg=t["muted"], font=f_small)
        self._status_label.pack(side="left")

        self._button(foot, "Anuluj", t, self.close, side="right")
        self._button(foot, "Zastosuj", t, lambda: self._save(close_after=False), side="right")
        self._button(
            foot, "Zapisz", t, lambda: self._save(close_after=True), accent=True, side="right"
        )

        # keep previous position on theme rebuild, otherwise center on primary work area
        win.update_idletasks()
        w, h = win.winfo_reqwidth(), win.winfo_reqheight()
        wl, wt, wr, wb = winapi.primary_work_area()
        if self._pos is not None:
            px, py = self._pos
            x = max(wl, min(px, max(wl, wr - w)))
            y = max(wt, min(py, max(wt, wb - h)))
        else:
            x = wl + max(0, (wr - wl - w) // 2)
            y = wt + max(0, (wb - wt - h) // 2)
        win.geometry(f"{w}x{h}+{x}+{y}")
        win.lift()
        win.focus_force()

    def _apply_ttk_style(self, win: tk.Toplevel, t: dict) -> None:
        style = ttk.Style(win)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("PdfEn.TNotebook", background=t["bg"], borderwidth=0, tabmargins=[0, 0, 0, 0])
        style.configure(
            "PdfEn.TNotebook.Tab",
            background=t["tab_bg"],
            foreground=t["muted"],
            padding=[10, 6],
            borderwidth=0,
        )
        style.map(
            "PdfEn.TNotebook.Tab",
            background=[("selected", t["card"])],
            foreground=[("selected", t["fg"])],
        )
        style.configure(
            "PdfEn.TCombobox",
            fieldbackground=t["input_bg"],
            background=t["btn"],
            foreground=t["input_fg"],
            arrowcolor=t["fg"],
            bordercolor=t["border"],
            lightcolor=t["border"],
            darkcolor=t["border"],
            selectbackground=t["select_bg"],
            selectforeground=t["select_fg"],
        )
        style.map(
            "PdfEn.TCombobox",
            fieldbackground=[("readonly", t["input_bg"])],
            foreground=[("readonly", t["input_fg"])],
            background=[("active", t["btn_hover"])],
        )
        win.option_add("*TCombobox*Listbox.background", t["card"])
        win.option_add("*TCombobox*Listbox.foreground", t["fg"])
        win.option_add("*TCombobox*Listbox.selectBackground", t["select_bg"])
        win.option_add("*TCombobox*Listbox.selectForeground", t["select_fg"])

    def _build_app_tab(self, parent: tk.Frame, t: dict, f_body, f_small) -> None:
        row = 0
        self._label(parent, "Motyw aplikacji:", row, t, f_body)
        cb_theme = self._mapped_combo(
            parent, self._vars["theme"], THEME_CHOICES, t, f_body, width=28,
            on_select=lambda: self._on_theme_preview(),
        )
        cb_theme.grid(row=row, column=1, sticky="w", pady=5)
        row += 1

        self._label(parent, "Rozmiar czcionki dymka:", row, t, f_body)
        font_box = tk.Frame(parent, bg=t["card"])
        font_box.grid(row=row, column=1, sticky="w", pady=5)
        sp = tk.Spinbox(
            font_box,
            from_=9,
            to=18,
            width=5,
            textvariable=self._vars["font_size"],
            bg=t["input_bg"],
            fg=t["input_fg"],
            buttonbackground=t["btn"],
            insertbackground=t["fg"],
            highlightthickness=1,
            highlightbackground=t["border"],
            relief="flat",
            font=f_body,
        )
        sp.pack(side="left")
        tk.Label(font_box, text="pt", bg=t["card"], fg=t["muted"], font=f_small).pack(
            side="left", padx=(6, 0)
        )
        row += 1

        self._check(parent, "Tłumacz włączony", self._vars["enabled"], row, t, f_body)
        row += 1
        self._check(
            parent, "Działaj we wszystkich programach", self._vars["all_apps"], row, t, f_body
        )
        row += 1
        self._check(parent, "Uruchamiaj razem z Windows", self._vars["autostart"], row, t, f_body)
        row += 1

        self._label(parent, "Dodatkowe programy (.exe):", row, t, f_body)
        self._entry(parent, self._vars["target_processes"], t, f_body, width=32).grid(
            row=row, column=1, sticky="we", pady=5
        )
        row += 1
        tk.Label(
            parent,
            text="Po przecinku, np. msedge.exe, chrome.exe",
            bg=t["card"],
            fg=t["muted"],
            font=f_small,
        ).grid(row=row, column=1, sticky="w", pady=(0, 8))
        row += 1

        btn_row = tk.Frame(parent, bg=t["card"])
        btn_row.grid(row=row, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self._button(btn_row, "Utwórz ikonę na pulpicie", t, self._create_shortcut, side="left")

    def _build_voices_tab(self, parent: tk.Frame, t: dict, f_body, f_small) -> None:
        row = 0
        self._label(parent, "Silnik wymowy:", row, t, f_body)
        self._mapped_combo(parent, self._vars["tts_engine"], ENGINE_CHOICES, t, f_body, width=34).grid(
            row=row, column=1, columnspan=2, sticky="w", pady=4
        )
        row += 1

        self._label(parent, "Głos US (Edge):", row, t, f_body)
        us_choices = self._with_custom(EDGE_VOICES_US, self._vars["voice_us"].get())
        self._mapped_combo(parent, self._vars["voice_us"], us_choices, t, f_body, width=28).grid(
            row=row, column=1, sticky="w", pady=4
        )
        self._test_btn(
            parent, row, t,
            lambda: self._test_voice(
                "Pronunciation test in American English.",
                "us",
                self._vars["voice_us"].get(),
                "edge",
            ),
        )
        row += 1

        self._label(parent, "Głos UK (Edge):", row, t, f_body)
        uk_choices = self._with_custom(EDGE_VOICES_UK, self._vars["voice_uk"].get())
        self._mapped_combo(parent, self._vars["voice_uk"], uk_choices, t, f_body, width=28).grid(
            row=row, column=1, sticky="w", pady=4
        )
        self._test_btn(
            parent, row, t,
            lambda: self._test_voice(
                "Pronunciation test in British English.",
                "uk",
                self._vars["voice_uk"].get(),
                "edge",
            ),
        )
        row += 1

        self._label(parent, "Dodatkowy głos (Edge):", row, t, f_body)
        ex_choices = self._with_custom(EDGE_VOICES_EXTRA, self._vars["voice_extra"].get())
        self._mapped_combo(parent, self._vars["voice_extra"], ex_choices, t, f_body, width=28).grid(
            row=row, column=1, sticky="w", pady=4
        )
        self._test_btn(
            parent, row, t,
            lambda: self._test_extra(),
        )
        row += 1

        self._label(parent, "Głos Windows (offline):", row, t, f_body)
        win_choices: list[tuple[str, str]] = [("", "Automatyczny (domyślny)")]
        for name, lang in self._win_voices:
            win_choices.append((name, f"{name} ({lang})"))
        win_choices = self._with_custom(tuple(win_choices), self._vars["windows_voice"].get())
        self._mapped_combo(parent, self._vars["windows_voice"], win_choices, t, f_body, width=28).grid(
            row=row, column=1, sticky="w", pady=4
        )
        self._test_btn(
            parent, row, t,
            lambda: self._test_voice(
                "Windows offline voice test.",
                "us",
                self._vars["windows_voice"].get(),
                "windows",
            ),
        )
        row += 1

        self._label(parent, "Akcent dla „wolno”:", row, t, f_body)
        self._mapped_combo(parent, self._vars["accent"], ACCENT_CHOICES, t, f_body, width=28).grid(
            row=row, column=1, sticky="w", pady=4
        )
        row += 1

        self._label(parent, "Szybkość „wolno”:", row, t, f_body)
        cb_rate = ttk.Combobox(
            parent,
            textvariable=self._vars["slow_rate"],
            values=SLOW_RATES,
            state="readonly",
            style="PdfEn.TCombobox",
            width=10,
            font=f_body,
        )
        cb_rate.grid(row=row, column=1, sticky="w", pady=4)
        row += 1

        self._check(
            parent,
            "Czytaj automatycznie po pokazaniu dymka",
            self._vars["auto_speak"],
            row,
            t,
            f_body,
        )

    def _build_translation_tab(self, parent: tk.Frame, t: dict, f_body, f_small) -> None:
        row = 0
        self._label(parent, "Tłumacz:", row, t, f_body)
        self._mapped_combo(
            parent, self._vars["translator"], TRANSLATOR_CHOICES, t, f_body, width=30
        ).grid(row=row, column=1, sticky="w", pady=4)
        row += 1

        self._label(parent, "Klucz API DeepL:", row, t, f_body)
        key_frame = tk.Frame(parent, bg=t["card"])
        key_frame.grid(row=row, column=1, sticky="we", pady=4)
        key_entry = self._entry(key_frame, self._vars["deepl_api_key"], t, f_body, width=24, show="•")
        key_entry.pack(side="left", fill="x", expand=True)
        shown = tk.BooleanVar(value=False)

        def toggle_key():
            shown.set(not shown.get())
            key_entry.configure(show="" if shown.get() else "•")

        self._button(key_frame, "👁", t, toggle_key, side="left", padx=(6, 0))
        row += 1

        self._label(parent, "Po najechaniu kursorem:", row, t, f_body)
        self._mapped_combo(
            parent, self._vars["hover_mode"], HOVER_CHOICES, t, f_body, width=30
        ).grid(row=row, column=1, sticky="w", pady=4)
        row += 1

        self._label(parent, "Opóźnienie najechania:", row, t, f_body)
        delay_box = tk.Frame(parent, bg=t["card"])
        delay_box.grid(row=row, column=1, sticky="w", pady=4)
        tk.Spinbox(
            delay_box,
            from_=100,
            to=5000,
            increment=100,
            width=7,
            textvariable=self._vars["hover_delay_ms"],
            bg=t["input_bg"],
            fg=t["input_fg"],
            buttonbackground=t["btn"],
            insertbackground=t["fg"],
            highlightthickness=1,
            highlightbackground=t["border"],
            relief="flat",
            font=f_body,
        ).pack(side="left")
        tk.Label(delay_box, text="ms", bg=t["card"], fg=t["muted"], font=f_small).pack(
            side="left", padx=(6, 0)
        )
        row += 1

        self._check(parent, "Tłumacz zaznaczony tekst", self._vars["selection"], row, t, f_body)
        row += 1
        self._check(
            parent,
            "Przywracaj poprzedni schowek po skopiowaniu",
            self._vars["restore_clipboard"],
            row,
            t,
            f_body,
        )
        row += 1
        self._check(
            parent,
            "Pobieraj brytyjskie IPA online (dictionaryapi.dev)",
            self._vars["online_dictionary"],
            row,
            t,
            f_body,
        )
        row += 1
        self._check(
            parent,
            "Tryb całkowicie offline (bez zapytań do sieci)",
            self._vars["offline_mode"],
            row,
            t,
            f_body,
        )
        row += 1

        # Offline pack status + download button
        tk.Frame(parent, bg=t["border"], height=1).grid(
            row=row, column=0, columnspan=2, sticky="we", pady=(8, 8)
        )
        row += 1
        self._label(parent, "Pakiet offline EN→PL:", row, t, f_body)
        off_box = tk.Frame(parent, bg=t["card"])
        off_box.grid(row=row, column=1, sticky="we", pady=2)
        self._offline_label = tk.Label(
            off_box, text=self._offline_status_text(), bg=t["card"], fg=t["muted"],
            font=f_small, anchor="w",
        )
        self._offline_label.pack(side="left", fill="x", expand=True)
        if not self.offline.status()["full_ready"]:
            self._button(
                off_box, "Pobierz (~81 MB)", t, self._download_offline, side="right", padx=(8, 0)
            )

    # --- widget helpers --------------------------------------------------
    @staticmethod
    def _with_custom(choices: tuple[tuple[str, str], ...], current: str) -> tuple[tuple[str, str], ...]:
        if any(val == current for val, _ in choices):
            return choices
        return choices + ((current, f"{current} (własny)"),)

    @staticmethod
    def _label(parent: tk.Frame, text: str, row: int, t: dict, font) -> None:
        tk.Label(parent, text=text, bg=t["card"], fg=t["fg"], font=font, anchor="w").grid(
            row=row, column=0, sticky="w", padx=(0, 12), pady=4
        )

    @staticmethod
    def _check(parent: tk.Frame, text: str, var: tk.BooleanVar, row: int, t: dict, font) -> None:
        tk.Checkbutton(
            parent,
            text=text,
            variable=var,
            bg=t["card"],
            fg=t["fg"],
            activebackground=t["card"],
            activeforeground=t["fg"],
            selectcolor=t["input_bg"],
            font=font,
            anchor="w",
            cursor="hand2",
        ).grid(row=row, column=0, columnspan=2, sticky="w", pady=3)

    @staticmethod
    def _entry(parent, var: tk.StringVar, t: dict, font, width: int = 24, show: str = "") -> tk.Entry:
        return tk.Entry(
            parent,
            textvariable=var,
            width=width,
            show=show,
            bg=t["input_bg"],
            fg=t["input_fg"],
            insertbackground=t["fg"],
            highlightthickness=1,
            highlightbackground=t["border"],
            highlightcolor=t["accent"],
            relief="flat",
            font=font,
        )

    @staticmethod
    def _mapped_combo(
        parent: tk.Frame,
        var: tk.StringVar,
        choices: tuple[tuple[str, str], ...],
        t: dict,
        font,
        width: int = 28,
        on_select=None,
    ) -> ttk.Combobox:
        val_to_lbl = {val: lbl for val, lbl in choices}
        lbl_to_val = {lbl: val for val, lbl in choices}
        disp = tk.StringVar(value=val_to_lbl.get(var.get(), var.get()))
        cb = ttk.Combobox(
            parent,
            textvariable=disp,
            values=[lbl for _, lbl in choices],
            state="readonly",
            style="PdfEn.TCombobox",
            width=width,
            font=font,
        )

        def selected(_evt=None):
            var.set(lbl_to_val.get(disp.get(), disp.get()))
            if on_select:
                on_select()

        cb.bind("<<ComboboxSelected>>", selected)
        return cb

    def _button(
        self,
        parent: tk.Frame,
        text: str,
        t: dict,
        cmd,
        accent: bool = False,
        side: str = "left",
        padx: tuple[int, int] | int = (6, 0),
    ) -> tk.Label:
        bg = t["accent"] if accent else t["btn"]
        hover = t["accent_hover"] if accent else t["btn_hover"]
        fg = t["accent_fg"] if accent else t["btn_fg"]
        b = tk.Label(
            parent,
            text=text,
            bg=bg,
            fg=fg,
            font=self._fonts[1],
            padx=12,
            pady=5,
            cursor="hand2",
        )
        b.pack(side=side, padx=padx)
        b.bind("<Button-1>", lambda _e: cmd())
        b.bind("<Enter>", lambda _e: b.configure(bg=hover))
        b.bind("<Leave>", lambda _e: b.configure(bg=bg))
        return b

    def _test_btn(self, parent: tk.Frame, row: int, t: dict, cmd) -> None:
        b = tk.Label(
            parent,
            text="▶ Test",
            bg=t["btn"],
            fg=t["btn_fg"],
            font=self._fonts[2],
            padx=8,
            pady=3,
            cursor="hand2",
        )
        b.grid(row=row, column=2, sticky="w", padx=(6, 0))
        b.bind("<Button-1>", lambda _e: cmd())
        b.bind("<Enter>", lambda _e: b.configure(bg=t["btn_hover"]))
        b.bind("<Leave>", lambda _e: b.configure(bg=t["btn"]))

    # --- actions ---------------------------------------------------------
    def _on_theme_preview(self) -> None:
        self.refresh_theme()

    def _test_voice(self, sample: str, accent: str, voice: str, engine: str) -> None:
        self._set_status("Odtwarzam próbkę głosu…")

        def on_done():
            self.root.after(0, lambda: self._set_status("Odtwarzanie próbki ✓"))

        def on_error(err: Exception):
            if isinstance(err, TimeoutError):
                msg = "przekroczono czas połączenia"
            else:
                msg = str(err) or type(err).__name__
            self.root.after(0, lambda m=msg: self._set_status(f"Błąd wymowy: {m}"))

        self.speech.say(
            sample,
            accent=accent,
            slow=False,
            voice_override=voice,
            engine_override=engine,
            on_done=on_done,
            on_error=on_error,
        )

    def _test_extra(self) -> None:
        v = self._vars["voice_extra"].get()
        if not v:
            self._set_status("Dodatkowy głos jest wyłączony.")
            return
        self._test_voice("Pronunciation test with the extra voice.", "extra", v, "edge")

    def _create_shortcut(self) -> None:
        try:
            desktop.create_desktop_shortcut()
            self._set_status("Utworzono ikonę na pulpicie ✓")
        except Exception as e:  # noqa: BLE001
            log.exception("Could not create the desktop shortcut")
            self._set_status(f"Błąd skrótu: {e}")

    def _set_status(self, text: str) -> None:
        if self._status_label is not None and self._status_label.winfo_exists():
            self._status_label.configure(text=text)

    def _offline_status_text(self) -> str:
        st = self.offline.status()
        if st["full_ready"]:
            return "Zainstalowany ✓ (słownik + model)"
        if st["dict_ready"]:
            return "Częściowy (tylko słownik, brak modelu)"
        if st["model_ready"]:
            return "Częściowy (tylko model, brak słownika)"
        return "Nie zainstalowany (~81 MB)"

    def _download_offline(self) -> None:
        if self._downloading_offline:
            return
        self._downloading_offline = True
        self._set_status("Pobieranie pakietu offline…")

        def progress(stage: str, done: int, total: int) -> None:
            label = "słownika" if stage == "dict" else "modelu EN→PL"
            if total > 0:
                pct = min(100, int(done * 100 / total))
                msg = f"Pobieranie {label}… {pct}%"
            else:
                msg = f"Pobieranie {label}… {done // (1024 * 1024)} MB"
            self.root.after(0, lambda m=msg: self._set_status(m))

        def job() -> None:
            try:
                self.offline.download_all(on_progress=progress)
                self.root.after(0, self._on_offline_download_done)
            except Exception as e:  # noqa: BLE001
                log.exception("Offline pack download failed")
                msg = str(e) or type(e).__name__
                self.root.after(0, lambda m=msg: self._on_offline_download_error(m))

        threading.Thread(target=job, daemon=True, name="offline-dl").start()

    def _on_offline_download_done(self) -> None:
        self._downloading_offline = False
        if self._offline_label is not None and self._offline_label.winfo_exists():
            self._offline_label.configure(text=self._offline_status_text())
        self.refresh_theme()
        self._set_status("Pakiet offline gotowy ✓")

    def _on_offline_download_error(self, msg: str) -> None:
        self._downloading_offline = False
        self._set_status(f"Błąd pobierania: {msg}")

    def _save(self, close_after: bool) -> None:
        try:
            font_size = max(8, min(20, int(self._vars["font_size"].get())))
        except (ValueError, tk.TclError):
            font_size = 11
        try:
            delay = max(100, min(5000, int(self._vars["hover_delay_ms"].get())))
        except (ValueError, tk.TclError):
            delay = 700
        procs = [p.strip() for p in self._vars["target_processes"].get().split(",") if p.strip()]
        updates = {
            "theme": self._vars["theme"].get(),
            "font_size": font_size,
            "enabled": bool(self._vars["enabled"].get()),
            "all_apps": bool(self._vars["all_apps"].get()),
            "target_processes": procs,
            "tts_engine": self._vars["tts_engine"].get(),
            "voice_us": self._vars["voice_us"].get() or "en-US-AriaNeural",
            "voice_uk": self._vars["voice_uk"].get() or "en-GB-SoniaNeural",
            "voice_extra": self._vars["voice_extra"].get(),
            "windows_voice": self._vars["windows_voice"].get(),
            "accent": self._vars["accent"].get(),
            "slow_rate": normalize_slow_rate(self._vars["slow_rate"].get()),
            "auto_speak": bool(self._vars["auto_speak"].get()),
            "offline_mode": bool(self._vars["offline_mode"].get()),
            "translator": self._vars["translator"].get(),
            "deepl_api_key": self._vars["deepl_api_key"].get().strip(),
            "hover_mode": self._vars["hover_mode"].get(),
            "hover_delay_ms": delay,
            "selection": bool(self._vars["selection"].get()),
            "restore_clipboard": bool(self._vars["restore_clipboard"].get()),
            "online_dictionary": bool(self._vars["online_dictionary"].get()),
        }
        self.cfg.update(updates)
        try:
            want_auto = bool(self._vars["autostart"].get())
            if want_auto != desktop.autostart_enabled():
                desktop.set_autostart(want_auto)
        except OSError as e:
            log.warning("Could not update autostart: %s", e)

        self.speech.reset_backoff()
        if close_after:
            self.close()
            self.on_apply()
        else:
            self.on_apply()
            self._set_status("Zapisano ustawienia ✓")
