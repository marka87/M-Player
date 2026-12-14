"""Audio tap for the real spectrum/VU meters plus a 10-band equalizer.

EQ off: the normal QAudioOutput plays and the tap only analyses (playback path unchanged).
EQ on:  the player has no QAudioOutput; tapped buffers go through an FIR equalizer into a QAudioSink.
"""
from itertools import pairwise

import numpy as np
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtMultimedia import (
    QAudioBufferOutput,
    QAudioFormat,
    QAudioOutput,
    QAudioSink,
    QMediaDevices,
    QMediaPlayer,
)

BANDS = (31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)
PRESETS = {
    "flat": [0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
    "bass": [7, 6, 5, 3, 1, 0, 0, 0, 0, 0],
    "rock": [5, 4, 2, 0, -1, -1, 1, 3, 4, 5],
    "pop": [-1, 1, 3, 4, 3, 1, -1, -1, 0, 1],
    "vocal": [-3, -2, -1, 1, 3, 4, 4, 2, 0, -1],
    "classical": [4, 3, 2, 1, 0, 0, 0, 1, 2, 3],
    "treble": [0, 0, 0, 0, 0, 1, 3, 5, 6, 7],
}
GAIN_RANGE = 12
RATE, CHANNELS, TAPS = 44100, 2, 2048
SPECTRUM_EDGES = np.geomspace(40, 16000, 17)
SINK_SECONDS = 0.25


def parse_gains(text: str) -> list[float]:
    """Saved 'g1,g2,...' setting -> 10 gains; anything malformed falls back to flat."""
    try:
        gains = [float(g) for g in text.split(",")]
    except ValueError:
        return list(PRESETS["flat"])
    return gains if len(gains) == len(BANDS) else list(PRESETS["flat"])


def design_fir(gains_db, rate: int = RATE, taps: int = TAPS) -> np.ndarray:
    """Linear-phase FIR whose response follows the band gains (interpolated on a log-frequency axis)."""
    freqs = np.fft.rfftfreq(taps, 1 / rate)
    db = np.interp(np.log2(np.maximum(freqs, 1.0)), np.log2(BANDS), gains_db)
    h = np.fft.irfft(10 ** (db / 20), taps)
    return np.roll(h, taps // 2) * np.hanning(taps)


class Equalizer:
    """Streaming FIR equalizer (FFT overlap-add) for float frames shaped (n, channels)."""

    def __init__(self, gains=None):
        self.tail = None
        self.set_gains(gains or PRESETS["flat"])

    def set_gains(self, gains) -> None:
        self.gains = [max(-GAIN_RANGE, min(GAIN_RANGE, float(g))) for g in gains]
        headroom = 10 ** (-max(0.0, max(self.gains)) / 20)  # auto preamp so boosts do not clip
        self.fir = design_fir(self.gains) * headroom
        self._spectra = {}

    def reset(self) -> None:
        self.tail = None

    def process(self, x: np.ndarray) -> np.ndarray:
        n, m = len(x), len(self.fir)
        size = 1 << (n + m - 2).bit_length()
        h = self._spectra.get(size)
        if h is None:
            h = self._spectra[size] = np.fft.rfft(self.fir, size)
        y = np.fft.irfft(np.fft.rfft(x, size, axis=0) * h[:, None], size, axis=0)[: n + m - 1]
        if self.tail is not None and self.tail.shape[1] == x.shape[1]:
            y[: m - 1] += self.tail
        self.tail = y[n:].copy()
        return np.clip(y[:n], -1.0, 1.0).astype(np.float32)


def analyse(x: np.ndarray, rate: int = RATE) -> tuple[list[float], list[float]]:
    """16 log-spaced spectrum bands and per-channel VU, each scaled 0..1 (60 dB / 48 dB window)."""
    mono = x.mean(axis=1)[-2048:]
    if len(mono) < 256:
        return [0.0] * 16, [0.0] * x.shape[1]
    spec = np.abs(np.fft.rfft(mono * np.hanning(len(mono)))) / (len(mono) / 4)
    idx = np.searchsorted(np.fft.rfftfreq(len(mono), 1 / rate), SPECTRUM_EDGES)
    bands = np.array([spec[a:max(b, a + 1)].max() for a, b in pairwise(idx)])
    levels = np.clip((20 * np.log10(bands + 1e-9) + 60) / 60, 0, 1)
    rms = np.sqrt((x.astype(np.float64) ** 2).mean(axis=0))
    vu = np.clip((20 * np.log10(rms + 1e-9) + 48) / 48, 0, 1)
    return levels.tolist(), vu.tolist()


class AudioEngine(QObject):
    """Owns the player's audio output. Drop-in for the QAudioOutput volume API (volume/setVolume)."""

    levelsChanged = Signal(list, list)  # spectrum bands, VU per channel

    def __init__(self, player: QMediaPlayer, parent=None):
        super().__init__(parent)
        self.player = player
        self.output = QAudioOutput(self)
        self.player.setAudioOutput(self.output)
        self.fmt = QAudioFormat()
        self.fmt.setSampleRate(RATE)
        self.fmt.setChannelCount(CHANNELS)
        self.fmt.setSampleFormat(QAudioFormat.Float)
        self.tap = QAudioBufferOutput(self.fmt, self)
        self.tap.audioBufferReceived.connect(self._on_buffer)
        self.player.setAudioBufferOutput(self.tap)
        self.player.playbackStateChanged.connect(self._on_state)
        self.eq = Equalizer()
        self.eq_enabled = False
        self._volume = 1.0
        self.sink = self.dev = None
        self.pending = bytearray()
        self.flush_timer = QTimer(self)
        self.flush_timer.setInterval(20)
        self.flush_timer.timeout.connect(self._flush)
        self.devices = QMediaDevices(self)
        self.devices.audioOutputsChanged.connect(self._on_devices_changed)

    # --- QAudioOutput-compatible volume API
    def volume(self) -> float:
        return self._volume

    def setVolume(self, value: float) -> None:
        self._volume = value
        self.output.setVolume(value)
        if self.sink:
            self.sink.setVolume(value)

    # --- equalizer
    def set_gains(self, gains) -> None:
        self.eq.set_gains(gains)

    def set_eq_enabled(self, enabled: bool) -> None:
        if enabled == self.eq_enabled:
            return
        self.eq_enabled = enabled
        if enabled:
            self.player.setAudioOutput(None)
            self._start_sink()
        else:
            self._stop_sink()
            self.player.setAudioOutput(self.output)

    def _start_sink(self) -> None:
        self._stop_sink()
        self.sink = QAudioSink(QMediaDevices.defaultAudioOutput(), self.fmt, self)
        self.sink.setBufferSize(int(RATE * SINK_SECONDS) * CHANNELS * 4)
        self.sink.setVolume(self._volume)
        self.dev = self.sink.start()
        self.eq.reset()
        self.flush_timer.start()

    def _stop_sink(self) -> None:
        self.flush_timer.stop()
        self.pending.clear()
        if self.sink:
            self.sink.stop()
            self.sink.deleteLater()
        self.sink = self.dev = None

    def _on_devices_changed(self) -> None:
        if self.eq_enabled:
            self._start_sink()
        else:
            self.output.setDevice(QMediaDevices.defaultAudioOutput())

    def _on_state(self, state) -> None:
        if not self.sink:
            if state != QMediaPlayer.PlayingState:
                self.levelsChanged.emit([0.0] * 16, [0.0] * CHANNELS)
            return
        if state == QMediaPlayer.PausedState:
            self.sink.suspend()
        elif state == QMediaPlayer.PlayingState:
            self.sink.resume()
        else:
            self._start_sink()  # stop / track change: drop queued audio
        if state != QMediaPlayer.PlayingState:
            self.levelsChanged.emit([0.0] * 16, [0.0] * CHANNELS)

    def _on_buffer(self, buf) -> None:
        if buf.format().sampleFormat() != QAudioFormat.Float or buf.frameCount() == 0:
            return
        x = np.frombuffer(buf.constData(), np.float32).reshape(-1, buf.format().channelCount())
        if self.sink:
            x = self.eq.process(x)
            self.pending += x.tobytes()
            # shortcut: buffers arrive on the GUI thread, so a UI freeze longer than SINK_SECONDS drops audio;
            # we skip the backlog to stay in sync. Move the player to a worker thread if that ever bites.
            limit = int(RATE * SINK_SECONDS * 1.5) * CHANNELS * 4
            if len(self.pending) > limit:
                del self.pending[: len(self.pending) - limit]
            self._flush()
        self.levelsChanged.emit(*analyse(x))

    def _flush(self) -> None:
        if not self.dev or not self.pending:
            return
        free = self.sink.bytesFree() // 8 * 8  # whole stereo float frames
        if free <= 0:
            return
        written = self.dev.write(bytes(self.pending[:free]))
        if written > 0:
            del self.pending[:written]
