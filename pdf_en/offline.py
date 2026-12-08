"""Full offline English -> Polish translation engine & persistent disk cache.

Combines:
* WikDict EN->PL SQLite dictionary (~97k headwords, grouped by part of speech) for
  instant single-word lookups and rich alternatives;
* Local CTranslate2 neural model (Argos Translate en->pl, ~64 MB) for translating
  full sentences, paragraphs, and words missing from the dictionary;
* Persistent SQLite translation cache so translations survive restarts.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sqlite3
import threading
import time
import zipfile
from dataclasses import dataclass, field

import requests

from .config import APP_DIR

log = logging.getLogger(__name__)

OFFLINE_DIR = os.path.join(APP_DIR, "offline")
DICT_DB_PATH = os.path.join(OFFLINE_DIR, "en-pl.sqlite3")
MODEL_DIR = os.path.join(OFFLINE_DIR, "model_en_pl")
CACHE_DB_PATH = os.path.join(APP_DIR, "cache.sqlite3")

WIKDICT_URL = "https://download.wikdict.com/dictionaries/sqlite/2/en-pl.sqlite3"
ARGOS_INDEX_URL = "https://raw.githubusercontent.com/argosopentech/argospm-index/main/index.json"
ARGOS_FALLBACK_URL = "https://argos-net.com/v1/translate-en_pl-1_9.argosmodel"

POS_PL = {
    "noun": "rzecz.", "verb": "czas.", "adjective": "przym.", "adverb": "przysł.",
    "preposition": "przyim.", "pronoun": "zaim.", "conjunction": "spójn.",
    "interjection": "wykrz.", "abbreviation": "skrót", "phrase": "wyrażenie",
    "article": "rodz.", "prefix": "przedrostek", "suffix": "przyrostek",
    "particle": "partykuła", "auxiliary verb": "czas. posiłk.", "numeral": "liczeb.",
    "proper noun": "nazwa wł.", "propernoun": "nazwa wł.", "determiner": "określ.",
    "contraction": "skrót", "symbol": "symbol", "initialism": "skrótowiec",
    "acronym": "skrótowiec", "proverb": "przysłowie", "idiom": "idiom",
}

_LEXENTRY_POS_RE = re.compile(r"__([A-Za-z]+)__")
_SINGLE_WORD_RE = re.compile(r"^[A-Za-z]+(?:['’\-][A-Za-z]+)*$")
_ABBREV_RE = re.compile(
    r"(?i)\b(?:mr|mrs|ms|dr|prof|sr|jr|st|vs|etc|fig|eq|no|al|inc|ltd|corp|e\.g|i\.e)\.$"
)


@dataclass
class OfflineResult:
    text: str
    alternatives: list[tuple[str, list[str]]] = field(default_factory=list)
    provider: str = "Offline"


# --- Persistent SQLite translation cache -------------------------------------
class DiskCache:
    """Thread-safe persistent SQLite cache for translations."""

    def __init__(self, db_path: str = CACHE_DB_PATH, max_entries: int = 10_000) -> None:
        self.db_path = db_path
        self.max_entries = max_entries
        self._local = threading.local()
        self._conns: list[sqlite3.Connection] = []
        self._write_lock = threading.Lock()
        self._writes = 0
        self._init_db()

    def _conn(self) -> sqlite3.Connection:
        con = getattr(self._local, "con", None)
        if con is None:
            os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
            con = sqlite3.connect(self.db_path, timeout=5.0)
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("PRAGMA synchronous=NORMAL")
            self._local.con = con
            with self._write_lock:
                self._conns.append(con)
        return con

    def close(self) -> None:
        with self._write_lock:
            conns = list(self._conns)
            self._conns.clear()
        for con in conns:
            try:
                con.close()
            except sqlite3.Error:
                pass
        if hasattr(self._local, "con"):
            self._local.con = None

    def _init_db(self) -> None:
        try:
            con = self._conn()
            with self._write_lock:
                con.execute(
                    """
                    CREATE TABLE IF NOT EXISTS translations (
                        cache_key TEXT PRIMARY KEY,
                        text TEXT NOT NULL,
                        alternatives TEXT NOT NULL,
                        provider TEXT NOT NULL,
                        updated_at REAL NOT NULL
                    )
                    """
                )
                con.execute(
                    "CREATE INDEX IF NOT EXISTS idx_tr_updated ON translations(updated_at)"
                )
                con.commit()
        except sqlite3.Error:
            log.exception("Could not initialize disk cache at %s", self.db_path)

    def get(self, key: str) -> tuple[str, list[tuple[str, list[str]]], str] | None:
        try:
            row = self._conn().execute(
                "SELECT text, alternatives, provider FROM translations WHERE cache_key = ?",
                (key,),
            ).fetchone()
            if row is None:
                return None
            raw_alts = json.loads(row[1])
            alts = [(str(p), [str(t) for t in terms]) for p, terms in raw_alts]
            return row[0], alts, row[2]
        except (sqlite3.Error, ValueError, TypeError):
            return None

    def put(
        self,
        key: str,
        text: str,
        alternatives: list[tuple[str, list[str]]],
        provider: str,
    ) -> None:
        try:
            payload = json.dumps(alternatives, ensure_ascii=False)
            now = time.time()
            con = self._conn()
            with self._write_lock:
                con.execute(
                    """
                    INSERT OR REPLACE INTO translations
                        (cache_key, text, alternatives, provider, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (key, text, payload, provider, now),
                )
                self._writes += 1
                if self._writes % 200 == 0:
                    con.execute(
                        """
                        DELETE FROM translations WHERE cache_key IN (
                            SELECT cache_key FROM translations
                            ORDER BY updated_at DESC
                            LIMIT -1 OFFSET ?
                        )
                        """,
                        (self.max_entries,),
                    )
                con.commit()
        except sqlite3.Error:
            log.debug("Disk cache write skipped", exc_info=True)


# --- Offline WikDict EN->PL SQLite dictionary --------------------------------
def _lemma_candidates(word: str) -> list[str]:
    """Basic English inflection -> lemma candidates for dictionary lookup."""
    w = word.lower().replace("’", "'")
    out: list[str] = []
    if w.endswith("'s") and len(w) > 3:
        out.append(w[:-2])
    if w.endswith("ies") and len(w) > 4:
        out.append(w[:-3] + "y")
    if w.endswith("ves") and len(w) > 4:
        out.extend([w[:-3] + "f", w[:-3] + "fe"])
    if w.endswith(("ches", "shes", "xes", "zes", "sses")) and len(w) > 4:
        out.append(w[:-2])
    if w.endswith("s") and not w.endswith("ss") and len(w) > 3:
        out.append(w[:-1])
    if w.endswith("ied") and len(w) > 4:
        out.append(w[:-3] + "y")
    if w.endswith("ed") and len(w) > 4:
        stem = w[:-2]
        out.extend([stem, stem + "e"])
        if len(stem) >= 3 and stem[-1] == stem[-2]:
            out.append(stem[:-1])
    if w.endswith("ing") and len(w) > 5:
        stem = w[:-3]
        out.extend([stem, stem + "e"])
        if len(stem) >= 3 and stem[-1] == stem[-2]:
            out.append(stem[:-1])
    if w.endswith("ly") and len(w) > 4:
        out.append(w[:-2])
    if w.endswith("er") and len(w) > 4:
        out.extend([w[:-2], w[:-1]])
    if w.endswith("est") and len(w) > 5:
        out.extend([w[:-3], w[:-2]])
    # preserve order, deduplicate
    seen = {w}
    uniq = []
    for c in out:
        if c and c not in seen:
            seen.add(c)
            uniq.append(c)
    return uniq


def _extract_pos(lexentry: str | None) -> str:
    if not lexentry:
        return ""
    m = _LEXENTRY_POS_RE.search(lexentry)
    if not m:
        return ""
    raw = m.group(1).lower()
    return POS_PL.get(raw, raw)


class OfflineDictionary:
    """Fast local lookup in WikDict en-pl.sqlite3 (~97k headwords)."""

    def __init__(self, db_path: str = DICT_DB_PATH) -> None:
        self.db_path = db_path
        self._local = threading.local()
        self._index_lock = threading.Lock()
        self._indexed = False

    def available(self) -> bool:
        return os.path.isfile(self.db_path) and os.path.getsize(self.db_path) > 1024

    def reset(self) -> None:
        con = getattr(self._local, "con", None)
        if con is not None:
            try:
                con.close()
            except sqlite3.Error:
                pass
            self._local.con = None
        self._indexed = False

    def _conn(self) -> sqlite3.Connection | None:
        if not self.available():
            return None
        con = getattr(self._local, "con", None)
        if con is None:
            con = sqlite3.connect(self.db_path, timeout=5.0)
            self._local.con = con
        if not self._indexed:
            self._ensure_indexes()
        return con

    def _ensure_indexes(self) -> None:
        with self._index_lock:
            if self._indexed or not self.available():
                return
            try:
                con = sqlite3.connect(self.db_path, timeout=10.0)
                try:
                    con.execute(
                        "CREATE INDEX IF NOT EXISTS idx_tr_written_rep_nocase "
                        "ON translation(written_rep COLLATE NOCASE)"
                    )
                    con.execute(
                        "CREATE INDEX IF NOT EXISTS idx_simple_written_rep_nocase "
                        "ON simple_translation(written_rep COLLATE NOCASE)"
                    )
                    con.commit()
                finally:
                    con.close()
                self._indexed = True
            except sqlite3.Error:
                log.debug("Could not index offline dictionary", exc_info=True)
                self._indexed = True

    def _query_exact(self, con: sqlite3.Connection, term: str) -> tuple[str, list[tuple[str, list[str]]]] | None:
        rows = con.execute(
            """
            SELECT lexentry, trans_list, score
            FROM translation
            WHERE written_rep = ? COLLATE NOCASE
            ORDER BY (written_rep = ?) DESC, score DESC
            LIMIT 60
            """,
            (term, term),
        ).fetchall()
        by_pos: dict[str, list[str]] = {}
        all_terms: list[str] = []
        seen_all: set[str] = set()
        for lexentry, trans_list, _score in rows:
            if not trans_list:
                continue
            pos = _extract_pos(lexentry) or "znaczenie"
            bucket = by_pos.setdefault(pos, [])
            for piece in str(trans_list).split("|"):
                item = piece.strip()
                if not item:
                    continue
                if item not in bucket and len(bucket) < 8:
                    bucket.append(item)
                if item not in seen_all:
                    seen_all.add(item)
                    all_terms.append(item)
        if all_terms:
            primary = all_terms[0]
            # Only show alternatives grouped by POS if we have meaningful POS or multiple meanings
            alts = [(p, terms) for p, terms in by_pos.items() if terms]
            if len(alts) == 1 and alts[0][0] == "znaczenie" and len(alts[0][1]) <= 1:
                alts = []
            return primary, alts[:5]

        row = con.execute(
            """
            SELECT trans_list
            FROM simple_translation
            WHERE written_rep = ? COLLATE NOCASE
            ORDER BY (written_rep = ?) DESC, max_score DESC
            LIMIT 1
            """,
            (term, term),
        ).fetchone()
        if row and row[0]:
            terms = [p.strip() for p in str(row[0]).split("|") if p.strip()]
            if terms:
                alts = [("znaczenie", terms[:8])] if len(terms) > 1 else []
                return terms[0], alts
        return None

    def lookup(self, text: str) -> tuple[str, list[tuple[str, list[str]]], bool] | None:
        """Returns (primary_translation, alternatives, is_exact_match) or None."""
        con = self._conn()
        if con is None:
            return None
        key = text.strip()
        if not key:
            return None
        try:
            hit = self._query_exact(con, key)
            if hit is not None:
                return hit[0], hit[1], True
            if _SINGLE_WORD_RE.fullmatch(key):
                for cand in _lemma_candidates(key):
                    hit = self._query_exact(con, cand)
                    if hit is not None:
                        return hit[0], hit[1], False
        except sqlite3.Error:
            log.debug("Offline dictionary query failed for %r", key, exc_info=True)
        return None


# --- Local CTranslate2 neural translator (Argos en->pl) ----------------------
class _SimpleBPE:
    """Minimal subword-nmt BPE encoder reading Argos Translate's bpe.model."""

    def __init__(self, path: str) -> None:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
        if lines and lines[0].startswith("#version:"):
            lines = lines[1:]
        self.ranks = {
            tuple(line.split()[:2]): i
            for i, line in enumerate(lines)
            if line.strip() and len(line.split()) >= 2
        }
        self._cache: dict[str, list[str]] = {}
        self._lock = threading.Lock()

    def encode_word(self, word: str) -> list[str]:
        with self._lock:
            cached = self._cache.get(word)
        if cached is not None:
            return cached
        if len(word) <= 1:
            return [word]
        syms = list(word[:-1]) + [word[-1] + "</w>"]
        while len(syms) > 1:
            best_rank = 10**9
            best_idx = -1
            for i in range(len(syms) - 1):
                r = self.ranks.get((syms[i], syms[i + 1]))
                if r is not None and r < best_rank:
                    best_rank = r
                    best_idx = i
            if best_idx < 0:
                break
            a, b = syms[best_idx], syms[best_idx + 1]
            merged: list[str] = []
            i = 0
            n = len(syms)
            while i < n:
                if i < n - 1 and syms[i] == a and syms[i + 1] == b:
                    merged.append(a + b)
                    i += 2
                else:
                    merged.append(syms[i])
                    i += 1
            syms = merged
        if syms[-1].endswith("</w>"):
            syms[-1] = syms[-1][:-4]
        out = [s + "@@" for s in syms[:-1]] + ([syms[-1]] if syms[-1] else [])
        with self._lock:
            if len(self._cache) > 20_000:
                self._cache.clear()
            self._cache[word] = out
        return out

    def encode(self, tokens: list[str]) -> list[str]:
        out: list[str] = []
        for tok in tokens:
            out.extend(self.encode_word(tok))
        return out


def split_sentences(text: str) -> list[str]:
    """Splits a paragraph into sentences without breaking common abbreviations."""
    t = text.strip()
    if not t:
        return []
    parts = re.split(r"(?<=[.!?])\s+(?=[\"“'(A-Z0-9])", t)
    merged: list[str] = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if merged and _ABBREV_RE.search(merged[-1]):
            merged[-1] = f"{merged[-1]} {p}"
        else:
            merged.append(p)
    return merged or [t]


def _find_model_root(base_dir: str) -> str | None:
    """Finds the extracted Argos package directory containing model/model.bin."""
    if not os.path.isdir(base_dir):
        return None
    if os.path.isfile(os.path.join(base_dir, "model", "model.bin")):
        return base_dir
    for entry in os.listdir(base_dir):
        sub = os.path.join(base_dir, entry)
        if os.path.isdir(sub) and os.path.isfile(os.path.join(sub, "model", "model.bin")):
            return sub
    return None


class OfflineNeuralTranslator:
    """Runs the local CTranslate2 en->pl neural model (CPU, ~30-60 ms/sentence)."""

    def __init__(self, model_dir: str = MODEL_DIR) -> None:
        self.model_dir = model_dir
        self._lock = threading.Lock()
        self._translator = None
        self._mode: str | None = None  # "bpe" or "sp"
        self._bpe: _SimpleBPE | None = None
        self._mt = None
        self._md = None
        self._sp = None

    def available(self) -> bool:
        return _find_model_root(self.model_dir) is not None

    def reset(self) -> None:
        with self._lock:
            self._translator = None
            self._mode = None
            self._bpe = None
            self._mt = None
            self._md = None
            self._sp = None

    def _ensure_loaded(self) -> None:
        if self._translator is not None:
            return
        with self._lock:
            if self._translator is not None:
                return
            root = _find_model_root(self.model_dir)
            if root is None:
                raise RuntimeError("Offline model is not installed")
            import ctranslate2

            bpe_path = os.path.join(root, "bpe.model")
            sp_path = os.path.join(root, "sentencepiece.model")
            if os.path.isfile(sp_path):
                import sentencepiece as spm

                sp = spm.SentencePieceProcessor()
                sp.load(sp_path)
                self._sp = sp
                self._mode = "sp"
            elif os.path.isfile(bpe_path):
                from sacremoses import MosesDetokenizer, MosesTokenizer

                self._bpe = _SimpleBPE(bpe_path)
                self._mt = MosesTokenizer(lang="en")
                self._md = MosesDetokenizer(lang="pl")
                self._mode = "bpe"
            else:
                raise RuntimeError(f"No tokenizer found in {root}")

            threads = min(4, max(1, os.cpu_count() or 2))
            self._translator = ctranslate2.Translator(
                os.path.join(root, "model"),
                device="cpu",
                compute_type="auto",
                inter_threads=1,
                intra_threads=threads,
            )
            log.info("Loaded offline CTranslate2 model (%s) from %s", self._mode, root)

    def translate(self, text: str) -> str:
        self._ensure_loaded()
        sentences = split_sentences(text)
        if not sentences:
            return ""
        if self._mode == "sp":
            batches = [self._sp.encode(s, out_type=str) for s in sentences]
        else:
            batches = [self._bpe.encode(self._mt.tokenize(s, escape=True)) for s in sentences]

        results = self._translator.translate_batch(
            batches,
            beam_size=4,
            max_decoding_length=256,
            no_repeat_ngram_size=3,
        )
        out_sentences: list[str] = []
        for res in results:
            toks = res.hypotheses[0] if res.hypotheses else []
            if self._mode == "sp":
                piece = self._sp.decode(toks)
            else:
                joined = " ".join(toks).replace("@@ ", "").replace("@@", "")
                piece = self._md.detokenize(joined.split(), unescape=True)
            if piece.strip():
                out_sentences.append(piece.strip())
        return " ".join(out_sentences).strip()


# --- Combined offline engine + asset downloader ------------------------------
class OfflineEngine:
    """Combines OfflineDictionary (fast, POS-grouped) + OfflineNeuralTranslator."""

    def __init__(
        self,
        dict_path: str = DICT_DB_PATH,
        model_dir: str = MODEL_DIR,
    ) -> None:
        self.dictionary = OfflineDictionary(dict_path)
        self.neural = OfflineNeuralTranslator(model_dir)
        self._download_lock = threading.Lock()

    def status(self) -> dict:
        dict_ok = self.dictionary.available()
        model_ok = self.neural.available()
        return {
            "dict_ready": dict_ok,
            "model_ready": model_ok,
            "ready": dict_ok or model_ok,
            "full_ready": dict_ok and model_ok,
        }

    def translate(self, text: str) -> OfflineResult:
        clean = text.strip()
        if not clean:
            raise RuntimeError("empty text")
        is_short = len(clean.split()) <= 3
        dict_hit = self.dictionary.lookup(clean) if (is_short and self.dictionary.available()) else None

        # Exact dictionary match for a single word or short phrase: instant & rich POS meanings
        if dict_hit is not None:
            primary, alts, is_exact = dict_hit
            if is_exact:
                return OfflineResult(primary, alts, "Offline (słownik)")
            # Inflected form (e.g. "improvements" -> lemma "improvement"): use neural for the
            # inflected form if installed, while keeping the dictionary POS meanings below it!
            if self.neural.available():
                try:
                    neural_tr = self.neural.translate(clean)
                    if neural_tr:
                        return OfflineResult(neural_tr, alts, "Offline")
                except Exception as e:  # noqa: BLE001
                    log.warning("Offline neural fallback failed: %s", e)
            return OfflineResult(primary, alts, "Offline (słownik)")

        if self.neural.available():
            tr = self.neural.translate(clean)
            if tr:
                return OfflineResult(tr, [], "Offline (model)")

        raise RuntimeError(
            "Pakiet offline nie jest zainstalowany — pobierz go w Ustawieniach (Tłumaczenie)"
        )

    def _resolve_argos_url(self) -> str:
        try:
            r = requests.get(ARGOS_INDEX_URL, timeout=10)
            r.raise_for_status()
            for entry in r.json():
                if entry.get("from_code") == "en" and entry.get("to_code") == "pl":
                    links = entry.get("links") or []
                    if links:
                        return links[0]
        except Exception as e:  # noqa: BLE001
            log.debug("Argos index lookup failed, using fallback URL: %s", e)
        return ARGOS_FALLBACK_URL

    @staticmethod
    def _download_file(url: str, dest: str, stage: str, on_progress=None) -> None:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        tmp = dest + ".part"
        try:
            with requests.get(url, stream=True, timeout=(10, 120)) as r:
                r.raise_for_status()
                total = int(r.headers.get("Content-Length") or 0)
                done = 0
                with open(tmp, "wb") as f:
                    for chunk in r.iter_content(chunk_size=128 * 1024):
                        if not chunk:
                            continue
                        f.write(chunk)
                        done += len(chunk)
                        if on_progress:
                            on_progress(stage, done, total)
            os.replace(tmp, dest)
        finally:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    def download_all(self, on_progress=None) -> dict:
        """Downloads any missing offline assets (WikDict SQLite + Argos CTranslate2 model)."""
        with self._download_lock:
            os.makedirs(OFFLINE_DIR, exist_ok=True)
            if not self.dictionary.available():
                self._download_file(WIKDICT_URL, self.dictionary.db_path, "dict", on_progress)
                self.dictionary.reset()
                self.dictionary._ensure_indexes()

            if not self.neural.available():
                url = self._resolve_argos_url()
                zip_path = os.path.join(OFFLINE_DIR, "translate-en_pl.argosmodel")
                tmp_dir = self.neural.model_dir + ".tmp"
                try:
                    self._download_file(url, zip_path, "model", on_progress)
                    if os.path.isdir(tmp_dir):
                        shutil.rmtree(tmp_dir, ignore_errors=True)
                    with zipfile.ZipFile(zip_path) as zf:
                        zf.extractall(tmp_dir)
                    if os.path.isdir(self.neural.model_dir):
                        shutil.rmtree(self.neural.model_dir, ignore_errors=True)
                    os.replace(tmp_dir, self.neural.model_dir)
                finally:
                    for leftover in (zip_path,):
                        if os.path.exists(leftover):
                            try:
                                os.remove(leftover)
                            except OSError:
                                pass
                    if os.path.isdir(tmp_dir):
                        shutil.rmtree(tmp_dir, ignore_errors=True)
                self.neural.reset()

            return self.status()
