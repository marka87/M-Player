from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
)

from src.services.audio_engine import BANDS, GAIN_RANGE, PRESETS
from src.translations.i18n import tr


def _band_name(hz: int) -> str:
    return f"{hz // 1000}k" if hz >= 1000 else str(hz)


class EqualizerDialog(QDialog):
    """10-band EQ; every change goes straight to the AudioEngine, settings are saved when the dialog hides."""

    def __init__(self, engine, db, parent=None):
        super().__init__(parent)
        self.engine, self.db = engine, db
        self.setWindowTitle(tr("eq_title"))
        root = QVBoxLayout(self)
        root.setSpacing(12)

        top = QHBoxLayout()
        self.chk = QCheckBox(tr("eq_enabled"))
        self.chk.setChecked(engine.eq_enabled)
        self.chk.toggled.connect(engine.set_eq_enabled)
        top.addWidget(self.chk)
        top.addStretch()
        top.addWidget(QLabel(tr("eq_preset")))
        self.preset = QComboBox()
        for key in PRESETS:
            self.preset.addItem(tr(f"eq_{key}"), key)
        self.preset.addItem(tr("eq_custom"), "custom")
        self.preset.currentIndexChanged.connect(self._on_preset)
        top.addWidget(self.preset)
        root.addLayout(top)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        self.sliders, self.values = [], []
        for i, (hz, gain) in enumerate(zip(BANDS, engine.eq.gains)):
            val = QLabel()
            val.setAlignment(Qt.AlignCenter)
            slider = QSlider(Qt.Vertical)
            slider.setRange(-GAIN_RANGE, GAIN_RANGE)
            slider.setValue(round(gain))
            slider.setMinimumHeight(170)
            slider.setToolTip(f"{_band_name(hz)} Hz")
            slider.valueChanged.connect(self._on_slider)
            name = QLabel(_band_name(hz))
            name.setAlignment(Qt.AlignCenter)
            grid.addWidget(val, 0, i)
            grid.addWidget(slider, 1, i, Qt.AlignHCenter)
            grid.addWidget(name, 2, i)
            self.sliders.append(slider)
            self.values.append(val)
        root.addLayout(grid)

        hint = QLabel(tr("eq_hint"))
        hint.setObjectName("secondary")
        root.addWidget(hint)
        buttons = QHBoxLayout()
        reset = QPushButton(tr("eq_reset"))
        reset.clicked.connect(lambda: self.preset.setCurrentIndex(0))
        close = QPushButton(tr("btn_close"))
        close.clicked.connect(self.close)
        buttons.addWidget(reset)
        buttons.addStretch()
        buttons.addWidget(close)
        root.addLayout(buttons)
        self._sync_labels()

    def gains(self) -> list[int]:
        return [s.value() for s in self.sliders]

    def _sync_labels(self) -> None:
        gains = self.gains()
        for label, g in zip(self.values, gains):
            label.setText(f"{g:+d}")
        key = next((k for k, v in PRESETS.items() if v == gains), "custom")
        self.preset.blockSignals(True)
        self.preset.setCurrentIndex(self.preset.findData(key))
        self.preset.blockSignals(False)

    def _on_slider(self, _value: int) -> None:
        self.engine.set_gains(self.gains())
        self._sync_labels()

    def _on_preset(self, index: int) -> None:
        gains = PRESETS.get(self.preset.itemData(index))
        if gains is None:
            return
        for slider, g in zip(self.sliders, gains):
            slider.blockSignals(True)
            slider.setValue(g)
            slider.blockSignals(False)
        self._on_slider(0)

    def hideEvent(self, event) -> None:
        self.db.set_setting("eq_enabled", "1" if self.chk.isChecked() else "0")
        self.db.set_setting("eq_gains", ",".join(str(g) for g in self.gains()))
        super().hideEvent(event)
