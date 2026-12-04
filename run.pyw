# Uruchamia aplikację bez okna konsoli (pythonw.exe). Ikona pojawi się w zasobniku.
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pdf_en.__main__ import main  # noqa: E402

main()
