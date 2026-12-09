"""Pronunciation: Microsoft Edge neural voices (online, multiple US/UK/AU/CA/IE voices)
or built-in Windows voices (offline). Playback goes through MCI (winmm) on its own
thread; generated audio is cached on disk, and for a freshly shown popup it is
generated ahead of time (so clicking "▶" plays immediately)."""
from __future__ import annotations

import asyncio
import ctypes
import hashlib
import logging
import os
import queue
import re
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

log = logging.getLogger(__name__)

_mci = ctypes.WinDLL("winmm").mciSendStringW
_mci.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_void_p]
_mci.restype = ctypes.c_uint

CACHE_DIR = os.path.join(tempfile.gettempdir(), "pdf_en_audio")
EDGE_TIMEOUT = 10.0     # s; enough for connect + 1 fast retry before falling back
EDGE_BACKOFF = 25.0     # s; short backoff after offline/network errors or repeated failures

EDGE_VOICES_US: tuple[tuple[str, str], ...] = (
    ("en-US-AriaNeural", "Aria (kobieta, US)"),
    ("en-US-AvaNeural", "Ava (kobieta, US)"),
    ("en-US-JennyNeural", "Jenny (kobieta, US)"),
    ("en-US-EmmaNeural", "Emma (kobieta, US)"),
    ("en-US-AndrewNeural", "Andrew (mężczyzna, US)"),
    ("en-US-BrianNeural", "Brian (mężczyzna, US)"),
    ("en-US-GuyNeural", "Guy (mężczyzna, US)"),
    ("en-US-ChristopherNeural", "Christopher (mężczyzna, US)"),
)

EDGE_VOICES_UK: tuple[tuple[str, str], ...] = (
    ("en-GB-SoniaNeural", "Sonia (kobieta, UK)"),
    ("en-GB-LibbyNeural", "Libby (kobieta, UK)"),
    ("en-GB-MaisieNeural", "Maisie (kobieta, UK)"),
    ("en-GB-RyanNeural", "Ryan (mężczyzna, UK)"),
    ("en-GB-ThomasNeural", "Thomas (mężczyzna, UK)"),
)

EDGE_VOICES_EXTRA: tuple[tuple[str, str], ...] = (
    ("", "Wyłączony (ukryj przycisk)"),
    ("en-AU-NatashaNeural", "Natasha (kobieta, AU)"),
    ("en-AU-WilliamMultilingualNeural", "William (mężczyzna, AU)"),
    ("en-CA-ClaraNeural", "Clara (kobieta, CA)"),
    ("en-CA-LiamNeural", "Liam (mężczyzna, CA)"),
    ("en-IE-EmilyNeural", "Emily (kobieta, IE)"),
    ("en-IE-ConnorNeural", "Connor (mężczyzna, IE)"),
)

_RATE_RE = re.compile(r"^([+-])(\d{1,3})%$")


def normalize_slow_rate(rate: str | None) -> str:
    m = _RATE_RE.match((rate or "").strip())
    if not m:
        return "-40%"
    sign, num = m.group(1), int(m.group(2))
    if sign == "-":
        num = min(num, 80)
    else:
        num = min(num, 50)
    return f"{sign}{num}%"


def slow_rate_to_win_multiplier(rate: str | None) -> float:
    norm = normalize_slow_rate(rate)
    pct = int(norm[:-1])
    return max(0.3, min(2.0, 1.0 + pct / 100.0))


def extra_accent_label(voice: str | None) -> str:
    if not voice:
        return ""
    parts = voice.split("-")
    if len(parts) >= 2 and len(parts[1]) == 2:
        code = parts[1].upper()
        return "UK" if code == "GB" else code
    return "Głos 3"


def voice_short_name(voice: str | None) -> str:
    if not voice:
        return ""
    parts = voice.split("-")
    name = parts[-1] if parts else voice
    for suffix in ("MultilingualNeural", "Neural"):
        if name.endswith(suffix):
            name = name[:-len(suffix)]
    return name


_VOICE_GENDER: dict[str, str] = {
    val: ("female" if "kobieta" in lbl.lower() else "male")
    for val, lbl in (EDGE_VOICES_US + EDGE_VOICES_UK + EDGE_VOICES_EXTRA)
    if val
}


def edge_voice_gender(voice: str | None) -> str | None:
    if not voice:
        return None
    return _VOICE_GENDER.get(voice)


def list_windows_voices() -> list[tuple[str, str]]:
    """Returns installed English Windows voices as [(display_name, language), ...]."""
    try:
        from winrt.windows.media.speechsynthesis import SpeechSynthesizer
        return [
            (v.display_name, v.language)
            for v in SpeechSynthesizer.all_voices
            if v.language.lower().startswith("en")
        ]
    except Exception:  # noqa: BLE001
        return []


def _cache_path(*parts: str, ext: str) -> str:
    h = hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:20]
    return os.path.join(CACHE_DIR, f"{h}.{ext}")


def _valid_cached(path: str) -> bool:
    return os.path.exists(path) and os.path.getsize(path) > 0


class Speech:
    def __init__(self, cfg) -> None:
        self.cfg = cfg
        os.makedirs(CACHE_DIR, exist_ok=True)
        self._prune_cache()
        self._q: queue.Queue = queue.Queue()
        self._prefetch_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tts-pre")
        self._lock = threading.Lock()
        self._path_locks: dict[str, threading.Lock] = {}
        self._synth_count = 0
        self._edge_down_until = 0.0
        self._edge_fail_streak = 0
        self._prefetch_seq = 0
        self._open = False
        threading.Thread(target=self._loop, daemon=True, name="speech").start()

    def _path_lock(self, path: str) -> threading.Lock:
        with self._lock:
            lock = self._path_locks.get(path)
            if lock is None:
                if len(self._path_locks) > 512:
                    # Drop unlocked entries so the dict doesn't grow unbounded
                    self._path_locks = {k: v for k, v in self._path_locks.items() if v.locked()}
                lock = threading.Lock()
                self._path_locks[path] = lock
            return lock

    def _maybe_prune(self) -> None:
        with self._lock:
            self._synth_count += 1
            should_prune = self._synth_count % 50 == 0
        if should_prune:
            self._prune_cache()

    # --- API (called from the UI thread) ---------------------------------
    def say(
        self,
        text: str,
        accent: str = "us",
        slow: bool = False,
        voice_override: str | None = None,
        engine_override: str | None = None,
        on_done=None,
        on_error=None,
    ) -> None:
        self._q.put(("say", text, accent, slow, voice_override, engine_override, on_done, on_error))

    def stop(self) -> None:
        self._q.put(("stop",))

    def shutdown(self) -> None:
        self._q.put(("quit",))
        self._prefetch_pool.shutdown(wait=False)

    def reset_backoff(self) -> None:
        with self._lock:
            self._edge_down_until = 0.0
            self._edge_fail_streak = 0

    def prefetch(self, text: str) -> None:
        """Generates the default-accent Edge pronunciation in the background, without playing it.
        Only the latest hovered/selected text is prefetched, and a background prefetch failure
        never triggers global Edge backoff or Windows fallback synthesis."""
        if self.cfg.get("offline_mode"):
            return
        engine = self.cfg.get("tts_engine", "auto")
        if engine == "windows":
            return
        accent = self.cfg.get("accent", "us")
        if accent == "extra" and not self.cfg.get("voice_extra"):
            accent = "us"
        with self._lock:
            if time.monotonic() < self._edge_down_until:
                return
            self._prefetch_seq += 1
            seq = self._prefetch_seq

        def job():
            with self._lock:
                if seq != self._prefetch_seq or time.monotonic() < self._edge_down_until:
                    return
            try:
                self._edge(text, accent, False)
                with self._lock:
                    self._edge_fail_streak = 0
            except Exception as e:  # noqa: BLE001
                log.debug("prefetch skipped (%s): %s", type(e).__name__, e)

        self._prefetch_pool.submit(job)

    # --- audio thread ----------------------------------------------------
    def _loop(self) -> None:
        while True:
            job = self._q.get()
            while not self._q.empty():  # only the most recent click matters
                nxt = self._q.get_nowait()
                if job[0] == "quit" or nxt[0] == "quit":
                    job = ("quit",)
                    break
                job = nxt
            try:
                if job[0] == "quit":
                    self._close()
                    return
                if job[0] == "stop":
                    self._close()
                else:
                    _, text, accent, slow, voice_override, engine_override, on_done, on_error = job
                    try:
                        path = self._synthesize(
                            text, accent, slow,
                            voice_override=voice_override,
                            engine_override=engine_override,
                        )
                        self._play(path)
                        if on_done:
                            on_done()
                    except Exception as e:  # noqa: BLE001
                        log.exception("Playback error")
                        if on_error:
                            on_error(e)
            except Exception:  # noqa: BLE001
                log.exception("Audio loop error")

    def _synthesize(
        self,
        text: str,
        accent: str,
        slow: bool,
        voice_override: str | None = None,
        engine_override: str | None = None,
    ) -> str:
        engine = engine_override or self.cfg.get("tts_engine", "auto")
        if engine_override is None and self.cfg.get("offline_mode"):
            engine = "windows"
        with self._lock:
            edge_ready = time.monotonic() >= self._edge_down_until
        if engine == "edge" or (engine == "auto" and edge_ready):
            try:
                path = self._edge(text, accent, slow, voice_override=voice_override)
                with self._lock:
                    self._edge_fail_streak = 0
                    self._edge_down_until = 0.0
                return path
            except Exception as e:  # noqa: BLE001
                if engine == "edge":
                    raise
                # Only trigger short backoff on hard network errors or consecutive failures,
                # never lock Edge out for minutes on a single transient timeout.
                is_net_err = isinstance(e, OSError) and not isinstance(e, TimeoutError)
                with self._lock:
                    self._edge_fail_streak += 1
                    if is_net_err or self._edge_fail_streak >= 2:
                        self._edge_down_until = time.monotonic() + EDGE_BACKOFF
                log.warning("Edge TTS unavailable (%r) - using the Windows voice", e)
        win_override = voice_override if engine == "windows" else None
        return self._windows(text, accent, slow, voice_override=win_override)

    def _resolve_edge_voice(self, accent: str, voice_override: str | None) -> str:
        if voice_override:
            return voice_override
        if accent == "uk":
            return self.cfg.get("voice_uk") or "en-GB-SoniaNeural"
        if accent == "extra":
            return self.cfg.get("voice_extra") or self.cfg.get("voice_us") or "en-US-AriaNeural"
        return self.cfg.get("voice_us") or "en-US-AriaNeural"

    def _edge(self, text: str, accent: str, slow: bool, voice_override: str | None = None) -> str:
        import edge_tts  # lazy import: optional package

        voice = self._resolve_edge_voice(accent, voice_override)
        rate = normalize_slow_rate(self.cfg.get("slow_rate", "-40%")) if slow else "+0%"
        path = _cache_path("edge", voice, rate, text, ext="mp3")
        if _valid_cached(path):
            return path
        with self._path_lock(path):
            if _valid_cached(path):
                return path
            tmp = f"{path}.{threading.get_ident()}.part"
            try:
                comm = edge_tts.Communicate(
                    text,
                    voice,
                    rate=rate,
                    connect_timeout=5,
                    receive_timeout=int(EDGE_TIMEOUT),
                    max_retries=1,
                    retry_delay=0.5,
                )
                asyncio.run(asyncio.wait_for(comm.save(tmp), EDGE_TIMEOUT))
                if not os.path.exists(tmp) or os.path.getsize(tmp) == 0:
                    raise RuntimeError("Edge TTS returned empty audio")
                os.replace(tmp, path)
            finally:
                if os.path.exists(tmp):
                    os.remove(tmp)
        self._maybe_prune()
        return path

    def _windows(self, text: str, accent: str, slow: bool, voice_override: str | None = None) -> str:
        from winrt.windows.media.speechsynthesis import SpeechSynthesizer
        from winrt.windows.storage.streams import DataReader

        voices = list(SpeechSynthesizer.all_voices)
        want = "en-GB" if accent == "uk" else "en-US"
        if accent == "extra":
            extra = self.cfg.get("voice_extra") or ""
            parts = extra.split("-")
            if len(parts) >= 2:
                want = f"{parts[0]}-{parts[1]}"
        pref = (voice_override if voice_override is not None else (self.cfg.get("windows_voice") or "")).lower()
        cand = [v for v in voices if v.language == want] or \
               [v for v in voices if v.language.startswith("en")]
        if not cand:
            raise RuntimeError("No English voice installed in Windows")
        voice = next((v for v in cand if pref and pref in v.display_name.lower()), None)
        if voice is None and pref:
            voice = next((v for v in voices if v.language.startswith("en") and pref in v.display_name.lower()), None)
        if voice is None and not pref:
            # Auto Windows voice: match the gender of the selected Edge voice if available
            # (e.g. Microsoft Zira for female voices instead of defaulting to Microsoft David).
            want_gender = edge_voice_gender(self._resolve_edge_voice(accent, None))
            if want_gender is not None:
                from winrt.windows.media.speechsynthesis import VoiceGender

                target_g = VoiceGender.FEMALE if want_gender == "female" else VoiceGender.MALE
                voice = next((v for v in cand if getattr(v, "gender", None) == target_g), None)
        if voice is None:
            voice = cand[0]
        log.debug("Windows TTS voice selected: %s (%s)", voice.display_name, voice.language)
        rate = slow_rate_to_win_multiplier(self.cfg.get("slow_rate", "-40%")) if slow else 1.0
        path = _cache_path("win", voice.display_name, f"{rate:.2f}", text, ext="wav")
        if _valid_cached(path):
            return path

        async def run() -> bytes:
            synth = SpeechSynthesizer()
            synth.voice = voice
            synth.options.speaking_rate = rate
            stream = await synth.synthesize_text_to_stream_async(text)
            reader = DataReader(stream.get_input_stream_at(0))
            n = await reader.load_async(stream.size)
            buf = bytearray(n)
            reader.read_bytes(buf)
            return bytes(buf)

        with self._path_lock(path):
            if _valid_cached(path):
                return path
            data = asyncio.run(run())
            if not data:
                raise RuntimeError("Windows TTS returned empty audio")
            tmp = f"{path}.{threading.get_ident()}.part"
            try:
                with open(tmp, "wb") as f:
                    f.write(data)
                os.replace(tmp, path)
            finally:
                if os.path.exists(tmp):
                    os.remove(tmp)
        self._maybe_prune()
        return path

    def _close(self) -> None:
        if self._open:
            _mci("close pdfen", None, 0, None)
            self._open = False

    def _play(self, path: str) -> None:
        self._close()
        err = _mci(f'open "{path}" type mpegvideo alias pdfen', None, 0, None)
        if err:
            raise RuntimeError(f"MCI open error {err}: {path}")
        self._open = True
        _mci("play pdfen", None, 0, None)

    @staticmethod
    def _prune_cache(limit: int = 400) -> None:
        try:
            now = time.time()
            files: list[str] = []
            for entry in os.listdir(CACHE_DIR):
                full = os.path.join(CACHE_DIR, entry)
                if entry.endswith(".part"):
                    try:
                        if now - os.path.getmtime(full) > 60:
                            os.remove(full)
                    except OSError:
                        pass
                    continue
                files.append(full)
            if len(files) > limit:
                files.sort(key=os.path.getmtime)
                for f in files[:-limit]:
                    try:
                        os.remove(f)
                    except OSError:
                        pass
        except OSError:
            pass
