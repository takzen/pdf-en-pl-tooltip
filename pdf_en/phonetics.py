"""IPA transcription.

* offline: the CMU Pronouncing Dictionary (about 135k words, American pronunciation),
  converted from ARPAbet to IPA, with the ˈ/ˌ stress mark placed before the syllable
  (maximal onset principle);
* online: dictionaryapi.dev (Wiktionary data) for British IPA; the accent of an entry
  is recognised from the name of its audio file (e.g. "word-uk.mp3").
"""
from __future__ import annotations

import logging
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field

import requests

log = logging.getLogger(__name__)

VOWELS = {
    "AA": "ɑ", "AE": "æ", "AH": "ʌ", "AO": "ɔ", "AW": "aʊ", "AY": "aɪ", "EH": "ɛ",
    "ER": "ɝ", "EY": "eɪ", "IH": "ɪ", "IY": "i", "OW": "oʊ", "OY": "ɔɪ", "UH": "ʊ",
    "UW": "u",
}
UNSTRESSED = {"AH": "ə", "ER": "ɚ"}
CONSONANTS = {
    "B": "b", "CH": "tʃ", "D": "d", "DH": "ð", "F": "f", "G": "ɡ", "HH": "h", "JH": "dʒ",
    "K": "k", "L": "l", "M": "m", "N": "n", "NG": "ŋ", "P": "p", "R": "r", "S": "s",
    "SH": "ʃ", "T": "t", "TH": "θ", "V": "v", "W": "w", "Y": "j", "Z": "z", "ZH": "ʒ",
}
# Valid English syllable onsets (used to find where a stressed syllable begins).
ONSETS = {tuple(o.split()) for o in """
P R|P L|B R|B L|T R|D R|K R|K L|G R|G L|F R|F L|TH R|SH R|TH W|
T W|D W|K W|G W|S W|S P|S T|S K|S M|S N|S L|S F|
P Y|B Y|K Y|G Y|F Y|V Y|M Y|H Y|HH Y|
S P R|S P L|S T R|S K R|S K W|S K L|S P Y|S K Y""".replace("\n", "").split("|") if o.strip()}


def _phone_base(ph: str) -> tuple[str, str | None]:
    if ph[-1].isdigit():
        return ph[:-1], ph[-1]
    return ph, None


def arpabet_to_ipa(phones: list[str]) -> str:
    parsed = [_phone_base(p) for p in phones]
    vowel_idx = [i for i, (_, s) in enumerate(parsed) if s is not None]
    marks: dict[int, str] = {}
    if len(vowel_idx) > 1:  # one-syllable words get no stress mark
        for n, vi in enumerate(vowel_idx):
            stress = parsed[vi][1]
            if stress not in ("1", "2"):
                continue
            prev_v = vowel_idx[n - 1] if n > 0 else -1
            cluster = [parsed[j][0] for j in range(prev_v + 1, vi)]
            if prev_v < 0:
                start = 0  # start of the word: the whole onset belongs to the syllable
            else:
                take = 0
                for k in range(1, len(cluster) + 1):
                    tail = tuple(cluster[-k:])
                    if (k == 1 and tail[0] not in ("NG",)) or tail in ONSETS:
                        take = k
                    else:
                        break
                start = vi - take
            marks[start] = "ˈ" if stress == "1" else "ˌ"
    out = []
    for i, (base, stress) in enumerate(parsed):
        if i in marks:
            out.append(marks[i])
        if stress is None:
            out.append(CONSONANTS.get(base, base.lower()))
        elif stress == "0" and base in UNSTRESSED:
            out.append(UNSTRESSED[base])
        else:
            out.append(VOWELS.get(base, base.lower()))
    return "".join(out)


_WORD_RE = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)*")


@dataclass
class OnlinePron:
    uk: str | None = None
    us: str | None = None
    other: str | None = None
    audio: dict[str, str] = field(default_factory=dict)  # 'uk'/'us'/'au' -> url


def normalize_ipa(s: str | None) -> str | None:
    if not s:
        return None
    s = s.strip().strip("/[]").strip()
    s = s.replace("ɹ", "r").replace(".", "").replace("ɫ", "l").replace("ɾ", "t")
    return s or None


class Phonetics:
    def __init__(self, dict_path: str) -> None:
        self._dict: dict[str, list[str]] = {}
        self._ready = threading.Event()
        self._online_cache: OrderedDict[str, OnlinePron | None] = OrderedDict()
        self._online_lock = threading.Lock()
        self._local = threading.local()
        threading.Thread(target=self._load, args=(dict_path,), daemon=True,
                         name="cmudict").start()

    def _session(self) -> requests.Session:
        s = getattr(self._local, "session", None)
        if s is None:
            s = requests.Session()
            s.headers["User-Agent"] = "pdf-en-pl-tooltip/1.0"
            self._local.session = s
        return s

    def _load(self, path: str) -> None:
        try:
            d: dict[str, list[str]] = {}
            with open(path, encoding="utf-8") as f:
                for line in f:
                    line = line.split("#", 1)[0].strip()
                    if not line:
                        continue
                    word, *phones = line.split()
                    if "(" in word:  # variants such as word(2): keep the first one
                        continue
                    d[word] = phones
            self._dict = d
            log.info("CMUdict: %d words", len(d))
        except OSError:
            log.exception("Could not load CMUdict from %s", path)
        finally:
            self._ready.set()

    # --- offline ---------------------------------------------------------
    def ipa_word(self, word: str) -> str | None:
        self._ready.wait(3)
        w = word.lower().replace("’", "'")
        phones = self._dict.get(w)
        if phones is None and w.endswith("'s"):
            base = self._dict.get(w[:-2])
            if base:
                last = base[-1].rstrip("012")
                if last in ("S", "Z", "SH", "ZH", "CH", "JH"):
                    phones = base + ["IH0", "Z"]
                elif last in ("P", "T", "K", "F", "TH"):
                    phones = base + ["S"]
                else:
                    phones = base + ["Z"]
        return arpabet_to_ipa(phones) if phones else None

    def ipa_text(self, text: str, max_words: int = 25) -> str | None:
        words = _WORD_RE.findall(text)
        if not words or len(words) > max_words:
            return None
        parts = []
        known = 0
        for w in words:
            ipa = self.ipa_word(w)
            if ipa:
                known += 1
                parts.append(ipa)
            else:
                parts.append(f"‹{w}›")  # not in the dictionary: original spelling
        return " ".join(parts) if known else None

    # --- online ----------------------------------------------------------
    def online(self, word: str) -> OnlinePron | None:
        key = word.lower()
        with self._online_lock:
            if key in self._online_cache:
                self._online_cache.move_to_end(key)
                return self._online_cache[key]
        res = None
        try:
            r = self._session().get(
                f"https://api.dictionaryapi.dev/api/v2/entries/en/{requests.utils.quote(key)}",
                timeout=6)
            if r.status_code == 200:
                res = self._parse_online(key, r.json())
        except (requests.RequestException, ValueError):
            log.info("dictionaryapi: no response for %r", key)
            return None  # network error: don't cache it
        with self._online_lock:
            self._online_cache[key] = res
            if len(self._online_cache) > 500:
                self._online_cache.popitem(last=False)
        return res

    @staticmethod
    def _parse_online(word: str, data) -> OnlinePron | None:
        pron = OnlinePron()
        for entry in data if isinstance(data, list) else []:
            phonetics = entry.get("phonetics", [])
            for p in phonetics:
                text = normalize_ipa(p.get("text"))
                audio = p.get("audio") or ""
                tags: list[str] = []
                if audio:
                    # not os.path.basename: on Windows "//host/x.mp3" is a UNC path
                    stem = audio.split("?", 1)[0].rsplit("/", 1)[-1].rsplit(".", 1)[0].lower()
                    tags = stem[len(word):].strip("-").split("-") if stem.startswith(word) else []
                    for t in ("uk", "us", "au"):
                        if t in tags and t not in pron.audio:
                            pron.audio[t] = audio if audio.startswith("http") else "https:" + audio
                if text:
                    if "uk" in tags and not pron.uk:
                        pron.uk = text
                    elif "us" in tags and not pron.us:
                        pron.us = text
                    elif not tags and not pron.other:
                        pron.other = text
            if not pron.other:
                pron.other = normalize_ipa(entry.get("phonetic"))
        if not (pron.uk or pron.us or pron.other or pron.audio):
            return None
        return pron
