# STATUS – M-Player (Stand: 2026-12-29)

Übergabedokument für den nächsten Agenten (z. B. Codex). Kurz, faktisch, ohne Marketing. Nutzer-Doku: `README.md`, Befehle: `CHEATSHEET.md`, Ideen: `TODO.md`, Historie: `CHANGELOG.md`.

## 1. Zweck

Lokaler Offline-Musik-Manager für Windows und Linux (Desktop, PySide6):
- MP3-Bibliothek in SQLite verwalten (Liste/Cover-Grid, Filter, Playlists, Favoriten, Abspielzähler)
- YouTube/YouTube-Music-Suche in der App, Vorhören per Stream, Download als MP3 (yt-dlp + FFmpeg), Spotify-Playlist-Import (Matching auf YouTube)
- Metadaten-Werkzeuge: Tag-Bereinigung („[Official Video]“ usw.), Album/Jahr online (iTunes Search API, MusicBrainz), Cover-Suche (iTunes, Deezer), Duplikat-Finder
- Player mit Mini-Player (`Ctrl+M`), Spektrum/VU, 10-Band-EQ, wählbare Retro-Themes
- UI-Sprachen: DE, EN, HU

## 2. Stack und Abhängigkeiten

- **Python 3.11+**
- `requirements.txt`: `PySide6==6.10.3` (UI, QtMultimedia), `mutagen` (ID3-Tags), `spotipy` (Spotify-Import), `yt-dlp[default]` (Suche/Stream/Download), `numpy` (FFT + FIR-EQ)
- Extern: **FFmpeg/ffprobe** (Pflicht für Downloads), **Deno** (optional, yt-dlp-Signaturen)
- Build: PyInstaller (über `scripts/build_portable.py`), Linux zusätzlich `appimagetool`
- Tests: pytest (läuft mit `QT_QPA_PLATFORM=offscreen`)
- Persistenz: SQLite `music_library.db` (WAL) neben der App; Einstellungen in Tabelle `settings` (Key/Value), nicht QSettings

## 3. Starten, bauen, testen

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

Tests (Windows, inklusive DJ-Integration):
```bash
QT_QPA_PLATFORM=offscreen .venv/Scripts/python.exe -m pytest -q
```

Build:
- Windows: `.\.venv\Scripts\python.exe scripts/build_portable.py` → `dist/M-Player-Portable-vX.Y.Z.zip` (FFmpeg/Deno werden in `bin/` gepackt, wenn gefunden)
- Linux: `bash scripts/build_linux.sh` (Tarball + AppImage)
- Icons/Logo neu erzeugen: `python scripts/generate_logo.py`

Release:
- Version: `py scripts/bump_version.py patch|minor|major|X.Y.Z` (schreibt `src/__init__.py` + `CHANGELOG.md`)
- 1-Klick: `py scripts/release.py patch` (bump, commit, tag, push → CI baut)
- CI: `.github/workflows/build-release.yml` – Windows-Job führt pytest vor dem Build aus, Linux-Job prüft die DJ-Integration mit FFmpeg; Release über Tag `v*` oder manuell.

## 4. Ordnerstruktur

```
main.py                    Einstieg: Crash-Log (crash.log), Splash, MusicDatabase + MusicWindow
src/
  database/database.py     MusicDatabase: SQLite-Schema, Tracks, Playlists, settings
  services/
    downloader.py          yt-dlp-Download, Ziel-Pfade, Abbruch (DownloadCancelled/-Failure)
    metadata.py            Tags lesen/schreiben, Tag-Cleaning, Album-Resolver (iTunes/MusicBrainz), Thumbnails
    cover_enricher.py      Cover suchen/einbetten, Thumbnail-Cache
    recommendations.py     YouTube-Radio-Empfehlungen
    audio_engine.py        AudioEngine: QAudioBufferOutput-Tap → FFT (Spektrum/VU), FIR-EQ → QAudioSink
  translations/i18n.py     tr()/set_language(): alle Texte DE/EN/HU in einem Dict
  ui/
    ui.py                  MusicWindow (≈4400 Zeilen!) + alle QRunnable-Tasks (Search, Download, Sync, Cover, Thumbnail, Stream, Recommendations)
    theme.py               Themes: färbt dark.qss, Inline-Styles und SVG-Icons auf die aktive Palette um
    retro_widgets.py       SegmentDisplay (7-Segment), LED-Spektrum, Retro-Panels
    eq_dialog.py           EqualizerDialog (10 Bänder, Presets)
    mini_player.py         MiniPlayerWindow
assets/                    icons/*.svg, themes/dark.qss, Logo/Icon, Screenshot
design/retro/              HTML-Mockups der 3 Retro-Looks (Vorlage, nicht im Build)
scripts/                   build_portable.py, build_linux.sh, bump_version.py, release.py, generate_logo.py
tests/                     pytest-Suite (UI-Smoke, Theme, Audio-Engine, i18n, Album-Resolver, Duplikate, Audit-Fixes …)
build/, dist/              PyInstaller-Ausgabe (gitignored)
```

Hinweis: `build_linux.sh` und `bump.bat` im Root sind Wrapper/Altlasten neben den Skripten in `scripts/`.

## 5. Was bisher gemacht wurde (und warum)

Chronologisch, wichtigste Entscheidungen:

1. **Grundgerüst** (v1.0.0): PySide6 + SQLite + yt-dlp. SQLite statt JSON, weil Bibliothek groß wird und Filter/Sortierung schnell sein müssen; DB-Indizes, Such-Debounce und Lazy-Grid-Rendering für Performance.
2. **SVG-Icons statt Emojis** – einheitliches Aussehen auf allen Systemen.
3. **YouTube-Bot-Detection umgangen** über alternative yt-dlp-Clients (Android-Client) statt Cookies.
4. **Vorhören per Direct-Stream + Radio-Empfehlungen** – Songs vor dem Download prüfen.
5. **v1.0.1**: i18n (DE/EN/HU) über zentrales Dict in `i18n.py`, Sprachwechsel live; Linux-Support + GitHub-Actions-Release (AppImage, Tarball, Windows-ZIP).
6. **v1.0.2**: Code in `src/`-Layout aufgeteilt (database/services/translations/ui); Download-Pipeline mit Album-Auflösung und Duplikatprüfung vor dem Speichern; einmaliger Rechts-Disclaimer im Download-Bereich; MIT-Lizenz.
7. **v1.0.3**: vorberechnete Mini-Thumbnails (48/130 px) im Disk-Cache, weil ID3-APIC-Parsing im UI-Thread das Scrollen blockiert hat; schnellere YouTube-Suche (15er-Batch, kleine Thumbnails); Versions-/Release-Skripte.
8. **Audit-Fixes** (Branch `fix/audit-fixes`, Commit `efdc085`):
   - Standard-Musikordner ist `<app>/Music` statt App-Ordner – vorher konnte Playlist-Löschen App-Ordner löschen (Datenverlust-Risiko).
   - Downloads laufen in eigenem `QThreadPool` (`dl_pool`), damit Suche/Vorhören/Sync nicht hinter Downloads warten.
   - Online-Album-Lookups außerhalb der DB-Transaktion; Playlist-Sync im Hintergrund statt UI-Thread.
   - Stream-URLs werden nicht mehr gecacht (laufen ab); stiller Browser-Cookie-Fallback entfernt (Datenschutz/Überraschung).
   - Toter Code und ungenutzte DB-Tabellen entfernt; CI führt pytest aus.
9. **Retro-Themes** (`3fb4089`): 3 Looks (Hi-Fi-VFD cyan, Amber-Rack, Pocket-LCD) + „Klassisch“, live umschaltbar (Einstellungen → Darstellung). Entscheidung: **kein zweites QSS**, sondern `theme.py` färbt das vorhandene `dark.qss`, Inline-Styles und SVG-Icons um → nur eine Stylesheet-Quelle pflegen. Logo/Splash/Exe-Icon werden per Code erzeugt (`generate_logo.py`).
10. **Retro-Front-Panel + echtes Spektrum + EQ** (`508d5fb`):
    - Retro-Themes nutzen das Mockup-Layout (Display oben, Transport-Leiste, LED-Sidebar); Klassisch behält die untere Player-Leiste. Layout wechselt live.
    - `AudioEngine` zapft den Player über `QAudioBufferOutput` an → echte FFT statt Animation.
    - EQ: **nur wenn eingeschaltet** läuft Audio über FIR-Filter (numpy) in eine `QAudioSink`; EQ aus = unveränderter Qt-Wiedergabepfad (Risiko minimieren).
    - numpy als neue Abhängigkeit (FFT/FIR).

Offener PR: **marka87/M-Player#1** „Audit fixes, retro themes & layout, real spectrum and 10-band EQ“ (`fix/audit-fixes` → `main`), noch nicht gemergt.

## 6. Verworfen / hat nicht funktioniert

- **Lyrics-Modul** (LRCLIB) gebaut und wieder entfernt (YAGNI) – steht als Idee wieder in `TODO.md`.
- **Winamp-Skin und Light-Theme** gebaut, dann entfernt zugunsten eines einzigen Dark-Themes; später durch das generische Theme-Umfärben (Retro-Themes) ersetzt.
- **Animiertes Fake-Spektrum** → durch echte FFT ersetzt.
- **Stream-URL-Cache** → entfernt, URLs verfallen und führten zu Fehlern.
- **Browser-Cookie-Fallback** für yt-dlp → entfernt (lief still im Hintergrund).
- **Song-Details-Button / Sidebar-Minicard** → entfernt, durch Bibliotheks-Statistik ersetzt.
- **Root-`build_portable.py`**, Tabellen `downloads`/`favorites`, `enrich_directory` → toter Code, gelöscht.
- CI-Probleme (gelöst): Linux Exit-Code 127 (Skript nicht ausführbar → per `bash` aufrufen), falsche `appimagetool`-URL, FFmpeg/Deno-Packaging auf dem Windows-Runner.

## 7. Offene Probleme und nächste Schritte

Sofort:
1. **PR #1 manuell prüfen**: echter Download, UI-Klicktest mit frischem Build, EQ an/aus während der Wiedergabe, Audiogeräte-Wechsel bei aktivem EQ (`AudioEngine._on_devices_changed`). Erst dann mergen.
2. v1.1.0 basiert auf dem Audit-Stand und ergänzt die DJ Library. Siehe [Format und Analyse](docs/DJ_LIBRARY_FORMAT.md). Analyse in src/services/dj_audio.py, Queue und Export in dj.py, Dialog in src/ui/dj_library.py. Automatik startet nach dem ersten Öffnen. SQLite-Trigger verwalten IDs und entfernen verwaiste Analysen.

Technische Schulden:
- `src/ui/ui.py` ist ein Monolith (~4400 Zeilen, Fenster + alle Tasks). Aufteilen nur, wenn man dort ohnehin arbeitet (z. B. Tasks nach `src/ui/tasks.py`).
- Retro-Schrift ist nicht mitgeliefert → Darstellung hängt von System-Fonts ab.

Feature-Ideen (Priorität laut `TODO.md`): Download-Warteschlange über Neustart retten (in DB), Album-Lookup-Fehlschläge merken, `loudnorm` beim Download, Medientasten, synchronisierte Lyrics, Ordner beobachten, M3U-Export/-Import, FLAC/M4A in der Bibliothek, Crossfade, Update-Hinweis via GitHub-Release.

Arbeitsregeln für Agenten:
- Texte in der UI immer über `tr()` und für **alle drei Sprachen** in `i18n.py` ergänzen.
- Farben nie hart codieren – über `theme.py`/Palette, sonst brechen die Retro-Themes.
- Lange Arbeit (Netzwerk, Dateien) nur in `QRunnable` auf `pool`/`dl_pool`, nie im UI-Thread.
- Vor Commit: `pytest -q` (offscreen) muss grün sein.
- Rechtlicher Rahmen: Downloader nur für eigene/legal nutzbare Inhalte; Disclaimer nicht entfernen.
