import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pdf_en import config as config_mod  # noqa: E402
from pdf_en.app import App  # noqa: E402
from pdf_en.config import Config, resolve_theme  # noqa: E402
from pdf_en.ocr import OcrWord, clean_word, pick_word  # noqa: E402
from pdf_en.phonetics import Phonetics, arpabet_to_ipa, normalize_ipa  # noqa: E402
from pdf_en.speech import (  # noqa: E402
    EDGE_VOICES_EXTRA,
    EDGE_VOICES_UK,
    EDGE_VOICES_US,
    Speech,
    extra_accent_label,
    normalize_slow_rate,
    slow_rate_to_win_multiplier,
    voice_short_name,
)
from pdf_en.translate import Translation, Translator, clean_selection, parse_google  # noqa: E402

DICT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "pdf_en", "data", "cmudict.dict")


class IpaTest(unittest.TestCase):
    def test_conversion(self):
        cases = {
            "D EY1 T AH0": "ˈdeɪtə",                  # data
            "TH ER1 OW0": "ˈθɝoʊ",                    # thorough
            "K AE1 T": "kæt",                          # one syllable: no stress mark
            "AH0 B AW1 T": "əˈbaʊt",                   # about
            "IH2 N F ER0 M EY1 SH AH0 N": "ˌɪnfɚˈmeɪʃən",  # information
            "IH0 K S T R IY1 M": "ɪkˈstrim",           # extreme: onset "str"
            "AH0 P L AY1": "əˈplaɪ",                    # apply: onset "pl"
            "K AA1 N T R AE2 K T": "ˈkɑnˌtrækt",       # contract
        }
        for arpa, ipa in cases.items():
            self.assertEqual(arpabet_to_ipa(arpa.split()), ipa, arpa)

    def test_dictionary_lookup(self):
        ph = Phonetics(DICT)
        self.assertEqual(ph.ipa_word("pronunciation"), "proʊˌnʌnsiˈeɪʃən")
        self.assertEqual(ph.ipa_word("Data"), "ˈdeɪtə")
        self.assertIsNotNone(ph.ipa_word("author's"))
        self.assertIsNone(ph.ipa_word("qwzxv"))
        self.assertEqual(ph.ipa_text("take into account"), "teɪk ˈɪntu əˈkaʊnt")
        self.assertIn("‹qwzxv›", ph.ipa_text("the qwzxv"))
        self.assertIsNone(ph.ipa_text("word " * 30, max_words=25))

    def test_online_parse(self):
        data = [{"phonetic": "/ˈθʌɹə/", "phonetics": [
            {"text": "/ˈθʌɹə/", "audio": "https://x/thorough-uk.mp3"},
            {"text": "/ˈθɜɹoʊ/", "audio": "https://x/thorough-us.mp3"}]}]
        p = Phonetics._parse_online("thorough", data)
        self.assertEqual((p.uk, p.us), ("ˈθʌrə", "ˈθɜroʊ"))
        self.assertEqual(set(p.audio), {"uk", "us"})
        data = [{"phonetics": [{"text": "/ˈdeɪtə/", "audio": "//x/data-ie-uk-us.mp3"}]}]
        p = Phonetics._parse_online("data", data)
        self.assertEqual(p.uk, "ˈdeɪtə")
        self.assertTrue(p.audio["us"].startswith("https://"))
        self.assertIsNone(Phonetics._parse_online("x", {"title": "No Definitions Found"}))
        self.assertEqual(normalize_ipa("/ˈskɛ.dʒu.əl/"), "ˈskɛdʒuəl")


class TextTest(unittest.TestCase):
    def test_clean_selection(self):
        raw = "The transla-\r\ntion of this\r\nparagraph  is\u00a0hard."
        self.assertEqual(clean_selection(raw), "The translation of this paragraph is hard.")
        # Ligatures and hyphen with trailing space before newline
        pdf_raw = "A \ufb01le with \ufb02ow and e\ufb00ect transla- \r\n tion"
        self.assertEqual(clean_selection(pdf_raw), "A file with flow and effect translation")

    def test_clean_word(self):
        self.assertEqual(clean_word("“dog.”"), "dog")
        self.assertEqual(clean_word("author’s,"), "author's")
        self.assertEqual(clean_word("\ufb01nding"), "finding")
        self.assertIsNone(clean_word("12.5%"))
        self.assertIsNone(clean_word("—"))

    def test_parse_google(self):
        j = {"sentences": [{"trans": "niedźwiedź", "orig": "bear"}],
             "dict": [{"pos": "noun", "terms": ["niedźwiedź", "miś"]},
                      {"pos": "verb", "terms": ["znieść", "ponieść"]}]}
        tr = parse_google(j)
        self.assertEqual(tr.text, "niedźwiedź")
        self.assertEqual(tr.alternatives[0], ("rzecz.", ["niedźwiedź", "miś"]))
        self.assertEqual(tr.alternatives[1][0], "czas.")


class TargetTest(unittest.TestCase):
    class _Cfg:
        def __init__(self, **values):
            self.values = values

        def get(self, key, default=None):
            return self.values.get(key, default)

    def test_known_viewers_and_extras(self):
        cfg = self._Cfg(all_apps=False, target_processes=["MSEdge.exe"])
        for exe in ("pdfxcview.exe", "acrobat.exe", "acrord32.exe", "foxitpdfreader.exe",
                    "sumatrapdf.exe", "msedge.exe"):
            self.assertTrue(Config.is_target(cfg, exe), exe)
        self.assertTrue(Config.is_target(cfg, "PDFXCview.exe"))
        self.assertFalse(Config.is_target(cfg, "notepad.exe"))
        self.assertFalse(Config.is_target(cfg, ""))
        self.assertTrue(Config.is_target(self._Cfg(all_apps=True), "notepad.exe"))

    def test_config_reload_invalid_json_and_types(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "config.json")
            with mock.patch.object(config_mod, "APP_DIR", tmp), \
                 mock.patch.object(config_mod, "CONFIG_PATH", cfg_path):
                # Non-object JSON must not crash or overwrite the file
                with open(cfg_path, "w", encoding="utf-8") as f:
                    f.write("[1, 2, 3]")
                c = Config()
                self.assertEqual(c.get("translator"), "google")
                with open(cfg_path, encoding="utf-8") as f:
                    self.assertEqual(f.read(), "[1, 2, 3]")

                # Invalid field types fall back to defaults instead of crashing
                with open(cfg_path, "w", encoding="utf-8") as f:
                    f.write('{"target_processes": null, "font_size": "huge", "enabled": "yes"}')
                c.reload()
                self.assertEqual(c.get("target_processes"), [])
                self.assertEqual(c.get("font_size"), 11)
                self.assertIs(c.get("enabled"), True)
                self.assertFalse(c.is_target("notepad.exe"))


class PickWordTest(unittest.TestCase):
    def test_pick(self):
        lines = [[OcrWord("The", 0, 0, 30, 20), OcrWord("quick", 40, 0, 50, 20)],
                 [OcrWord("fox", 0, 30, 30, 20)]]
        self.assertEqual(pick_word(lines, 60, 10, pad=3)[0].text, "quick")
        self.assertEqual(pick_word(lines, 32, 10, pad=3)[0].text, "The")   # just beside it
        self.assertEqual(pick_word(lines, 10, 40, pad=3)[0].text, "fox")
        self.assertIsNone(pick_word(lines, 200, 200, pad=3))


class VoicesAndThemeTest(unittest.TestCase):
    def test_voice_catalog_and_helpers(self):
        self.assertGreaterEqual(len(EDGE_VOICES_US), 5)
        self.assertGreaterEqual(len(EDGE_VOICES_UK), 4)
        self.assertGreaterEqual(len(EDGE_VOICES_EXTRA), 5)
        self.assertEqual(extra_accent_label("en-AU-NatashaNeural"), "AU")
        self.assertEqual(extra_accent_label("en-CA-LiamNeural"), "CA")
        self.assertEqual(extra_accent_label("en-IE-EmilyNeural"), "IE")
        self.assertEqual(extra_accent_label(""), "")
        self.assertEqual(voice_short_name("en-US-AriaNeural"), "Aria")
        self.assertEqual(voice_short_name("en-AU-WilliamMultilingualNeural"), "William")

    def test_slow_rate_normalization(self):
        self.assertEqual(normalize_slow_rate("-40%"), "-40%")
        self.assertEqual(normalize_slow_rate("invalid"), "-40%")
        self.assertEqual(normalize_slow_rate("-95%"), "-80%")
        self.assertAlmostEqual(slow_rate_to_win_multiplier("-40%"), 0.6)
        self.assertAlmostEqual(slow_rate_to_win_multiplier("-80%"), 0.3)

    def test_resolve_edge_voice(self):
        cfg = TargetTest._Cfg(
            voice_us="en-US-AndrewNeural",
            voice_uk="en-GB-RyanNeural",
            voice_extra="en-IE-EmilyNeural",
        )
        sp = Speech.__new__(Speech)
        sp.cfg = cfg
        self.assertEqual(sp._resolve_edge_voice("us", None), "en-US-AndrewNeural")
        self.assertEqual(sp._resolve_edge_voice("uk", None), "en-GB-RyanNeural")
        self.assertEqual(sp._resolve_edge_voice("extra", None), "en-IE-EmilyNeural")
        self.assertEqual(sp._resolve_edge_voice("us", "en-US-GuyNeural"), "en-US-GuyNeural")

    def test_resolve_theme(self):
        self.assertEqual(resolve_theme("light"), "light")
        self.assertEqual(resolve_theme("dark"), "dark")
        self.assertIn(resolve_theme("auto"), ("light", "dark"))

    def test_mymemory_rejects_error_status(self):
        class _Resp:
            def raise_for_status(self):
                pass

            def json(self):
                return {
                    "responseStatus": 429,
                    "responseDetails": "LIMIT EXCEEDED",
                    "responseData": {"translatedText": "MYMEMORY WARNING"},
                }

        class _Sess:
            def get(self, *a, **kw):
                return _Resp()

        tr = Translator(TargetTest._Cfg())
        tr._session = lambda: _Sess()
        with self.assertRaises(RuntimeError):
            tr._mymemory("hello")

    def test_translator_fallback_does_not_poison_cache(self):
        cfg = TargetTest._Cfg(translator="deepl", deepl_api_key="")
        tr = Translator(cfg)
        deepl_calls = 0

        def fake_deepl(text):
            nonlocal deepl_calls
            deepl_calls += 1
            if not cfg.values["deepl_api_key"]:
                raise RuntimeError("no DeepL key")
            return Translation("witaj (DeepL)", provider="DeepL")

        tr._deepl = fake_deepl
        tr._google = lambda text: Translation("cześć (Google)", provider="Google")

        # First call falls back to Google and must NOT be cached under 'deepl|hello'
        res1 = tr.translate("hello")
        self.assertEqual(res1.provider, "Google")
        self.assertEqual(deepl_calls, 1)

        # Once the DeepL key is configured, DeepL must be used and then cached
        cfg.values["deepl_api_key"] = "secret:fx"
        res2 = tr.translate("hello")
        self.assertEqual(res2.provider, "DeepL")
        self.assertEqual(deepl_calls, 2)

        # Cached primary result avoids a third DeepL call
        res3 = tr.translate("hello")
        self.assertEqual(res3.text, "witaj (DeepL)")
        self.assertEqual(deepl_calls, 2)

    def test_mymemory_truncates_at_word_boundary_with_ellipsis(self):
        seen = {}

        class _Resp:
            def raise_for_status(self):
                pass

            def json(self):
                return {"responseStatus": 200, "responseData": {"translatedText": "przetłumaczone"}}

        class _Sess:
            def get(self, url, params=None, timeout=None):
                seen["q"] = params["q"]
                return _Resp()

        tr = Translator(TargetTest._Cfg())
        tr._session = lambda: _Sess()
        long_text = "word " * 130  # 650 chars
        res = tr._mymemory(long_text)
        self.assertLessEqual(len(seen["q"]), 500)
        self.assertTrue(seen["q"].endswith("word"))
        self.assertTrue(res.text.endswith(" …"))

    def test_stale_selection_does_not_clear_pending_flag(self):
        app = App.__new__(App)
        app.req = 2
        app._selection_req = 2
        app.selection_pending = True

        # Stale selection result (req=1) must leave selection_pending intact for req=2
        app._on_selection_text(1, (10, 10), (0, 0), None)
        self.assertTrue(app.selection_pending)

        # Matching result (req=2) clears selection_pending
        app._on_selection_text(2, (10, 10), (0, 0), None)
        self.assertFalse(app.selection_pending)


if __name__ == "__main__":
    unittest.main()
