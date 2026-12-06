import numpy as np

from src.services.audio_engine import (
    BANDS,
    PRESETS,
    RATE,
    SPECTRUM_EDGES,
    TAPS,
    Equalizer,
    analyse,
    parse_gains,
)


def _tone(hz: float, seconds: float = 1.0, amp: float = 0.5) -> np.ndarray:
    t = np.arange(int(RATE * seconds)) / RATE
    mono = (amp * np.sin(2 * np.pi * hz * t)).astype(np.float32)
    return np.stack([mono, mono], axis=1)


def _rms(x: np.ndarray) -> float:
    return float(np.sqrt((x[TAPS:] ** 2).mean()))


def _run(eq: Equalizer, x: np.ndarray, chunk: int = 4096) -> np.ndarray:
    return np.concatenate([eq.process(x[i:i + chunk]) for i in range(0, len(x), chunk)])


def test_flat_eq_is_a_pure_delay():
    x = _tone(440)
    y = _run(Equalizer(PRESETS["flat"]), x)
    assert np.allclose(y[TAPS // 2:], x[: len(x) - TAPS // 2], atol=2e-3)


def test_band_cut_and_boost_change_level():
    x = _tone(1000)
    cut = [0] * 10
    cut[BANDS.index(1000)] = -12
    assert _rms(_run(Equalizer(cut), x)) < _rms(x) * 0.35  # about -12 dB
    # boosting another band leaves 1 kHz alone apart from the auto preamp headroom
    boost = [0] * 10
    boost[0] = 6
    ratio = _rms(_run(Equalizer(boost), x)) / _rms(x)
    assert abs(ratio - 10 ** (-6 / 20)) < 0.05


def test_chunking_does_not_change_output():
    x = _tone(250, 0.5)
    gains = PRESETS["rock"]
    assert np.allclose(_run(Equalizer(gains), x, 4096), _run(Equalizer(gains), x, 777), atol=1e-5)


def test_analyse_finds_the_tone_band_and_silence():
    bands, vu = analyse(_tone(440)[:4096])
    peak = max(range(16), key=lambda i: bands[i])
    assert SPECTRUM_EDGES[peak] <= 440 < SPECTRUM_EDGES[peak + 1]
    assert 0.5 < vu[0] < 1.0 and abs(vu[0] - vu[1]) < 1e-6
    bands, vu = analyse(np.zeros((4096, 2), np.float32))
    assert max(bands) == 0 and max(vu) == 0


def test_parse_gains_falls_back_to_flat():
    assert parse_gains("1,2,3,4,5,6,7,8,9,10") == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    assert parse_gains("") == PRESETS["flat"]
    assert parse_gains("1,2") == PRESETS["flat"]
    assert parse_gains("a,b,c,d,e,f,g,h,i,j") == PRESETS["flat"]
