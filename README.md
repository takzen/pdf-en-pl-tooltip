# pdf-en-pl-tooltip

Instant **English → Polish** translation, **IPA transcription** and **pronunciation** for
text in **PDF viewers**: PDF-XChange, Adobe Acrobat Reader, Foxit, SumatraPDF and others
(see [Supported PDF viewers](#supported-pdf-viewers)). Hover over a word or select a
passage, and a small popup shows:

- the **Polish translation** (for single words also the meanings grouped by part of speech),
- the **IPA transcription**: British and American for words, American for whole phrases,
- **▶ US / ▶ UK / ▶ AU / ▶ slow** buttons that read the word or sentence aloud, with selectable neural and Windows voices.

![popup](docs/popup.png) ![popup dark](docs/popup_dark.png)

> The app's user interface is in Polish, because it is meant for Polish speakers who are
> learning English.

## Why a companion app and not a plugin?

The project started with PDF-XChange Viewer (2.5, the last release, from 2017), which
**does not support third-party plugins**, as the vendor confirms in its knowledge base.
So this is a small Windows tray app that runs *alongside* the viewer. It needs nothing
from the viewer itself, which is why it works with other viewers too:

| Action in the PDF viewer | How the app gets the text |
|---|---|
| select text with the mouse, or double-click a word | sends Ctrl+C to the viewer, reads the text, then **restores your previous clipboard** |
| rest the cursor on a word | captures a small area of the screen and recognises the word with the **built-in Windows OCR** (about 20–40 ms). This also works on scanned PDFs |

The popup never takes focus away from the viewer, so your selection in the document
stays where it is.

## Supported PDF viewers

The app is active only in PDF viewers, so it doesn't pop up while you work in other
programs. These are recognised out of the box:

| Viewer | Process |
|---|---|
| PDF-XChange Viewer / Editor | `PDFXCview.exe`, `PDFXEdit.exe` |
| Adobe Acrobat / Acrobat Reader | `Acrobat.exe`, `AcroRd32.exe` (older 32-bit Reader) |
| Foxit PDF Reader / Editor | `FoxitPDFReader.exe`, `FoxitReader.exe`, `FoxitPDFEditor.exe` |
| SumatraPDF | `SumatraPDF.exe` |
| Okular | `okular.exe` |

Tested on PDF-XChange Viewer 2.5. The others use the same mechanism (Ctrl+C and OCR) but
haven't been tested yet.

- **Another viewer:** add its process name to `target_processes` in the settings, e.g.
  `["NitroPDF.exe"]`. You can find the name in Task Manager → Details.
- **PDFs in a web browser** (Edge, Chrome, Firefox): add `msedge.exe`, `chrome.exe` or
  `firefox.exe`. The app then also works on ordinary web pages.
- **Everywhere:** tray menu → *Działaj we wszystkich programach* (work in all programs).
- **Viewer running as administrator:** Windows doesn't let a normal app send keystrokes
  to it, so translating a selection won't work, but hover still does. Run both at the
  same privilege level.

## Installation

Requirements: Windows 10/11 and [uv](https://docs.astral.sh/uv/) (which manages Python 3.10+ and `.venv` automatically).

1. Run `setup.bat` (or `uv sync --no-dev`, `uv run --no-dev python -m pdf_en --download-offline` and `uv run --no-dev python -m pdf_en --shortcut`).
   It creates `.venv`, installs the locked dependencies from `uv.lock`, downloads the
   local offline EN→PL dictionary + neural model (~81 MB, optional if you only want online
   translation) and puts a **PDF EN-PL** icon on your desktop.
2. Open a PDF in your PDF viewer. `examples\sample_en.pdf` is there for a quick test.

## Turning it on and off

The **PDF EN-PL** desktop icon works as a toggle:

- **click while the app is off** → it starts. A "włączony" (on) message appears in the
  corner of the screen, and a blue **EN/PL** icon appears in the system tray;
- **click while the app is running** → it stops (a "wyłączony" (off) message appears).

You can drag the icon onto the taskbar or into the Start menu. If it goes missing,
recreate it from the tray menu (*Utwórz ikonę na pulpicie*) or with
`uv run --no-dev python -m pdf_en --shortcut`.

Other ways:

- tray menu → **Zakończ** (quit);
- tray menu → **Uruchamiaj z Windows** (start with Windows). At logon it only starts the
  app and never stops it;
- command line: `run.pyw --start` or `run.pyw --stop`. With no argument it toggles.
  Add `--quiet` to skip the on/off message.

## Usage

- **Hover:** rest the cursor on a word for about 0.7 s. The popup closes when you move
  away, but you can move onto it to click ▶.
- **Select:** select a word, phrase or sentence with the viewer's text selection tool.
  In PDF-XChange Viewer, that is the **Select Text** tool (the "T" icon in the toolbar),
  because the default Hand tool doesn't select. Double-clicking a word works too.
- **Close the popup:** press `Esc`, click elsewhere, or click ✕.
- **Left-click the tray icon** to pause or resume (the app keeps running in the
  background). **Right-click** it for the menu:
  - *Po najechaniu kursorem* (on hover): automatic / only while **Ctrl** is held / off.
    If automatic popups get in the way while you read, use the Ctrl mode;
  - *Wymowa i głosy* (pronunciation & voices): neural voice (online; falls back to the
    Windows voice when offline) or Windows voice only; multiple US, UK and extra
    (AU/CA/IE) voices as well as installed Windows voices; accent for "slow"; read aloud
    automatically;
  - *Tłumacz* (translator): Google (default, automatic offline fallback), **Offline**
    (local WikDict EN→PL dictionary + CTranslate2 neural model), DeepL (needs an API key),
    MyMemory;
  - *Tryb całkowicie offline (bez sieci)*: disables all network traffic (uses local
    dictionary + neural translation, offline CMUdict IPA and Windows voices);
  - *Motyw aplikacji* (theme): system (follows Windows dark/light mode), dark, or light;
    work in all applications, start with Windows;
  - *Ustawienia i głosy…* (also via the `⚙` icon on the popup): dark/light settings
    window with live voice testing.

## Configuration

Settings are stored in `%APPDATA%\pdf_en\config.json`. You can open the file from the
tray menu. After editing it, choose *Wczytaj ustawienia ponownie* (reload settings).

| Key | Default | Description |
|---|---|---|
| `hover_mode` | `"auto"` | `auto`, `ctrl` or `off` |
| `hover_delay_ms` | `700` | how long the cursor must rest (ms) before the popup appears |
| `selection` | `true` | translate selected text |
| `target_processes` | `[]` | extra programs on top of the [supported viewers](#supported-pdf-viewers), e.g. `["msedge.exe"]` |
| `all_apps` | `false` | `true` = work in every program |
| `offline_mode` | `false` | `true` = 100% offline mode (zero network requests) |
| `translator` | `"google"` | `google`, `offline`, `deepl` or `mymemory` (online translators fall back to `offline` automatically) |
| `deepl_api_key` | `""` | DeepL API key (free plan: 500,000 characters/month) |
| `tts_engine` | `"auto"` | `auto` (Edge, Windows when offline), `edge` or `windows` |
| `voice_us` / `voice_uk` | `en-US-AriaNeural` / `en-GB-SoniaNeural` | neural voices, e.g. `en-US-AndrewNeural`, `en-GB-RyanNeural` |
| `voice_extra` | `en-AU-NatashaNeural` | optional 3rd Edge voice button (e.g. AU/CA/IE; `""` hides the button) |
| `windows_voice` | `""` | part of a Windows voice name, e.g. `Zira` |
| `slow_rate` | `"-40%"` | speed of the "slow" button |
| `auto_speak` | `false` | read aloud as soon as the popup appears |
| `restore_clipboard` | `true` | restore the clipboard after copying a selection |
| `online_dictionary` | `true` | British IPA from dictionaryapi.dev |
| `theme`, `font_size` | `"auto"`, `11` | popup and settings appearance (`auto` follows Windows, `light`, `dark`) |

## What runs offline and what goes online

The app works **100% offline** once the offline EN→PL pack (~81 MB) is installed (done automatically by `setup.bat`, `python -m pdf_en --download-offline`, or the *Pobierz* button in Settings). When online services fail, the app automatically falls back to offline translation and Windows voices.

| Feature | Source | Network |
|---|---|---|
| recognising the word under the cursor | Windows OCR | **offline** |
| American IPA | CMU Pronouncing Dictionary (about 126k words, bundled) | **offline** |
| offline single-word translation & meanings | WikDict EN→PL SQLite (~97k headwords) | **offline** |
| offline sentence & paragraph translation | Local CTranslate2 neural model (Argos EN→PL) | **offline** |
| persistent translation cache | SQLite cache in `%APPDATA%\pdf_en\cache.sqlite3` | **offline** |
| Windows voice | built-in voices (David, Zira, Mark) | **offline** |
| online translation (optional) | Google Translate / DeepL / MyMemory | online (auto-fallback to offline) |
| British IPA (optional) | dictionaryapi.dev (Wiktionary data) | online, sends the single word |
| neural voice (optional) | Microsoft Edge read-aloud service | online (auto-fallback to Windows voice) |

## Limitations

- The free Google Translate endpoint and the Edge voices are **unofficial** services and
  may stop working at some point. If that happens, MyMemory/DeepL and the Windows voice
  still work.
- Windows ships with American English voices only. When offline, the ▶ UK button uses a
  US voice unless you install English (United Kingdom) in
  *Settings → Time & language → Speech*.
- Copied selections show up in the Windows clipboard history (Win+V), because the viewer
  itself does the copying.
- IPA for whole phrases is built word by word, without connected-speech reductions. Words
  missing from the dictionary are shown as ‹word›.

## Project structure

```
pdf_en/
  app.py         - mouse tracking, popup logic, tray menu
  popup.py       - the popup (Tkinter, a window that never takes focus)
  settings_ui.py - dark/light settings and voice-testing window (Tkinter)
  ocr.py        - screen capture + Windows.Media.Ocr, picks the word under the cursor
  translate.py  - Google / DeepL / MyMemory / Offline + disk cache, cleans PDF text
  offline.py    - local WikDict EN->PL dictionary, CTranslate2 neural model & SQLite cache
  phonetics.py  - ARPAbet -> IPA (stress mark placed before the syllable), dictionaryapi.dev
  speech.py     - Edge TTS / Windows TTS, playback via MCI, audio cache
  winapi.py     - ctypes: cursor, windows, DPI, screen capture, clipboard, Ctrl+C
  config.py     - JSON settings
  desktop.py    - icon, desktop shortcut, on/off message, start with Windows
  __main__.py   - on/off toggle (named mutex + quit event)
  data/         - CMU Pronouncing Dictionary
tests/          - unit tests: uv run python -m unittest tests.test_logic
```

Troubleshooting: the log is at `%APPDATA%\pdf_en\app.log`. For verbose logs, run
`set PDF_EN_DEBUG=1` and then `uv run --no-dev python -m pdf_en` in a console.

## License

[MIT](LICENSE) © 2026 takzen

The bundled CMU Pronouncing Dictionary (`pdf_en/data/cmudict.dict`) is © Carnegie Mellon
University and is distributed under its own BSD-style license
([`pdf_en/data/CMUDICT_LICENSE.txt`](pdf_en/data/CMUDICT_LICENSE.txt)).
