# PDF EN→PL: tłumaczenie, IPA i wymowa w PDF-XChange

Najedź kursorem na angielskie słowo albo zaznacz fragment tekstu w **PDF-XChange
Viewer / Editor**, a obok pojawi się dymek z:

- **tłumaczeniem na polski** (dla pojedynczych słów także znaczenia według części mowy),
- **transkrypcją IPA** (brytyjską i amerykańską dla słów, amerykańską dla całych fraz),
- przyciskami **▶ US / ▶ UK / ▶ wolno**, które czytają słowo lub zdanie na głos.

![dymek](docs/dymek.png)

## Dlaczego aplikacja, a nie wtyczka?

PDF-XChange Viewer (wersja 2.5, ostatnia z 2017 r.) **nie obsługuje własnych wtyczek**.
Producent pisze o tym wprost w swojej bazie wiedzy. Dlatego jest to mała aplikacja
w zasobniku systemowym, która działa *obok* PDF-XChange:

| Akcja w PDF-XChange | Jak aplikacja pobiera tekst |
|---|---|
| zaznaczenie tekstu myszą lub dwuklik na słowie | wysyła Ctrl+C do PDF-XChange, odczytuje tekst i **przywraca poprzednią zawartość schowka** |
| zatrzymanie kursora nad słowem | robi zrzut małego fragmentu ekranu i rozpoznaje słowo **wbudowanym OCR Windows** (ok. 20–40 ms). Działa też ze skanami |

Dymek nie zabiera fokusu PDF-XChange, więc zaznaczenie w dokumencie zostaje.

## Instalacja

Wymagania: Windows 10/11 i Python 3.10+.

1. Uruchom `setup.bat`. Tworzy `.venv`, instaluje zależności i dodaje na pulpicie
   ikonę **PDF EN-PL**.
2. Otwórz PDF w PDF-XChange (do sprawdzenia możesz użyć `examples\przyklad_en.pdf`).

## Włączanie i wyłączanie

Ikona **PDF EN-PL** na pulpicie działa jak przełącznik:

- **klik, gdy aplikacja jest wyłączona** → włącza ją. W rogu ekranu pojawia się
  komunikat „włączony”, a w zasobniku przy zegarze niebieska ikona **EN/PL**;
- **klik, gdy aplikacja działa** → wyłącza ją (komunikat „wyłączony”).

Ikonę można przeciągnąć na pasek zadań albo do menu Start. Jeśli zniknie, odtworzysz ją
z menu w zasobniku (*Utwórz ikonę na pulpicie*) albo poleceniem
`.venv\Scripts\python.exe -m pdf_en --shortcut`.

Inne sposoby:

- menu w zasobniku → **Zakończ**;
- menu w zasobniku → **Uruchamiaj z Windows** (autostart przy logowaniu; tylko włącza,
  nigdy nie wyłącza);
- z wiersza poleceń: `run.pyw --start`, `run.pyw --stop` (bez argumentu działa jako
  przełącznik), `--quiet` wyłącza komunikat w rogu ekranu.

## Użycie

- **Najechanie:** zatrzymaj kursor na słowie na ok. 0,7 s. Dymek zniknie, gdy odjedziesz
  kursorem (ale możesz na niego najechać, żeby kliknąć ▶).
- **Zaznaczenie:** włącz w PDF-XChange narzędzie **Zaznacz tekst** (ikona „T” na pasku
  narzędzi) i zaznacz słowo, frazę lub zdanie. Działa też dwuklik na słowie.
- **Zamknięcie dymka:** `Esc`, kliknięcie obok albo ✕.
- Lewy klik na ikonie w zasobniku **wstrzymuje lub wznawia** tłumaczenie (aplikacja
  dalej działa w tle). Prawy klik otwiera menu:
  - *Po najechaniu kursorem*: automatycznie / tylko z wciśniętym **Ctrl** / wyłączone.
    Jeśli automatyczne dymki przeszkadzają w czytaniu, wybierz tryb z Ctrl.
  - *Wymowa*: głos neuronowy (online, z automatycznym przejściem na głos Windows, gdy
    nie ma sieci) albo tylko głos Windows; akcent dla „wolno”; czytanie automatyczne.
  - *Tłumacz*: Google (domyślnie, bez klucza), DeepL (wymaga klucza), MyMemory.
  - ciemny motyw, praca we wszystkich programach, autostart.

## Ustawienia

Plik: `%APPDATA%\pdf_en\config.json`. Otworzysz go z menu w zasobniku, a po edycji
wybierz *Wczytaj ustawienia ponownie*.

| Klucz | Domyślnie | Opis |
|---|---|---|
| `hover_mode` | `"auto"` | `auto`, `ctrl` albo `off` |
| `hover_delay_ms` | `700` | po ilu ms bez ruchu kursora pojawia się dymek |
| `selection` | `true` | tłumaczenie zaznaczonego tekstu |
| `target_processes` | `pdfxcview.exe`, `pdfxedit.exe` | w jakich programach działa aplikacja |
| `all_apps` | `false` | `true` = działa w każdym programie |
| `translator` | `"google"` | `google`, `deepl` albo `mymemory` |
| `deepl_api_key` | `""` | klucz DeepL (darmowy plan: 500 tys. znaków/mies.) |
| `tts_engine` | `"auto"` | `auto` (Edge, a bez sieci Windows), `edge` albo `windows` |
| `voice_us` / `voice_uk` | `en-US-AriaNeural` / `en-GB-SoniaNeural` | głosy neuronowe, np. `en-GB-RyanNeural` |
| `windows_voice` | `""` | fragment nazwy głosu Windows, np. `Zira` |
| `slow_rate` | `"-40%"` | tempo przycisku „wolno” |
| `auto_speak` | `false` | czytaj od razu po pokazaniu dymka |
| `restore_clipboard` | `true` | przywracaj schowek po skopiowaniu zaznaczenia |
| `online_dictionary` | `true` | IPA brytyjska z dictionaryapi.dev |
| `theme`, `font_size` | `"light"`, `11` | wygląd dymka |

## Co działa offline, a co wysyła dane

| Funkcja | Źródło | Sieć |
|---|---|---|
| rozpoznanie słowa pod kursorem | OCR Windows | **offline** |
| IPA amerykańska | słownik CMU (ok. 126 tys. słów, w pakiecie) | **offline** |
| IPA brytyjska | dictionaryapi.dev (dane z Wiktionary) | online, wysyła pojedyncze słowo |
| tłumaczenie | Google Translate / DeepL / MyMemory | online, wysyła tekst |
| głos neuronowy | usługa czytania na głos Microsoft Edge | online, wysyła tekst |
| głos Windows | wbudowane głosy (David, Zira, Mark) | **offline** |

## Ograniczenia

- Darmowy endpoint Google Translate i głosy Edge to **nieoficjalne** usługi. Mogą
  kiedyś przestać działać. Wtedy zostają: MyMemory/DeepL i głos Windows.
- Windows ma zainstalowane tylko amerykańskie głosy. Bez sieci przycisk ▶ UK czyta głosem
  US, chyba że doinstalujesz angielski (Wielka Brytania) w *Ustawienia → Czas i język → Mowa*.
- Kopie zaznaczeń trafiają do historii schowka Windows (Win+V), bo kopiuje je PDF-XChange.
- IPA dla całych fraz składana jest słowo po słowie (bez redukcji w mowie ciągłej).
  Słowa spoza słownika pokazywane są jako ‹słowo›.

## Struktura

```
pdf_en/
  app.py        - śledzenie myszy, logika dymka, menu w zasobniku, autostart
  popup.py      - dymek (Tkinter, okno bez aktywacji)
  ocr.py        - zrzut fragmentu ekranu + Windows.Media.Ocr, wybór słowa
  translate.py  - Google / DeepL / MyMemory, czyszczenie tekstu z PDF
  phonetics.py  - ARPAbet -> IPA (akcent przed sylabą), dictionaryapi.dev
  speech.py     - Edge TTS / Windows TTS, odtwarzanie przez MCI, cache
  winapi.py     - ctypes: kursor, okna, DPI, zrzut ekranu, schowek, Ctrl+C
  config.py     - ustawienia JSON
  desktop.py    - ikona, skrót na pulpicie, komunikat włączony/wyłączony, autostart
  __main__.py   - przełącznik włącz/wyłącz (mutex + zdarzenie zamknięcia)
  data/         - CMU Pronouncing Dictionary (licencja BSD, CMUDICT_LICENSE.txt)
tests/          - testy jednostkowe: python -m unittest tests.test_logic
```

Diagnostyka: log w `%APPDATA%\pdf_en\app.log`. Szczegółowe logi: uruchom
`set PDF_EN_DEBUG=1` i `.venv\Scripts\python.exe -m pdf_en` w konsoli.
