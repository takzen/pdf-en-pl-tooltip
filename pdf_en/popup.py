"""The popup with the translation, IPA and pronunciation buttons (Tkinter).

The window is "no-activate": clicking it doesn't take focus from the PDF viewer, so
the selection in the document stays. Hiding = alpha 0 + moving it off-screen (that way
Tk never calls ShowWindow, which would activate the window).
"""
from __future__ import annotations

import tkinter as tk
from dataclasses import dataclass
from tkinter import font as tkfont

from . import winapi
from .config import resolve_theme
from .phonetics import OnlinePron
from .speech import extra_accent_label
from .translate import Translation

THEMES = {
    "light": dict(bg="#FFFFFF", border="#C4CBD3", fg="#1F2328", muted="#656D76",
                  ipa="#7A3EC8", tr="#0B3D91", btn="#EEF1F4", btn_hover="#DCE3EA",
                  btn_fg="#1F2328", err="#C62828", sep="#E3E7EB"),
    "dark": dict(bg="#1F2329", border="#3B424C", fg="#E6EDF3", muted="#9AA3AD",
                 ipa="#C6A0FF", tr="#9CCBFF", btn="#2C333C", btn_hover="#3A434E",
                 btn_fg="#E6EDF3", err="#FF8A80", sep="#30363D"),
}
# The popup may show up in the OCR capture, but that doesn't matter: by the time the
# cursor rests on another word the hover popup is already hidden, and only the word
# right under the cursor is picked.
VISIBLE_ALPHA = 1.0


@dataclass
class PopupState:
    text: str
    is_word: bool
    ipa_offline: str | None = None
    online: OnlinePron | None = None
    phon_loading: bool = True
    translation: Translation | None = None
    error: str | None = None
    copied: bool = False


@dataclass
class Geometry:
    x: int = -32000
    y: int = -32000
    w: int = 0
    h: int = 0
    anchor: tuple[int, int, int, int] = (0, 0, 0, 0)
    scale: float = 1.0


class Popup:
    def __init__(self, root: tk.Tk, cfg, actions) -> None:
        self.root, self.cfg, self.actions = root, cfg, actions
        self.top = tk.Toplevel(root)
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.top.attributes("-alpha", 0.0)
        self.top.geometry("1x1+-32000+-32000")
        self.top.update_idletasks()
        self.hwnd = winapi.make_noactivate(self.top.winfo_id())
        self.visible = False
        self.mode: str | None = None
        self.state: PopupState | None = None
        self.geo = Geometry()
        self.outer: tk.Frame | None = None
        self._fonts()

    # --- appearance ------------------------------------------------------
    def _fonts(self) -> None:
        size = int(self.cfg.get("font_size", 11))
        fam = "Segoe UI"
        self.f_word = tkfont.Font(family=fam, size=size + 4, weight="bold")
        self.f_src = tkfont.Font(family=fam, size=size)
        self.f_ipa = tkfont.Font(family=fam, size=size + 1)
        self.f_tr = tkfont.Font(family=fam, size=size + 2, weight="bold")
        self.f_tr_long = tkfont.Font(family=fam, size=size + 1)
        self.f_small = tkfont.Font(family=fam, size=max(size - 2, 8))
        self.f_alt = tkfont.Font(family=fam, size=size)
        self.f_pos = tkfont.Font(family=fam, size=max(size - 1, 8), slant="italic")

    @property
    def t(self) -> dict:
        return THEMES.get(resolve_theme(self.cfg.get("theme", "auto")), THEMES["light"])

    # --- public API ------------------------------------------------------
    def show(self, state: PopupState, anchor: tuple[int, int, int, int], mode: str) -> None:
        self.state, self.mode = state, mode
        self.geo.anchor = anchor
        self.geo.scale = winapi.monitor_scale(anchor[0], anchor[3])
        self.render()

    def hide(self) -> None:
        if not self.visible:
            return
        self.visible = False
        self.mode = None
        self.top.attributes("-alpha", 0.0)
        self.top.geometry("+-32000+-32000")
        self.geo.x = self.geo.y = -32000

    def contains(self, x: int, y: int, margin: int = 0) -> bool:
        g = self.geo
        return (self.visible and g.x - margin <= x <= g.x + g.w + margin
                and g.y - margin <= y <= g.y + g.h + margin)

    def rebuild_theme(self) -> None:
        self._fonts()
        if self.visible:
            self.render()

    # --- building the content --------------------------------------------
    def render(self, _max_tr_lines: int | None = None) -> None:
        st, t = self.state, self.t
        if st is None:
            return
        s = self.geo.scale
        wrap = int(430 * s)
        if self.outer is not None:
            self.outer.destroy()
        self.outer = tk.Frame(self.top, bg=t["border"], padx=1, pady=1)
        self.outer.pack(fill="both", expand=True)
        body = tk.Frame(self.outer, bg=t["bg"], padx=int(12 * s), pady=int(9 * s))
        body.pack(fill="both", expand=True)

        # header: close button first so long unbroken text never pushes it off-screen
        head = tk.Frame(body, bg=t["bg"])
        head.pack(fill="x")
        close = tk.Label(head, text="✕", bg=t["bg"], fg=t["muted"], font=self.f_src,
                         cursor="hand2", padx=4)
        close.pack(side="right", anchor="n")
        close.bind("<Button-1>", lambda e: self.actions.close_popup())
        close.bind("<Enter>", lambda e: close.configure(fg=t["fg"]))
        close.bind("<Leave>", lambda e: close.configure(fg=t["muted"]))
        src = st.text if len(st.text) <= 280 else st.text[:277].rstrip() + "…"
        tk.Label(head, text=src, bg=t["bg"], fg=t["fg"] if st.is_word else t["muted"],
                 font=self.f_word if st.is_word else self.f_src, justify="left",
                 anchor="w", wraplength=wrap - int(28 * s)).pack(side="left", fill="x")

        # IPA
        ipa_rows = self._ipa_rows()
        if ipa_rows:
            box = tk.Frame(body, bg=t["bg"])
            box.pack(fill="x", pady=(int(3 * s), 0))
            for label, value in ipa_rows:
                row = tk.Frame(box, bg=t["bg"])
                row.pack(side="top" if not st.is_word else "left", anchor="w",
                         padx=(0, int(14 * s)))
                if label:
                    tk.Label(row, text=label, bg=t["bg"], fg=t["muted"],
                             font=self.f_small).pack(side="left", padx=(0, int(4 * s)))
                tk.Label(row, text=f"/{value}/", bg=t["bg"], fg=t["ipa"], font=self.f_ipa,
                         justify="left", anchor="w", wraplength=wrap).pack(side="left")
        elif st.phon_loading and st.is_word:
            tk.Label(body, text="…", bg=t["bg"], fg=t["muted"], font=self.f_ipa).pack(anchor="w")

        # pronunciation buttons
        bar = tk.Frame(body, bg=t["bg"])
        bar.pack(fill="x", pady=(int(6 * s), 0))
        self._button(bar, "▶ US", lambda: self.actions.speak("us", False))
        self._button(bar, "▶ UK", lambda: self.actions.speak("uk", False))
        extra_voice = self.cfg.get("voice_extra") or ""
        if extra_voice:
            lbl = extra_accent_label(extra_voice)
            self._button(bar, f"▶ {lbl}", lambda: self.actions.speak("extra", False))
        slow_acc = self.cfg.get("accent", "us")
        if slow_acc == "extra" and not extra_voice:
            slow_acc = "us"
        self._button(bar, "▶ wolno", lambda a=slow_acc: self.actions.speak(a, True))
        gear = tk.Label(bar, text="⚙", bg=t["bg"], fg=t["muted"], font=self.f_src,
                        cursor="hand2", padx=4)
        gear.pack(side="right")
        gear.bind("<Button-1>", lambda e: self.actions.open_settings())
        gear.bind("<Enter>", lambda e: gear.configure(fg=t["fg"]))
        gear.bind("<Leave>", lambda e: gear.configure(fg=t["muted"]))

        tk.Frame(body, bg=t["sep"], height=1).pack(fill="x", pady=(int(8 * s), int(6 * s)))

        # translation
        if st.error:
            tk.Label(body, text=st.error, bg=t["bg"], fg=t["err"], font=self.f_small,
                     justify="left", anchor="w", wraplength=wrap).pack(fill="x")
        elif st.translation is None:
            tk.Label(body, text="Tłumaczę…", bg=t["bg"], fg=t["muted"], font=self.f_src,
                     anchor="w").pack(fill="x")
        else:
            tr = st.translation
            long_text = len(tr.text) > 80
            tr_font = self.f_tr_long if long_text else self.f_tr
            if _max_tr_lines is not None:
                tr_box = tk.Frame(body, bg=t["bg"])
                tr_box.pack(fill="x")
                avg_char = max(6, tr_font.measure("n"))
                cols = max(24, int((wrap - int(18 * s)) / avg_char))
                txt = tk.Text(
                    tr_box,
                    bg=t["bg"],
                    fg=t["tr"],
                    font=tr_font,
                    wrap="word",
                    width=cols,
                    height=max(4, _max_tr_lines),
                    borderwidth=0,
                    highlightthickness=0,
                    padx=0,
                    pady=0,
                )
                sb = tk.Scrollbar(tr_box, orient="vertical", command=txt.yview)
                txt.configure(yscrollcommand=sb.set)
                txt.insert("1.0", tr.text)
                txt.configure(state="disabled")
                txt.pack(side="left", fill="both", expand=True)
                sb.pack(side="right", fill="y", padx=(int(4 * s), 0))
            else:
                tk.Label(body, text=tr.text, bg=t["bg"], fg=t["tr"],
                         font=tr_font, justify="left",
                         anchor="w", wraplength=wrap).pack(fill="x")
            alts = tr.alternatives[:5]
            pos_w = max(8, min(14, max((len(p) for p, _ in alts), default=8)))
            for pos, terms in alts:
                row = tk.Frame(body, bg=t["bg"])
                row.pack(fill="x", pady=(int(3 * s), 0))
                tk.Label(row, text=pos, bg=t["bg"], fg=t["muted"], font=self.f_pos,
                         anchor="nw", width=pos_w).pack(side="left", anchor="n")
                tk.Label(row, text=", ".join(terms), bg=t["bg"], fg=t["fg"], font=self.f_alt,
                         justify="left", anchor="w",
                         wraplength=wrap - int((pos_w * 7 + 16) * s)).pack(side="left", fill="x")
            foot = tk.Frame(body, bg=t["bg"])
            foot.pack(fill="x", pady=(int(7 * s), 0))
            copy_text = "Skopiowano ✓" if st.copied else "Kopiuj tłumaczenie"
            copy = tk.Label(foot, text=copy_text, bg=t["bg"], fg=t["muted"],
                            font=self.f_small, cursor="hand2")
            copy.pack(side="left")
            copy.bind("<Button-1>", lambda e: self._copy(tr.text, copy))
            copy.bind("<Enter>", lambda e: copy.configure(fg=t["fg"]))
            copy.bind("<Leave>", lambda e: copy.configure(fg=t["muted"]))
            tk.Label(foot, text=tr.provider, bg=t["bg"], fg=t["muted"],
                     font=self.f_small).pack(side="right")

        # If a long translation would overflow the screen vertically, re-render it in a
        # scrollable text box so the footer ("Kopiuj tłumaczenie") always stays visible.
        if _max_tr_lines is None and st.translation is not None:
            self.top.update_idletasks()
            h = self.outer.winfo_reqheight()
            left, _, _, bottom = self.geo.anchor
            _, wtop, _, wb = winapi.work_area(left, bottom)
            max_h = max(int(260 * s), int((wb - wtop) * 0.72))
            if h > max_h:
                line_h = max(14, self.f_tr_long.metrics("linespace"))
                excess_lines = (h - max_h + line_h - 1) // line_h
                avail_lines = max(4, (max_h // line_h) - 8)
                target_lines = max(4, min(avail_lines, (h // line_h) - excess_lines - 6))
                self.render(_max_tr_lines=target_lines)
                return
        self._place()

    def _ipa_rows(self) -> list[tuple[str, str]]:
        st = self.state
        on = st.online
        rows: list[tuple[str, str]] = []
        if st.is_word:
            if on and on.uk:
                rows.append(("UK", on.uk))
            # US: prefer CMUdict - Wiktionary data is inconsistent
            # (e.g. the incorrect "prəˌnaʊnsiˈeɪʃən" labelled as US)
            us = st.ipa_offline or (on.us if on else None)
            if us:
                rows.append(("US", us))
            if not rows and on and on.other:
                rows.append(("", on.other))
        elif st.ipa_offline:
            rows.append(("US", st.ipa_offline))
        return rows

    def _button(self, parent, text, cmd) -> None:
        t, s = self.t, self.geo.scale
        b = tk.Label(parent, text=text, bg=t["btn"], fg=t["btn_fg"], font=self.f_small,
                     padx=int(8 * s), pady=int(2 * s), cursor="hand2")
        b.pack(side="left", padx=(0, int(5 * s)))
        b.bind("<Button-1>", lambda e: cmd())
        b.bind("<Enter>", lambda e: b.configure(bg=t["btn_hover"]))
        b.bind("<Leave>", lambda e: b.configure(bg=t["btn"]))

    def _copy(self, text: str, label: tk.Label) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        if self.state is not None:
            self.state.copied = True
        label.configure(text="Skopiowano ✓")

    def _place(self) -> None:
        self.top.update_idletasks()
        w, h = self.outer.winfo_reqwidth(), self.outer.winfo_reqheight()
        left, top, right, bottom = self.geo.anchor
        wl, wtop, wr, wb = winapi.work_area(left, bottom)
        gap = int(6 * self.geo.scale)
        x = max(wl, min(left, wr - w))
        y = bottom + gap
        if y + h > wb:  # no room below: place it above the word/selection
            y = top - gap - h
        y = max(wtop, min(y, max(wtop, wb - h)))
        self.geo.x, self.geo.y, self.geo.w, self.geo.h = x, y, w, h
        self.top.geometry(f"{w}x{h}+{x}+{y}")
        if not self.visible:
            self.visible = True
            self.top.attributes("-alpha", VISIBLE_ALPHA)
