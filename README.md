# pdf-en-pl-tooltip

Instant **English → Polish** translation, **IPA transcription** and **pronunciation** for
text in **PDF-XChange Viewer / Editor**. Hover over a word or select a passage, and a
small popup shows:

- the **Polish translation** (for single words also the meanings grouped by part of speech),
- the **IPA transcription**: British and American for words, American for whole phrases,
- **▶ US / ▶ UK / ▶ slow** buttons that read the word or sentence aloud.

![popup](docs/popup.png)

> The app's user interface is in Polish, because it is meant for Polish speakers who are
> learning English.

## Why a companion app and not a plugin?

PDF-XChange Viewer (2.5, the last release, from 2017) **does not support third-party
plugins**, as the vendor confirms in its knowledge base. So this is a small Windows tray
app that runs *alongside* PDF-XChange:

| Action in PDF-XChange | How the app gets the text |
|---|---|
| select text with the mouse, or double-click a word | sends Ctrl+C to PDF-XChange, reads the text, then **restores your previous clipboard** |
| rest the cursor on a word | captures a small area of the screen and recognises the word with the **built-in Windows OCR** (about 20–40 ms). This also works on scanned PDFs |

The popup never takes focus away from PDF-XChange, so your selection in the document
stays where it is.

## Installation

Requirements: Windows 10/11 and Python 3.10+.

1. Run `setup.bat`. It creates `.venv`, installs the dependencies and puts a
   **PDF EN-PL** icon on your desktop.
2. Open a PDF in PDF-XChange. `examples\sample_en.pdf` is there for a quick test.

## Turning it on and off

The **PDF EN-PL** desktop icon works as a toggle:

- **click while the app is off** → it starts. A "włączony" (on) message appears in the
  corner of the screen, and a blue **EN/PL** icon appears in the system tray;
- **click while the app is running** → it stops (a "wyłączony" (off) message appears).

You can drag the icon onto the taskbar or into the Start menu. If it goes missing,
recreate it from the tray menu (*Utwórz ikonę na pulpicie*) or with
`.venv\Scripts\python.exe -m pdf_en --shortcut`.

Other ways:

- tray menu → **Zakończ** (quit);
- tray menu → **Uruchamiaj z Windows** (start with Windows). At logon it only starts the
  app and never stops it;
- command line: `run.pyw --start` or `run.pyw --stop`. With no argument it toggles.
  Add `--quiet` to skip the on/off message.

## Usage

- **Hover:** rest the cursor on a word for about 0.7 s. The popup closes when you move
  away, but you can move onto it to click ▶.
- **Select:** in PDF-XChange, switch to the **Select Text** tool (the "T" icon in the
  toolbar) and select a word, phrase or sentence. Double-clicking a word works too.
- **Close the popup:** press `Esc`, click elsewhere, or click ✕.
- **Left-click the tray icon** to pause or resume (the app keeps running in the
  background). **Right-click** it for the menu:
  - *Po najechaniu kursorem* (on hover): automatic / only while **Ctrl** is held / off.
    If automatic popups get in the way while you read, use the Ctrl mode;
  - *Wymowa* (pronunciation): neural voice (online; falls back to the Windows voice when
    offline) or Windows voice only; accent for "slow"; read aloud automatically;
  - *Tłumacz* (translator): Google (default, no key needed), DeepL (needs an API key),
    MyMemory;
  - dark theme, work in all applications, start with Windows.

## Configuration

Settings are stored in `%APPDATA%\pdf_en\config.json`. You can open the file from the
tray menu. After editing it, choose *Wczytaj ustawienia ponownie* (reload settings).

| Key | Default | Description |
|---|---|---|
| `hover_mode` | `"auto"` | `auto`, `ctrl` or `off` |
| `hover_delay_ms` | `700` | how long the cursor must rest (ms) before the popup appears |
| `selection` | `true` | translate selected text |
| `target_processes` | `pdfxcview.exe`, `pdfxedit.exe` | programs the app works in |
| `all_apps` | `false` | `true` = work in every program |
| `translator` | `"google"` | `google`, `deepl` or `mymemory` |
| `deepl_api_key` | `""` | DeepL API key (free plan: 500,000 characters/month) |
| `tts_engine` | `"auto"` | `auto` (Edge, Windows when offline), `edge` or `windows` |
| `voice_us` / `voice_uk` | `en-US-AriaNeural` / `en-GB-SoniaNeural` | neural voices, e.g. `en-GB-RyanNeural` |
| `windows_voice` | `""` | part of a Windows voice name, e.g. `Zira` |
| `slow_rate` | `"-40%"` | speed of the "slow" button |
| `auto_speak` | `false` | read aloud as soon as the popup appears |
| `restore_clipboard` | `true` | restore the clipboard after copying a selection |
| `online_dictionary` | `true` | British IPA from dictionaryapi.dev |
| `theme`, `font_size` | `"light"`, `11` | popup appearance |

## What runs offline and what goes online

| Feature | Source | Network |
|---|---|---|
| recognising the word under the cursor | Windows OCR | **offline** |
| American IPA | CMU Pronouncing Dictionary (about 126k words, bundled) | **offline** |
| British IPA | dictionaryapi.dev (Wiktionary data) | online, sends the single word |
| translation | Google Translate / DeepL / MyMemory | online, sends the text |
| neural voice | Microsoft Edge read-aloud service | online, sends the text |
| Windows voice | built-in voices (David, Zira, Mark) | **offline** |

## Limitations

- The free Google Translate endpoint and the Edge voices are **unofficial** services and
  may stop working at some point. If that happens, MyMemory/DeepL and the Windows voice
  still work.
- Windows ships with American English voices only. When offline, the ▶ UK button uses a
  US voice unless you install English (United Kingdom) in
  *Settings → Time & language → Speech*.
- Copied selections show up in the Windows clipboard history (Win+V), because
  PDF-XChange itself does the copying.
- IPA for whole phrases is built word by word, without connected-speech reductions. Words
  missing from the dictionary are shown as ‹word›.

## Project structure

```
pdf_en/
  app.py        - mouse tracking, popup logic, tray menu
  popup.py      - the popup (Tkinter, a window that never takes focus)
  ocr.py        - screen capture + Windows.Media.Ocr, picks the word under the cursor
  translate.py  - Google / DeepL / MyMemory, cleans up text copied from PDFs
  phonetics.py  - ARPAbet -> IPA (stress mark placed before the syllable), dictionaryapi.dev
  speech.py     - Edge TTS / Windows TTS, playback via MCI, audio cache
  winapi.py     - ctypes: cursor, windows, DPI, screen capture, clipboard, Ctrl+C
  config.py     - JSON settings
  desktop.py    - icon, desktop shortcut, on/off message, start with Windows
  __main__.py   - on/off toggle (named mutex + quit event)
  data/         - CMU Pronouncing Dictionary
tests/          - unit tests: python -m unittest tests.test_logic
```

Troubleshooting: the log is at `%APPDATA%\pdf_en\app.log`. For verbose logs, run
`set PDF_EN_DEBUG=1` and then `.venv\Scripts\python.exe -m pdf_en` in a console.

## License

[MIT](LICENSE) © 2026 takzen

The bundled CMU Pronouncing Dictionary (`pdf_en/data/cmudict.dict`) is © Carnegie Mellon
University and is distributed under its own BSD-style license
([`pdf_en/data/CMUDICT_LICENSE.txt`](pdf_en/data/CMUDICT_LICENSE.txt)).
