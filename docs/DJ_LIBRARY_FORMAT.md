# DJ Magnus library exchange v1

Read [dj-library.json](examples/dj-library.json) as UTF-8. Validate against the [JSON Schema](dj-library.schema.json) (draft 2020-12). Reject unsupported version numbers and ignore unknown fields in version 1. No Python, database, network or special runtime is needed to read the files.

1. Index tracks by id, a lowercase 32-digit hexadecimal string unique within the library. It survives metadata edits and analysis. Deleting and reimporting creates a new identity. Reject duplicates and unresolved playlist references.
2. Resolve path from the directory of the manifest. Paths are literal UTF-8 strings using / separators, not URLs. Absolute paths can be D:/Music/Track.mp3, //server/share/file.mp3 or /music/file.mp3. Relative paths can contain .. and require the same relative folder arrangement. An export across Windows drives falls back to absolute paths. Treat unavailable files as offline. Only open audio from trusted locations.
3. For each playlist, preserve the order of its tracks array. Its file points to an [M3U8 fallback](examples/playlist-1.m3u8) in the same directory with one audio path per line. Smart lists are snapshots. The bundle contains no audio. The illustrative example uses fictional tracks and abbreviated data.
4. An optional cache points to a [UTF-8 JSON object](examples/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.json) beside the manifest. Treat cache and playlist filenames as basenames only. Missing caches do not prevent playback. waveform is an array of up to 1024 equally spaced bins in file order, each the maximum linear 10 ms RMS in the bin. Optional beats lists detected transients near the grid, beatgrid lists estimated constant-tempo beat times. Both arrays contain ascending seconds from file start. BPM overrides suppress the automatic grid.

## Track values

- artist, title, album, genre and year come from the library. duration, intro_end and outro_start are seconds. analyzed_at is UTC in YYYY-MM-DD HH:MM:SS. status is pending (including stale), ready (possibly partial) or error. Null or absent measurements mean unknown.
- bpm is beats per minute. key uses C Db D Eb E F Gb G Ab A Bb B with optional m for minor. camelot uses 1–12 and A (minor) or B (major). Compatible neighbors are adjacent numbers on the same ring including 12/1, or the same number on either ring.
- confidence (tempo) and key_confidence are uncalibrated scores from 0 to 1. Manual values take precedence. manual_bpm and manual_key identify overrides, whose automatic confidence is omitted or null.
- lufs is integrated programme loudness in LUFS. true_peak is dBTP. energy is a relative loudness proxy from 1 to 10, rounded (LUFS + 30) / 2.5 and clamped. It does not infer a genre or danceability.

## Implementation and limits

FFmpeg decodes locally and measures the original channels with [ebur128](https://ffmpeg.org/ffmpeg-filters.html#ebur128-1). The analysis branch reads mono 12 kHz PCM in one-second blocks. NumPy estimates periodicity from RMS rises and correlates pitch classes with major/minor profiles. A sustained level change near a boundary can yield a cue candidate. Check sync, octave ambiguities, modulations and cue positions by ear. There is no downbeat detection or tempo map for live drummers.

The existing FFmpeg and NumPy stack keeps the same Windows and Linux packaging and licensing footprint. librosa offers more developed beat tracking but would add a separate scientific dependency stack. aubio and Essentia would require additional native packaging and redistribution license review. No comparative accuracy or throughput benchmark has been run. This implementation favors bounded PCM memory and no new binary dependency.

SQLite stores scalar measurements in dj_analysis.result and arrays in dj_analysis.cache, keyed by track_id and uid. Separate nullable override columns survive recomputation. Analysis version 1 and size plus nanosecond mtime control cache reuse. A same-size edit preserving mtime needs manual analysis. The worker backs off during playback. Very long files still require memory proportional to duration for the level envelope and autocorrelation.
