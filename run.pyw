# Starts the app without a console window (pythonw.exe); its icon appears in the system tray.
# Without arguments it toggles the app on/off; see pdf_en/__main__.py for the options.
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from pdf_en.__main__ import main  # noqa: E402

main()
