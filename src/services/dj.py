"""DJ library storage, job queue, smart filters and portable export."""

import json
import logging
import os
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

from .dj_audio import KEYS, VERSION, analyze


def fingerprint(path):
    try:
        stat = Path(path).stat()
        return f"{stat.st_size}-{stat.st_mtime_ns}"
    except OSError:
        return None


def tracks(db):
    with db._connection() as c:
        data = c.execute("""SELECT t.*,uid,fingerprint,version,analyzed_at,status,result,manual_bpm,manual_key
            FROM tracks t JOIN dj_analysis d ON t.id=d.track_id ORDER BY artist,title""").fetchall()
    rows = []
    for item in data:
        row = dict(item)
        result = json.loads(row.pop("result"))
        if (
            row["fingerprint"] != fingerprint(row["file_path"])
            or row["version"] != VERSION
        ):
            row.update(status="pending", analyzed_at=None)
        else:
            row.update(result)
        for field in ("key", "bpm"):
            if row["manual_" + field] is not None:
                row[field] = row["manual_" + field]
        row["camelot"] = KEYS.get(row.get("key"))
        rows.append(row)
    return rows


class Analyzer:
    def __init__(self, db):
        self.db = db
        self.lock = threading.Condition()
        self.pending = {}
        self.done = self.total = self.generation = 0
        self.paused = self.playing = self.closed = False
        self.cpu = max(10, min(100, int(db.get_setting("dj_cpu", "50"))))
        self.current = ""
        self.worker = threading.Thread(target=self.run, daemon=True, name="DJ analysis")
        self.worker.start()
        self.auto = db.get_setting("dj_enabled", "1") == "1"
        db.on_import = self.imported

    def set_auto(self, enabled):
        self.auto = enabled
        self.db.set_setting("dj_enabled", str(int(enabled)))
        if enabled:
            self.submit([r["file_path"] for r in self.db.tracks()])

    def imported(self, path):
        if self.auto:
            self.submit([path])

    def submit(self, paths, force=False):
        with self.lock:
            if self.done == self.total:
                self.done = self.total = 0
            for path in paths:
                if path not in self.pending:
                    self.total += 1
                self.pending[path] = force or self.pending.get(path, False)
            self.lock.notify()

    def cancel(self, close=False):
        with self.lock:
            self.generation += 1
            self.done = self.total = 0
            self.pending.clear()
            self.closed = close
            self.paused = False
            self.lock.notify()
        if close:
            self.db.on_import = None
            self.worker.join(timeout=2)

    def run(self):
        while True:
            with self.lock:
                self.lock.wait_for(lambda: self.closed or self.pending)
                if self.closed:
                    return
                path = next(iter(self.pending))
                force = self.pending.pop(path)
                generation = self.generation
                self.current = Path(path).name
            try:
                self.process(path, force, generation)
            except InterruptedError:
                pass
            except Exception:
                logging.getLogger(__name__).exception("DJ analysis failed")
            finally:
                with self.lock:
                    if generation == self.generation:
                        self.done += 1
                    self.current = ""

    def process(self, path, force, generation):
        last = time.monotonic()

        def checkpoint():
            nonlocal last
            delay = min(0.5, (time.monotonic() - last) * (100 / self.cpu - 1))
            if self.playing:
                delay = max(0.05, delay)
            while True:
                if generation != self.generation:
                    raise InterruptedError
                if not self.paused:
                    break
                time.sleep(0.1)
            time.sleep(delay)
            if generation != self.generation:
                raise InterruptedError
            last = time.monotonic()

        checkpoint()
        with self.db._connection() as c:
            row = c.execute(
                """SELECT uid,fingerprint,version,status FROM dj_analysis d JOIN tracks t ON t.id=d.track_id
                            WHERE file_path=?""",
                (path,),
            ).fetchone()
        stamp = fingerprint(path)
        if not row or (
            not force
            and stamp
            and row["fingerprint"] == stamp
            and row["version"] == VERSION
            and row["status"] == "ready"
        ):
            return
        try:
            result = analyze(Path(path).absolute(), checkpoint)
            status = "ready"
        except InterruptedError:
            raise
        except (ValueError, OSError, ArithmeticError) as exc:
            status = "error"
            result = {"error": str(exc)}
        checkpoint()
        if fingerprint(path) != stamp:
            self.imported(path)
            return
        cache = {
            k: result.pop(k) for k in ("beatgrid", "beats", "waveform") if k in result
        }
        with self.db._connection() as c:
            c.execute(
                """UPDATE dj_analysis SET fingerprint=?,version=?,analyzed_at=CURRENT_TIMESTAMP,
                status=?,result=?,cache=? WHERE uid=?""",
                (
                    stamp,
                    VERSION,
                    status,
                    json.dumps(result),
                    json.dumps(cache),
                    row["uid"],
                ),
            )


def compatible(a, b):
    if not a or not b:
        return False
    diff = (int(a[:-1]) - int(b[:-1])) % 12
    return diff == 0 or (a[-1] == b[-1] and diff in (1, 11))


def matches(row, rules):
    for k, v in rules.items():
        if not v:
            continue
        if k == "days":
            if (
                datetime.now(UTC)
                - datetime.fromisoformat(row["added_at"]).replace(tzinfo=UTC)
            ).days >= int(v):
                return False
        elif k == "camelot":
            if not compatible(row.get(k), v):
                return False
        elif k == "genre":
            if v.casefold() not in (row[k] or "").casefold():
                return False
        elif k.endswith(("_min", "_max")):
            field, side = k.split("_")
            value = row.get(field)
            if field == "year":
                if not str(value).isdigit():
                    return False
                value = int(value)
            if value is None or (
                value < float(v) if side == "min" else value > float(v)
            ):
                return False
        elif row.get(k) != v:
            return False
    return True


def score(ref, row):
    value = 2 * row["favorite"] + 3 * compatible(ref["camelot"], row["camelot"])
    if ref["genre"] and ref["genre"] == row["genre"]:
        value += 2
    if row.get("bpm") and ref.get("bpm"):
        value += max(0, 5 - abs(ref["bpm"] - row["bpm"]) / 2)
    if row.get("energy") and ref.get("energy"):
        value += max(0, 3 - abs(ref["energy"] + 1 - row["energy"]))
    return value


def export(db, folder, groups, relative=True, caches=False):
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    library = {r["uid"]: r for r in tracks(db)}
    manifest = {"version": 1, "tracks": [], "playlists": []}
    seen = set()
    for i, (name, ids) in enumerate(groups.items(), 1):
        playlist = f"playlist-{i}.m3u8"
        lines = ["#EXTM3U"]
        for uid in ids:
            row = library[uid]
            path = Path(row["file_path"]).absolute()
            try:
                audio = os.path.relpath(path, folder) if relative else str(path)
            except ValueError:
                audio = str(path)
            audio = Path(audio).as_posix()
            if audio.startswith("#"):
                audio = "./" + audio
            if "\n" in audio or "\r" in audio:
                raise ValueError("Invalid M3U8 path")
            lines.append(audio)
            if uid in seen:
                continue
            seen.add(uid)
            item = {
                k: row.get(k)
                for k in [
                    "artist",
                    "title",
                    "album",
                    "genre",
                    "year",
                    "duration",
                    "bpm",
                    "key",
                    "camelot",
                    "energy",
                    "lufs",
                    "true_peak",
                    "confidence",
                    "key_confidence",
                    "intro_end",
                    "outro_start",
                    "status",
                    "analyzed_at",
                ]
            }
            if not item["duration"]:
                item["duration"] = None
            item.update(
                id=uid,
                path=audio,
                manual_bpm=row["manual_bpm"] is not None,
                manual_key=row["manual_key"] is not None,
            )
            if item["manual_bpm"]:
                item["confidence"] = None
            if item["manual_key"]:
                item["key_confidence"] = None
            if caches and row["status"] == "ready":
                with db._connection() as c:
                    cache = json.loads(
                        c.execute(
                            "SELECT cache FROM dj_analysis WHERE uid=?", (uid,)
                        ).fetchone()[0]
                    )
                if item["manual_bpm"]:
                    cache.pop("beatgrid", None)
                item["cache"] = uid + ".json"
                (folder / item["cache"]).write_text(json.dumps(cache), encoding="utf8")
            manifest["tracks"].append(item)
        (folder / playlist).write_text("\n".join(lines) + "\n", encoding="utf8")
        manifest["playlists"].append({"name": name, "file": playlist, "tracks": ids})
    (folder / "dj-library.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf8"
    )
    return manifest
