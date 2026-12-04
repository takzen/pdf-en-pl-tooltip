"""Tłumaczenie EN -> PL.

* google   - darmowy endpoint Google Translate (bez klucza); dla pojedynczych
             słów zwraca też alternatywy według części mowy;
* deepl    - DeepL API (wymaga klucza; darmowy plan: 500 tys. znaków/mies.);
             alternatywy słownikowe i tak dociągane są z Google;
* mymemory - zapasowy, darmowy (limit dzienny).
"""
from __future__ import annotations

import logging
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field

import requests

log = logging.getLogger(__name__)

POS_PL = {
    "noun": "rzecz.", "verb": "czas.", "adjective": "przym.", "adverb": "przysł.",
    "preposition": "przyim.", "pronoun": "zaim.", "conjunction": "spójn.",
    "interjection": "wykrz.", "abbreviation": "skrót", "phrase": "wyrażenie",
    "article": "rodz.", "prefix": "przedrostek", "suffix": "przyrostek",
    "particle": "partykuła", "auxiliary verb": "czas. posiłk.", "numeral": "liczeb.",
}


@dataclass
class Translation:
    text: str
    alternatives: list[tuple[str, list[str]]] = field(default_factory=list)
    provider: str = ""


def clean_selection(text: str) -> str:
    """Tekst skopiowany z PDF: łączy przeniesienia wyrazów i łamania linii."""
    t = text.replace("\r\n", "\n").replace("\r", "\n").replace("­", "")
    t = re.sub(r"(\w)-\n(\w)", r"\1\2", t)       # przeniesienie: "transla-\ntion"
    t = re.sub(r"\s*\n\s*", " ", t)
    t = re.sub(r"[ \t ]+", " ", t)
    return t.strip()


class Translator:
    def __init__(self, cfg) -> None:
        self.cfg = cfg
        self._s = requests.Session()
        self._s.headers["User-Agent"] = "Mozilla/5.0 pdf-en-pl-tooltip/1.0"
        self._cache: OrderedDict[str, Translation] = OrderedDict()
        self._lock = threading.Lock()

    def translate(self, text: str) -> Translation:
        provider = self.cfg.get("translator", "google")
        key = f"{provider}|{text}"
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key]
        order = [provider] + [p for p in ("google", "mymemory") if p != provider]
        last_err: Exception | None = None
        result = None
        for p in order:
            try:
                result = getattr(self, f"_{p}")(text)
                if result and result.text:
                    break
            except Exception as e:  # noqa: BLE001 - przechodzimy do zapasowego
                last_err = e
                log.warning("Tłumacz %s zawiódł: %s", p, e)
        if not result or not result.text:
            raise RuntimeError(f"Brak tłumaczenia ({last_err})")
        with self._lock:
            self._cache[key] = result
            if len(self._cache) > 1000:
                self._cache.popitem(last=False)
        return result

    # --- dostawcy --------------------------------------------------------
    def _google(self, text: str) -> Translation:
        params = [("client", "gtx"), ("sl", "en"), ("tl", "pl"), ("dt", "t"), ("dt", "bd"),
                  ("dj", "1"), ("q", text)]
        r = self._s.get("https://translate.googleapis.com/translate_a/single",
                        params=params, timeout=8)
        r.raise_for_status()
        return parse_google(r.json())

    def _deepl(self, text: str) -> Translation:
        key = (self.cfg.get("deepl_api_key") or "").strip()
        if not key:
            raise RuntimeError("brak klucza DeepL w ustawieniach")
        host = "api-free.deepl.com" if key.endswith(":fx") else "api.deepl.com"
        r = self._s.post(f"https://{host}/v2/translate",
                         headers={"Authorization": f"DeepL-Auth-Key {key}"},
                         data={"text": text, "source_lang": "EN", "target_lang": "PL"},
                         timeout=10)
        r.raise_for_status()
        tr = Translation(r.json()["translations"][0]["text"], provider="DeepL")
        if len(text.split()) <= 3:  # słownikowe alternatywy z Google
            try:
                tr.alternatives = self._google(text).alternatives
            except Exception:  # noqa: BLE001
                pass
        return tr

    def _mymemory(self, text: str) -> Translation:
        r = self._s.get("https://api.mymemory.translated.net/get",
                        params={"q": text[:500], "langpair": "en|pl"}, timeout=8)
        r.raise_for_status()
        return Translation(r.json()["responseData"]["translatedText"], provider="MyMemory")


def parse_google(j: dict) -> Translation:
    text = "".join(s.get("trans", "") for s in j.get("sentences", []) if "trans" in s)
    alts: list[tuple[str, list[str]]] = []
    for d in j.get("dict", []) or []:
        pos = d.get("pos", "")
        terms = [t for t in d.get("terms", []) if t]
        if terms:
            alts.append((POS_PL.get(pos, pos), terms[:8]))
    return Translation(text.strip(), alts, "Google")
