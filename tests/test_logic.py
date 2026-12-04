import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pdf_en.config import Config  # noqa: E402
from pdf_en.ocr import OcrWord, clean_word, pick_word  # noqa: E402
from pdf_en.phonetics import Phonetics, arpabet_to_ipa, normalize_ipa  # noqa: E402
from pdf_en.translate import clean_selection, parse_google  # noqa: E402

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
        raw = "The transla-\r\ntion of this\r\nparagraph  is hard."
        self.assertEqual(clean_selection(raw), "The translation of this paragraph is hard.")

    def test_clean_word(self):
        self.assertEqual(clean_word("“dog.”"), "dog")
        self.assertEqual(clean_word("author’s,"), "author's")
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
        self.assertFalse(Config.is_target(cfg, "notepad.exe"))
        self.assertFalse(Config.is_target(cfg, ""))
        self.assertTrue(Config.is_target(self._Cfg(all_apps=True), "notepad.exe"))


class PickWordTest(unittest.TestCase):
    def test_pick(self):
        lines = [[OcrWord("The", 0, 0, 30, 20), OcrWord("quick", 40, 0, 50, 20)],
                 [OcrWord("fox", 0, 30, 30, 20)]]
        self.assertEqual(pick_word(lines, 60, 10, pad=3)[0].text, "quick")
        self.assertEqual(pick_word(lines, 32, 10, pad=3)[0].text, "The")   # just beside it
        self.assertEqual(pick_word(lines, 10, 40, pad=3)[0].text, "fox")
        self.assertIsNone(pick_word(lines, 200, 200, pad=3))


if __name__ == "__main__":
    unittest.main()
