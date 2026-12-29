import json
import shutil
import time
import wave

import numpy as np
import pytest

from src.database.database import MusicDatabase
from src.services import dj, dj_audio
from src.services.metadata import TrackMetadata


def wait(j):
    deadline = time.monotonic() + 5
    while j.done < j.total and time.monotonic() < deadline:
        time.sleep(0.02)
    assert j.done == j.total


def test_jobs(tmp_path, monkeypatch):
    db = MusicDatabase(tmp_path / "db")
    path = tmp_path / "Ősz.mp3"
    path.write_bytes(b"test")
    calls = []

    def fake(p, check):
        calls.append(p)
        if p.stat().st_size > 5:
            raise ValueError("bad")
        return {"bpm": 100, "key": "C", "waveform": [0.1], "beatgrid": [0]}

    monkeypatch.setattr(dj, "analyze", fake)
    j = dj.Analyzer(db)
    try:
        j.paused = True
        db.upsert(TrackMetadata("Ősz", "A", "B"), path)
        assert j.total == 1
        j.cancel()
        j.imported(str(path))
        wait(j)
        row = dj.tracks(db)[0]
        assert row["camelot"] == "8B"
        j.imported(str(path))
        wait(j)
        assert len(calls) == 1
        with db._connection() as c:
            c.execute("UPDATE dj_analysis SET manual_key='Am', manual_bpm=105")
        path.write_bytes(b"again")
        assert dj.tracks(db)[0]["status"] == "pending"
        j.imported(str(path))
        wait(j)
        group = {"Tánc": [row["uid"]]}
        out = tmp_path / "out"
        exported = dj.export(db, out, group, True, True)["tracks"][0]
        assert exported["bpm"] == 105 and exported["camelot"] == "8A"
        assert exported["path"] == "../Ősz.mp3"
        assert json.loads((out / exported["cache"]).read_text()) == {"waveform": [0.1]}
        assert "Ősz" in (out / "playlist-1.m3u8").read_text(encoding="utf8")
        assert dj.export(db, out, group, False)["tracks"][0]["path"] == path.as_posix()
        path.write_bytes(b"broken")
        j.imported(str(path))
        wait(j)
        assert dj.tracks(db)[0]["status"] == "error"
        db.delete_track(row["id"])
        db.upsert(TrackMetadata("Y", "X", ""), path)
        wait(j)
        assert dj.tracks(db)[0]["uid"] != row["uid"]
    finally:
        j.cancel(True)


def test_rules():
    assert dj.compatible("1A", "12A") and not dj.compatible("1A", "12B")
    assert dj.matches(
        {"bpm": 120, "genre": "House", "camelot": "8B"},
        {"bpm_min": "119", "genre": "house", "camelot": "8A"},
    )
    assert not dj.matches({}, {"energy_max": "3"})
    assert dj_audio.estimate_key(np.array(dj_audio.PROFILES[1]))["key"] == "Cm"
    assert not dj_audio.rhythm(np.zeros(1500))


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="requires FFmpeg")
def test_audio(tmp_path):
    p = tmp_path / "signal.wav"
    with wave.open(str(p), "wb") as w:
        w.setparams((1, 2, 12000, 0, "NONE", ""))
        pulse = np.zeros(6000, dtype="<i2")
        pulse[:120] = 12000
        w.writeframes(pulse.tobytes() * 40)
    r = dj_audio.analyze(p)
    assert r["bpm"] == 120 and len(r["beats"]) == 40
    assert r["lufs"] < 0 and -11 < r["true_peak"] < -6
    assert len(r["waveform"]) == 1024
    p.write_bytes(b"corrupt")
    with pytest.raises(ValueError):
        dj_audio.analyze(p)


def test_window(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QDialog

    from src.ui.dj_library import Library

    app = QApplication.instance() or QApplication([])
    parent = QDialog()
    parent.db = MusicDatabase(tmp_path / "db")
    parent.db.upsert(TrackMetadata("Song", "A", "B"), tmp_path / "song.mp3")
    parent.dj_jobs = dj.Analyzer(parent.db)
    try:
        dialog = Library(parent)
        dialog.show()
        from PySide6.QtCore import QThreadPool

        assert QThreadPool.globalInstance().waitForDone(3000)
        app.processEvents()
        dialog.table.selectRow(0)
        dialog.loaded(dialog.all)
        assert dialog.selection()[0]["title"] == "Song"
        dialog.apply({"energy_min": "3"})
        assert not dialog.view()
        dialog.close()
    finally:
        parent.dj_jobs.cancel(True)


def test_migration(tmp_path):
    import sqlite3

    path = tmp_path / "legacy.db"
    with sqlite3.connect(path) as c:
        c.executescript("""
            CREATE TABLE tracks (id INTEGER PRIMARY KEY, title TEXT,artist TEXT,album TEXT,
            genre TEXT,year TEXT,file_path TEXT UNIQUE,added_at TEXT,track_number INTEGER,source_url TEXT);
            INSERT INTO tracks VALUES (42,'Old','Artist','Album','Dance','1990','old.mp3',CURRENT_TIMESTAMP,1,'');
        """)
    c.close()
    db = MusicDatabase(path)
    db.add_to_playlist("Party", 42)
    row = dj.tracks(db)[0]
    db = MusicDatabase(path)
    assert dj.tracks(db)[0]["uid"] == row["uid"]
    assert db.playlist_tracks("Party")[0]["title"] == "Old"
    assert dj.matches(row, {"year_max": "1999", "days": "30", "status": "pending"})
    assert not dj.matches(row, {"year_max": "1989"})
