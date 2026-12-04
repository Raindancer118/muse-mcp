import io
import wave

import numpy as np
from PIL import Image

from musemcp import audio

SR = 22050


def _clicks(bpm: float, seconds: float = 20) -> np.ndarray:
    y = np.zeros(int(SR * seconds), dtype=np.float32)
    step = int(SR * 60 / bpm)
    click = np.sin(2 * np.pi * 1000 * np.arange(400) / SR) * np.hanning(400)
    for start in range(0, len(y) - 400, step):
        y[start:start + 400] += click
    return y


def _chord(freqs, seconds: float = 12) -> np.ndarray:
    t = np.arange(int(SR * seconds)) / SR
    y = sum(np.sin(2 * np.pi * f * t) + 0.3 * np.sin(4 * np.pi * f * t) for f in freqs)
    return (y / np.abs(y).max() * 0.5).astype(np.float32)


def _wav_bytes(y: np.ndarray) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((y * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def test_decode_via_ffmpeg():
    y = audio.decode(_wav_bytes(_chord([440.0], 3)))
    assert abs(len(y) / audio.SR - 3) < 0.1 and y.dtype == np.float32


def test_tempo_from_clicks():
    for bpm in (90, 120, 140):
        a = audio.analyze(_clicks(bpm))
        assert abs(a["tempo"] - bpm) < 3 or abs(a["tempo"] - 2 * bpm) < 4 or abs(a["tempo"] - bpm / 2) < 2


def test_key_of_sustained_triads():
    a_major = audio.analyze(_chord([220.0, 277.18, 329.63, 440.0]))  # A C# E A
    assert a_major["key"] == "A major"
    c_minor = audio.analyze(_chord([261.63, 311.13, 392.0, 523.25]))  # C Eb G C
    assert c_minor["key"] == "C minor"


def test_analysis_fields_and_description():
    a = audio.analyze(_chord([440.0], 8))
    assert {"duration", "tempo", "key", "key_confidence", "loudness_db", "brightness_hz", "energy_curve"} <= a.keys()
    assert len(a["energy_curve"]) == 10 and abs(a["duration"] - 8) < 0.1
    assert "BPM" in audio.describe(a)


def test_render_png():
    y = _clicks(120, 10)
    png = audio.render(y, audio.analyze(y), title="clicks")
    im = Image.open(io.BytesIO(png))
    assert im.format == "JPEG" and im.width >= 800


def test_similarity_prefers_matching_tempo_and_key():
    ref = {"tempo": 120.0, "key": "A minor", "loudness_db": -14, "brightness_hz": 2000}
    near = {"tempo": 122.0, "key": "C major", "loudness_db": -15, "brightness_hz": 2100}  # relative major
    double = {"tempo": 240.0, "key": "A minor", "loudness_db": -14, "brightness_hz": 2000}
    far = {"tempo": 70.0, "key": "F# major", "loudness_db": -30, "brightness_hz": 600}
    assert audio.similarity(ref, near) > audio.similarity(ref, far)
    assert audio.similarity(ref, double) > audio.similarity(ref, far)
    assert 0 <= audio.similarity(ref, far) <= 1 and audio.similarity(ref, ref) > 0.95


def test_declared_bpm_from_title():
    assert audio.declared_bpm("Chill Lofi Melody Loop 95 BPM.wav") == 95
    assert audio.declared_bpm("drum loop 140bpm") == 140
    assert audio.declared_bpm("Symphony No. 5") is None
    assert audio.declared_bpm("1000 BPM noise") is None  # implausible
