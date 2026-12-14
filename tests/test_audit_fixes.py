"""Regression checks for the audit fixes (music folder default, tag-write result, album cache, duplicates)."""

import tempfile
from pathlib import Path
from unittest.mock import patch

from src.database.database import MusicDatabase
from src.services import metadata
from src.services.metadata import TrackMetadata


def test_default_music_folder_is_music_subdir():
    with tempfile.TemporaryDirectory() as tmp:
        db = MusicDatabase(Path(tmp) / "music_library.db")
        assert db.load_all_settings()["music_folder"] == str(Path(tmp) / "Music")


def test_update_track_tags_reports_write_failure():
    with tempfile.TemporaryDirectory() as tmp:
        db = MusicDatabase(Path(tmp) / "lib.db")
        bad_file = Path(tmp) / "not_an_mp3.mp3"
        bad_file.write_bytes(b"garbage")
        db.upsert(TrackMetadata(title="T", artist="A"), bad_file)
        assert db.update_track_tags(1, "New", "A", "Album") is False
        assert db.tracks()[0]["title"] == "New"


def test_album_cache_keeps_hits_only():
    metadata._album_cache.clear()
    with patch.object(metadata, "_lookup_album_online", return_value=(None, None)) as miss:
        metadata.resolve_album_online("Queen", "Song X")
        metadata.resolve_album_online("Queen", "Song X")
        assert miss.call_count == 2  # failures are retried
    with patch.object(metadata, "_lookup_album_online", return_value=("Album", "1975")) as hit:
        metadata.resolve_album_online("Queen", "Song X")
        metadata.resolve_album_online("Queen", "Song X")
        assert hit.call_count == 1  # hits are cached
    metadata._album_cache.clear()


def test_duplicates_with_and_without_duration():
    with tempfile.TemporaryDirectory() as tmp:
        db = MusicDatabase(Path(tmp) / "lib.db")
        rows = [("Song", "Band", 200.0), ("Song", "Band", 201.0), ("Song", "Band", 260.0), ("Other", "Band", 200.5)]
        for i, (title, artist, dur) in enumerate(rows):
            db.upsert(TrackMetadata(title=title, artist=artist), Path(tmp) / f"{i}.mp3", duration=dur)
        groups = db.find_duplicates()
        # 200s and 201s group; 260s is too far apart, "Other" is a different title.
        assert [sorted(t["duration"] for t in g) for g in groups] == [[200.0, 201.0]]

        # A copy without duration matches every same-named song.
        db.upsert(TrackMetadata(title="Song", artist="Band"), Path(tmp) / "nodur.mp3", duration=0)
        assert sorted(t["duration"] for t in db.find_duplicates()[0]) == [0, 200.0, 201.0, 260.0]
