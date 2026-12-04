"""Pronunciation: Microsoft Edge neural voices (online, US and UK accents) or the
built-in Windows voices (offline). Playback goes through MCI (winmm) on its own
thread; generated audio is cached on disk, and for a freshly shown popup it is
generated ahead of time (so clicking "▶" plays immediately)."""
from __future__ import annotations

import asyncio
import ctypes
import hashlib
import logging
import os
import queue
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

log = logging.getLogger(__name__)

_mci = ctypes.WinDLL("winmm").mciSendStringW
_mci.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_void_p]
_mci.restype = ctypes.c_uint

CACHE_DIR = os.path.join(tempfile.gettempdir(), "pdf_en_audio")
EDGE_TIMEOUT = 6.0      # s; after that we give up and use the Windows voice
EDGE_BACKOFF = 120.0    # s; after an Edge failure, go straight to Windows for this long


def _cache_path(*parts: str, ext: str) -> str:
    h = hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:20]
    return os.path.join(CACHE_DIR, f"{h}.{ext}")


class Speech:
    def __init__(self, cfg) -> None:
        self.cfg = cfg
        os.makedirs(CACHE_DIR, exist_ok=True)
        self._prune_cache()
        self._q: queue.Queue = queue.Queue()
        self._prefetch_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tts-pre")
        self._edge_down_until = 0.0
        self._open = False
        threading.Thread(target=self._loop, daemon=True, name="speech").start()

    # --- API (called from the UI thread) ---------------------------------
    def say(self, text: str, accent: str = "us", slow: bool = False) -> None:
        self._q.put(("say", text, accent, slow))

    def stop(self) -> None:
        self._q.put(("stop",))

    def prefetch(self, text: str) -> None:
        """Generates the default-accent pronunciation in the background, without playing it."""
        accent = self.cfg.get("accent", "us")

        def job():
            try:
                self._synthesize(text, accent, False)
            except Exception as e:  # noqa: BLE001
                log.debug("prefetch: %s", e)

        self._prefetch_pool.submit(job)

    # --- audio thread ----------------------------------------------------
    def _loop(self) -> None:
        while True:
            job = self._q.get()
            while not self._q.empty():  # only the most recent click matters
                job = self._q.get_nowait()
            try:
                if job[0] == "stop":
                    self._close()
                else:
                    self._play(self._synthesize(*job[1:]))
            except Exception:  # noqa: BLE001
                log.exception("Playback error")

    def _synthesize(self, text: str, accent: str, slow: bool) -> str:
        engine = self.cfg.get("tts_engine", "auto")
        if engine == "edge" or (engine == "auto" and time.monotonic() >= self._edge_down_until):
            try:
                return self._edge(text, accent, slow)
            except Exception as e:  # noqa: BLE001
                if engine == "edge":
                    raise
                self._edge_down_until = time.monotonic() + EDGE_BACKOFF
                log.warning("Edge TTS unavailable (%r) - using the Windows voice", e)
        return self._windows(text, accent, slow)

    def _edge(self, text: str, accent: str, slow: bool) -> str:
        import edge_tts  # lazy import: optional package

        voice = self.cfg.get("voice_uk" if accent == "uk" else "voice_us")
        rate = self.cfg.get("slow_rate", "-40%") if slow else "+0%"
        path = _cache_path("edge", voice, rate, text, ext="mp3")
        if not os.path.exists(path):
            tmp = f"{path}.{threading.get_ident()}.part"
            try:
                asyncio.run(asyncio.wait_for(
                    edge_tts.Communicate(text, voice, rate=rate).save(tmp), EDGE_TIMEOUT))
                os.replace(tmp, path)
            finally:
                if os.path.exists(tmp):
                    os.remove(tmp)
        return path

    def _windows(self, text: str, accent: str, slow: bool) -> str:
        from winrt.windows.media.speechsynthesis import SpeechSynthesizer
        from winrt.windows.storage.streams import DataReader

        voices = list(SpeechSynthesizer.all_voices)
        want = "en-GB" if accent == "uk" else "en-US"
        pref = (self.cfg.get("windows_voice") or "").lower()
        cand = [v for v in voices if v.language == want] or \
               [v for v in voices if v.language.startswith("en")]
        if not cand:
            raise RuntimeError("No English voice installed in Windows")
        voice = next((v for v in cand if pref and pref in v.display_name.lower()), cand[0])
        rate = 0.6 if slow else 1.0
        path = _cache_path("win", voice.display_name, str(rate), text, ext="wav")
        if os.path.exists(path):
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

        data = asyncio.run(run())
        tmp = f"{path}.{threading.get_ident()}.part"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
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
            files = sorted((os.path.join(CACHE_DIR, f) for f in os.listdir(CACHE_DIR)),
                           key=os.path.getmtime)
            for f in files[:-limit] if len(files) > limit else []:
                os.remove(f)
        except OSError:
            pass
