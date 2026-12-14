# TODO – Ideen für M-Player

Gesammelt nach dem Audit (Dezember 2026). Reihenfolge = geschätzter Nutzen.

## Als Nächstes
- [x] **Neues Aussehen: Retro-Digitalanzeige** – 3 Retro-Themes + Klassisch, wählbar in den Einstellungen (Entwürfe in `design/retro/`)
- [ ] Echte Spektrum-Anzeige statt Animation (über `QAudioBufferOutput`)
- [ ] Retro-Schrift mitliefern (z. B. eine Pixel- oder 7-Segment-Schrift), damit es überall gleich aussieht

## Funktionen
- [ ] **Downloads überleben einen Neustart** – Warteschlange in der DB speichern und beim Start fortsetzen
- [ ] **Album-Lookup merken** – Songs ohne Online-Treffer markieren, damit nicht jeder Sync sie erneut sucht
- [ ] **Lautstärke-Ausgleich** – FFmpeg-Filter `loudnorm` beim Download, damit alle Songs gleich laut sind
- [ ] **Medientasten & Taskleisten-Steuerung** – Play/Pause/Weiter per Tastatur-Medientasten
- [ ] **Liedtexte** – synchronisierte LRC-Lyrics beim Download holen, in der Seitenleiste mitlaufen lassen
- [ ] **Ordner beobachten** – neue MP3s im Musikordner automatisch importieren (ohne manuellen Sync)
- [ ] **M3U Export/Import** – Playlists für Autoradio, Handy und andere Player
- [ ] **Weitere Formate** – FLAC/M4A in der Bibliothek (`read_audio_tags` kann sie schon lesen)
- [ ] **Equalizer & Crossfade** zwischen Songs
- [ ] **Update-Hinweis** – beim Start den neuesten GitHub-Release prüfen

## Technik
- [ ] Tests auch in der Linux-CI ausführen
- [ ] Echten Download und UI-Klicktest mit dem neuen Build prüfen (offen aus PR #1)
