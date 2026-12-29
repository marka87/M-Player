"""Optional DJ library window."""

import json
import sqlite3
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (
    QAbstractTableModel,
    QObject,
    QSortFilterProxyModel,
    Qt,
    QThreadPool,
    QTimer,
    Signal,
)
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTableView,
    QVBoxLayout,
)

from src.services import dj
from src.translations.i18n import tr


class Results(QObject):
    loaded = Signal(list)
    exported = Signal(str)
    failed = Signal(str)


FIELDS = [
    "artist",
    "title",
    "bpm",
    "key",
    "camelot",
    "energy",
    "genre",
    "year",
    "duration",
    "lufs",
    "status",
    "true_peak",
    "confidence",
]


class Model(QAbstractTableModel):
    rows = ()

    def rowCount(self, parent=None):
        return len(self.rows)

    def columnCount(self, parent=None):
        return len(FIELDS)

    def headerData(self, section, orientation, role):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            k = FIELDS[section]
            return {
                "bpm": "BPM",
                "lufs": "LUFS",
                "duration": tr("dj_duration"),
                "true_peak": "dBTP",
                "confidence": "BPM conf.",
            }.get(k, tr("dj_" + k, k.title()))

    def data(self, index, role):
        row = self.rows[index.row()]
        if role == Qt.DisplayRole:
            k = FIELDS[index.column()]
            value = row.get(k)
            if k == "status":
                return tr("dj_" + value)
            return round(value, 2) if isinstance(value, float) else value
        if role == Qt.ToolTipRole:
            return row.get("error") or "\n".join(
                f"{k}: {row[k]}"
                for k in (
                    "file_path",
                    "alternatives",
                    "key_confidence",
                    "intro_end",
                    "outro_start",
                    "manual_key",
                    "manual_bpm",
                )
                if row.get(k)
            )


class Library(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.db = parent.db
        self.jobs = parent.dj_jobs
        self.setWindowTitle("DJ Library · DJ Magnus")
        self.resize(1160, 630)
        layout = QVBoxLayout(self)

        def line():
            box = QHBoxLayout()
            layout.addLayout(box)
            return box

        def button(text, slot):
            b = QPushButton(text)
            b.setObjectName("toolbarBtn")
            b.setAutoDefault(False)
            b.clicked.connect(slot)
            bar.addWidget(b)
            return b

        bar = line()
        self.source = QComboBox()
        self.source.setMaximumWidth(230)
        self.source.addItem(tr("dj_all_tracks"))
        self.source.addItems(self.db.playlist_names())
        bar.addWidget(self.source)
        self.presets = {
            "Warm-up": {"energy_max": "4"},
            "Dance": {"genre": "Dance"},
            "Hungarian Party": {"genre": "Hungarian"},
            "Peak Time": {"energy_min": "9"},
            "Cooldown": {"energy_max": "3"},
            "Retro": {"year_max": "1999"},
            "High Energy": {"energy_min": "8"},
            "Recently Added": {"days": "30"},
        }
        with self.db._connection() as c:
            self.presets.update(
                {
                    n: json.loads(r)
                    for n, r in c.execute("SELECT name,rules FROM dj_rules")
                }
            )
        self.smart = QComboBox()
        self.smart.setMaximumWidth(210)
        self.smart.addItems(["Smart Playlist"] + list(self.presets))
        bar.addWidget(self.smart)
        button(tr("dj_save_rule"), self.save)
        button("± 5 BPM", lambda: self.related("bpm"))
        button("Harmonic Mixing", lambda: self.related("key"))
        button(
            tr("dj_suggestions"),
            lambda: self.related("score"),
        )
        button(tr("dj_reset"), lambda: self.apply({}))
        bar = line()
        self.inputs = {}
        for k, title in zip(
            [
                "bpm_min",
                "bpm_max",
                "energy_min",
                "energy_max",
                "genre",
                "year",
                "year_max",
                "days",
            ],
            [
                "BPM ≥",
                "BPM ≤",
                tr("dj_energy") + " ≥",
                tr("dj_energy") + " ≤",
                tr("dj_genre"),
                tr("dj_year"),
                tr("dj_year") + " ≤",
                tr("dj_days"),
            ],
        ):
            if k == "year":
                bar = line()
            w = QLineEdit()
            w.setToolTip(title)
            w.setPlaceholderText(title)
            if k != "genre":
                w.setValidator(
                    QRegularExpressionValidator(
                        r"(?:[0-9]{1,5}(?:\.[0-9]{1,2})?)?"
                        if k.startswith("bpm")
                        else r"[0-9]{0,5}"
                    )
                )
            self.inputs[k] = w
            bar.addWidget(w)
            w.textChanged.connect(self.filter)
        for k, title, options in [
            ("key", tr("dj_key"), dj.KEYS),
            ("camelot", "Camelot ±", sorted(dj.KEYS.values())),
            ("status", tr("dj_status"), ["ready", "pending", "error"]),
        ]:
            w = QComboBox()
            w.addItem(title)
            for value in options:
                w.addItem(tr("dj_" + value) if k == "status" else value, value)
            bar.addWidget(w)
            self.inputs[k] = w
            w.currentIndexChanged.connect(self.filter)
        self.favorite = QCheckBox("★")
        bar.addWidget(self.favorite)
        self.favorite.toggled.connect(self.filter)
        self.table = QTableView()
        self.model = Model(self)
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.table.setModel(self.proxy)
        self.table.setSelectionBehavior(QTableView.SelectRows)
        self.table.setSortingEnabled(True)
        self.table.sortByColumn(-1, Qt.AscendingOrder)
        self.table.setAlternatingRowColors(True)
        for i, width in enumerate(
            [150, 190, 70, 55, 80, 70, 95, 60, 78, 65, 80, 70, 90]
        ):
            self.table.setColumnWidth(i, width)
        layout.addWidget(self.table)
        self.table.doubleClicked.connect(self.play)
        bar = line()
        self.scope = QComboBox()
        self.scope.addItems(
            [
                tr("dj_view"),
                tr("dj_selection"),
                tr("dj_library"),
            ]
        )
        bar.addWidget(self.scope)
        button(tr("dj_analyze"), self.batch)
        button("BPM / " + tr("dj_key"), self.correct)
        button("Ⅱ / ▶", self.pause)
        button(tr("dj_cancel"), lambda: self.jobs.cancel())
        self.cpu = QSpinBox()
        self.cpu.setRange(10, 100)
        self.cpu.setSuffix("% CPU")
        self.cpu.setValue(self.jobs.cpu)
        self.cpu.valueChanged.connect(self.speed)
        bar.addWidget(self.cpu)
        self.relative = QCheckBox(tr("dj_relative"))
        self.relative.setChecked(True)
        self.cache = QCheckBox("Cache")
        bar.addWidget(self.relative)
        bar.addWidget(self.cache)
        button("Export", self.export)
        bar = line()
        self.progress = QProgressBar()
        self.message = QLabel()
        bar.addWidget(self.progress)
        bar.addWidget(self.message)
        self.reference = None
        self.source.currentIndexChanged.connect(self.reload)
        self.smart.activated.connect(
            lambda i: self.apply(self.presets.get(self.smart.currentText(), {}))
        )
        self.auto = QCheckBox(tr("dj_auto"))
        self.auto.setChecked(self.jobs.auto)
        self.auto.toggled.connect(self.jobs.set_auto)
        bar.addWidget(self.auto)
        self.results = Results()
        self.results.loaded.connect(self.loaded)
        self.results.exported.connect(self.exported)
        self.results.failed.connect(self.failed)
        self.all = self.rows = []
        self.loading = self.again = False
        self.last = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(600)
        self.tick()

    def tick(self):
        j = self.jobs
        self.progress.setRange(0, max(1, j.total))
        self.progress.setValue(j.done)
        self.message.setText(
            f"{'Ⅱ' if j.paused else ''} {j.done}/{j.total}  {j.current[:48]}"
        )
        if self.last != (j.done, j.total):
            self.last = (j.done, j.total)
            self.reload()

    def reload(self):
        if self.loading:
            self.again = True
            return
        self.loading = True
        db, results = self.db, self.results

        def read():
            try:
                results.loaded.emit(dj.tracks(db))
            except (OSError, ValueError, sqlite3.Error) as exc:
                results.failed.emit(str(exc))

        QThreadPool.globalInstance().start(read)

    def failed(self, message):
        self.loading = False
        QMessageBox.warning(self, "DJ Magnus", message)

    def exported(self, folder):
        QMessageBox.information(self, "DJ Magnus", folder)

    def loaded(self, rows):
        self.loading = False
        if self.again:
            self.again = False
            self.reload()
        self.all = rows
        self.rows = self.all
        if self.source.currentIndex():
            lookup = {r["id"]: r for r in self.all}
            self.rows = [
                lookup[r["id"]]
                for r in self.db.playlist_tracks(self.source.currentText())
                if r["id"] in lookup
            ]
        self.filter()

    def rules(self):
        rules = {
            k: (w.currentData() if w.currentIndex() else "")
            if isinstance(w, QComboBox)
            else (w.text().strip() if w.hasAcceptableInput() else "")
            for k, w in self.inputs.items()
        }
        rules["favorite"] = self.favorite.isChecked()
        return rules

    def apply(self, rules):
        self.reference = None
        for k, w in self.inputs.items():
            w.blockSignals(True)
            if isinstance(w, QComboBox):
                w.setCurrentIndex(max(0, w.findData(rules.get(k, ""))))
            else:
                w.setText(rules.get(k, ""))
            w.blockSignals(False)
        self.favorite.setChecked(rules.get("favorite", False))
        self.table.sortByColumn(-1, Qt.AscendingOrder)
        self.filter()

    def filter(self):
        selected = {r["uid"] for r in self.selection()}
        rules = self.rules()
        rows = [r for r in self.rows if dj.matches(r, rules)]
        if self.reference:
            rows = [r for r in rows if r["uid"] != self.reference["uid"]]
            rows.sort(key=lambda r: dj.score(self.reference, r), reverse=True)
        self.model.beginResetModel()
        self.model.rows = rows
        self.model.endResetModel()
        if selected:
            sm = self.table.selectionModel()
            for i, r in enumerate(self.view()):
                if r["uid"] in selected:
                    sm.select(
                        self.proxy.index(i, 0),
                        sm.SelectionFlag.Select | sm.SelectionFlag.Rows,
                    )
        self.setWindowTitle(f"DJ Library · DJ Magnus ({len(rows)})")

    def selection(self):
        return [
            self.model.rows[self.proxy.mapToSource(i).row()]
            for i in sorted(
                self.table.selectionModel().selectedRows(), key=lambda i: i.row()
            )
        ]

    def view(self):
        return [
            self.model.rows[self.proxy.mapToSource(self.proxy.index(i, 0)).row()]
            for i in range(len(self.model.rows))
        ]

    def target(self):
        return (self.view, self.selection, lambda: self.all)[
            self.scope.currentIndex()
        ]()

    def play(self, index):
        rows = self.view()
        self.parent().play(rows[index.row()], index.row(), rows)

    def save(self):
        name, ok = QInputDialog.getText(self, "Smart Playlist", tr("dj_name"))
        if ok and name.strip():
            with self.db._connection() as c:
                c.execute(
                    "INSERT OR REPLACE INTO dj_rules VALUES (?,?)",
                    (name, json.dumps(self.rules())),
                )
            if name not in self.presets:
                self.smart.addItem(name)
            self.presets[name] = self.rules()
            self.smart.setCurrentText(name)

    def related(self, mode):
        if not self.selection():
            return
        r = self.selection()[0]
        if mode == "score":
            self.reference = r
            self.table.sortByColumn(-1, Qt.AscendingOrder)
            self.filter()
        elif mode == "key" and r["camelot"]:
            self.apply({"camelot": r["camelot"]})
        elif mode == "bpm" and r.get("bpm"):
            self.apply(
                {
                    "bpm_min": str(round(r["bpm"] - 5, 2)),
                    "bpm_max": str(round(r["bpm"] + 5, 2)),
                }
            )

    def batch(self):
        self.jobs.submit([r["file_path"] for r in self.target()], force=True)

    def speed(self, value):
        self.jobs.cpu = value
        self.db.set_setting("dj_cpu", str(value))

    def pause(self):
        self.jobs.paused = not self.jobs.paused

    def correct(self):
        if not self.selection():
            return
        r = self.selection()[0]
        dialog = QDialog(self)
        dialog.setWindowTitle(r["title"])
        form = QFormLayout(dialog)
        bpm = QDoubleSpinBox()
        bpm.setRange(0, 400)
        bpm.setSpecialValueText("Auto")
        bpm.setValue(r["manual_bpm"] or 0)
        key = QComboBox()
        key.addItems(["Auto"] + list(dj.KEYS))
        key.setCurrentText(r["manual_key"] or "Auto")
        form.addRow("BPM", bpm)
        form.addRow(tr("dj_key"), key)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec():
            with self.db._connection() as c:
                c.execute(
                    "UPDATE dj_analysis SET manual_bpm=?, manual_key=? WHERE uid=?",
                    (
                        bpm.value() or None,
                        key.currentText() if key.currentIndex() else None,
                        r["uid"],
                    ),
                )
            self.reload()

    def export(self):
        rows = self.target()
        if not rows:
            return
        directory = QFileDialog.getExistingDirectory(self, "DJ Magnus")
        if directory:
            folder = Path(directory) / datetime.now().strftime("DJ-%Y%m%d-%H%M%S-%f")
            groups = {
                self.source.currentText()
                if self.source.currentIndex() and self.scope.currentIndex() == 0
                else "M-Player": [r["uid"] for r in rows]
            }
            full = self.scope.currentIndex() == 2
            db, results = self.db, self.results
            presets = self.presets.copy()
            relative, caches = self.relative.isChecked(), self.cache.isChecked()

            def write():
                try:
                    if full:
                        ids = {r["id"]: r["uid"] for r in rows}
                        for name in db.playlist_names():
                            groups["Playlist · " + name] = [
                                ids[r["id"]]
                                for r in db.playlist_tracks(name)
                                if r["id"] in ids
                            ]
                        for name, rules in presets.items():
                            groups["Smart · " + name] = [
                                r["uid"] for r in rows if dj.matches(r, rules)
                            ]
                    dj.export(db, folder, groups, relative, caches)
                    results.exported.emit(str(folder))
                except (OSError, ValueError, LookupError, sqlite3.Error) as exc:
                    results.failed.emit(str(exc))

            QThreadPool.globalInstance().start(write)
