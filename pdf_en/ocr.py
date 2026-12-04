"""Słowo pod kursorem: zrzut fragmentu ekranu + wbudowany OCR Windows
(Windows.Media.Ocr). Działa z każdym programem, także ze skanami PDF."""
from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass

from PIL import Image
from winrt.windows.globalization import Language
from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
from winrt.windows.media.ocr import OcrEngine
from winrt.windows.storage.streams import DataWriter

from . import winapi

log = logging.getLogger(__name__)

_EDGE_PUNCT = re.compile(r"^[^\w]+|[^\w]+$")
_HAS_LETTER = re.compile(r"[A-Za-z]")


@dataclass
class OcrWord:
    text: str
    x: float
    y: float
    w: float
    h: float


@dataclass
class HoverHit:
    word: str                         # słowo oczyszczone z interpunkcji
    rect: tuple[int, int, int, int]   # left, top, right, bottom (ekran)
    line: str                         # cała linia (kontekst)


def clean_word(raw: str) -> str | None:
    w = raw.replace("’", "'").replace("‘", "'")
    w = _EDGE_PUNCT.sub("", w)
    if not w or not _HAS_LETTER.search(w) or len(w) > 45:
        return None
    return w


def pick_word(lines: list[list[OcrWord]], px: float, py: float, pad: float):
    """Zwraca (słowo, linia) zawierające punkt; przy braku trafienia: najbliższe
    słowo w promieniu `pad` (kursor tuż obok litery)."""
    best = None
    for words in lines:
        for wd in words:
            dx = max(wd.x - px, 0, px - (wd.x + wd.w))
            dy = max(wd.y - py, 0, py - (wd.y + wd.h))
            dist = (dx * dx + dy * dy) ** 0.5
            if dist <= pad and (best is None or dist < best[0]):
                best = (dist, wd, words)
    if best is None:
        return None
    return best[1], best[2]


class Ocr:
    def __init__(self, language: str = "en-US") -> None:
        eng = None
        try:
            eng = OcrEngine.try_create_from_language(Language(language))
        except Exception:  # noqa: BLE001
            log.exception("OCR %s niedostępny", language)
        self.engine = eng or OcrEngine.try_create_from_user_profile_languages()
        if self.engine is None:
            raise RuntimeError("Brak silnika OCR Windows (doinstaluj pakiet języka angielskiego)")

    def recognize(self, img: Image.Image) -> list[list[OcrWord]]:
        data = img.convert("RGBA").tobytes("raw", "BGRA")
        dw = DataWriter()
        dw.write_bytes(data)
        bmp = SoftwareBitmap.create_copy_from_buffer(
            dw.detach_buffer(), BitmapPixelFormat.BGRA8, img.width, img.height,
            BitmapAlphaMode.PREMULTIPLIED)

        async def run():
            return await self.engine.recognize_async(bmp)

        result = asyncio.run(run())
        out = []
        for line in result.lines:
            words = []
            for w in line.words:
                b = w.bounding_rect
                words.append(OcrWord(w.text, b.x, b.y, b.width, b.height))
            out.append(words)
        return out

    def word_at(self, x: int, y: int) -> HoverHit | None:
        """OCR fragmentu ekranu wokół (x, y) i wybór słowa pod kursorem."""
        scale = winapi.monitor_scale(x, y)
        w, h = int(640 * scale), int(110 * scale)
        vl, vt, vr, vb = winapi.virtual_screen()
        left = max(vl, min(x - w // 2, vr - w))
        top = max(vt, min(y - h // 2, vb - h))
        img = winapi.capture(left, top, w, h)
        # OCR Windows najlepiej czyta tekst o wysokości ~20-40 px: drobny druk
        # z PDF powiększamy.
        factor = 2.0 if scale < 1.75 else 1.5
        big = img.resize((int(w * factor), int(h * factor)), Image.LANCZOS)
        lines = self.recognize(big)
        hit = pick_word(lines, (x - left) * factor, (y - top) * factor, pad=3 * factor * scale)
        if hit is None:
            return None
        wd, line_words = hit
        word = clean_word(wd.text)
        if word is None:
            return None
        rect = (int(left + wd.x / factor), int(top + wd.y / factor),
                int(left + (wd.x + wd.w) / factor), int(top + (wd.y + wd.h) / factor))
        return HoverHit(word, rect, " ".join(t.text for t in line_words))
