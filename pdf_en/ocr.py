"""The word under the cursor: a small screen capture + the built-in Windows OCR
(Windows.Media.Ocr). Works with any program, including scanned PDFs."""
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
_LIGATURES = str.maketrans({
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\ufb05": "st",
    "\ufb06": "st",
})


@dataclass
class OcrWord:
    text: str
    x: float
    y: float
    w: float
    h: float


@dataclass
class HoverHit:
    word: str                         # the word with surrounding punctuation removed
    rect: tuple[int, int, int, int]   # left, top, right, bottom (screen coordinates)
    line: str                         # the whole line (context)


def clean_word(raw: str) -> str | None:
    w = raw.translate(_LIGATURES).replace("’", "'").replace("‘", "'")
    w = _EDGE_PUNCT.sub("", w)
    if not w or not _HAS_LETTER.search(w) or len(w) > 45:
        return None
    return w


def pick_word(lines: list[list[OcrWord]], px: float, py: float, pad: float):
    """Returns (word, line) containing the point; if nothing contains it, the nearest
    word within `pad` (the cursor resting just beside a letter)."""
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
            log.exception("OCR language %s is not available", language)
        self.engine = eng or OcrEngine.try_create_from_user_profile_languages()
        if self.engine is None:
            raise RuntimeError("No Windows OCR engine (install the English language pack)")

    def recognize(self, img: Image.Image) -> list[list[OcrWord]]:
        data = img.convert("RGBA").tobytes("raw", "BGRA")
        dw = DataWriter()
        bmp = None
        try:
            dw.write_bytes(data)
            bmp = SoftwareBitmap.create_copy_from_buffer(
                dw.detach_buffer(), BitmapPixelFormat.BGRA8, img.width, img.height,
                BitmapAlphaMode.PREMULTIPLIED)

            async def run():
                return await self.engine.recognize_async(bmp)

            result = asyncio.run(run())
        finally:
            if bmp is not None:
                bmp.close()
            dw.close()
        out = []
        for line in result.lines:
            words = []
            for w in line.words:
                b = w.bounding_rect
                words.append(OcrWord(w.text, b.x, b.y, b.width, b.height))
            out.append(words)
        return out

    def word_at(self, x: int, y: int) -> HoverHit | None:
        """Runs OCR on the screen area around (x, y) and picks the word under the cursor."""
        scale = winapi.monitor_scale(x, y)
        w, h = int(640 * scale), int(110 * scale)
        vl, vt, vr, vb = winapi.virtual_screen()
        left = max(vl, min(x - w // 2, vr - w))
        top = max(vt, min(y - h // 2, vb - h))
        img = winapi.capture(left, top, w, h)
        # Windows OCR reads text best at about 20-40 px tall, so small PDF print
        # is scaled up first.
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
