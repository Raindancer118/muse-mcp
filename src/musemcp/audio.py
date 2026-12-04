"""Lets Claude 'hear': tempo, key, loudness, brightness and energy curve of a track, plus a picture of it."""
from __future__ import annotations

import math
import re
import subprocess

import librosa
import numpy as np
from PIL import Image, ImageDraw

from .imaging import _font, encode_within_budget

SR = 22050
NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
# Krumhansl-Kessler key profiles
_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


class AudioError(RuntimeError):
    pass


def decode(data: bytes | str, start: float = 0, seconds: float | None = None,
           user_agent: str | None = None) -> np.ndarray:
    """Any format ffmpeg knows (bytes, file path or http URL) -> mono float32 at SR. For URLs ffmpeg seeks with
    range requests, so only the analysed window is downloaded."""
    cmd = ["ffmpeg", "-nostdin", "-loglevel", "error"]
    if isinstance(data, str) and data.startswith("http"):
        cmd += ["-rw_timeout", "20000000"] + (["-user_agent", user_agent] if user_agent else [])
    if start:
        cmd += ["-ss", str(start)]
    cmd += ["-i", "pipe:0" if isinstance(data, bytes) else data]
    if seconds:
        cmd += ["-t", str(seconds)]
    cmd += ["-ac", "1", "-ar", str(SR), "-f", "f32le", "pipe:1"]
    try:
        out = subprocess.run(cmd, input=data if isinstance(data, bytes) else None, capture_output=True,
                             timeout=120, check=True).stdout
    except subprocess.CalledProcessError as e:
        raise AudioError(f"ffmpeg could not decode: {e.stderr.decode(errors='replace')[:200]}") from e
    except subprocess.TimeoutExpired as e:
        raise AudioError("ffmpeg timed out") from e
    y = np.frombuffer(out, dtype=np.float32)
    if len(y) < SR:
        raise AudioError("less than one second of audio")
    return y


def _key(y: np.ndarray) -> tuple[str, float]:
    chroma = librosa.feature.chroma_cqt(y=y, sr=SR).mean(axis=1)
    scores = []
    for tonic in range(12):
        for mode, prof in (("major", _MAJOR), ("minor", _MINOR)):
            scores.append((float(np.corrcoef(chroma, np.roll(prof, tonic))[0, 1]), f"{NOTES[tonic]} {mode}"))
    scores.sort(reverse=True)
    return scores[0][1], round(scores[0][0] - scores[1][0], 3)


def analyze(y: np.ndarray) -> dict:
    rms = librosa.feature.rms(y=y)[0]
    # beat_track returns 0 when there is silence between hits; the global estimate is robust
    # hop 256 halves the BPM quantisation step compared to librosa's default
    tempo = librosa.feature.tempo(onset_envelope=librosa.onset.onset_strength(y=y, sr=SR, hop_length=256), sr=SR,
                                  hop_length=256)
    key, conf = _key(y)
    chunks = np.array_split(rms, 10)
    curve = np.array([c.mean() if len(c) else 0.0 for c in chunks])
    rms_db = 20 * np.log10(np.maximum(rms, 1e-6))
    onsets = librosa.onset.onset_detect(y=y, sr=SR)
    duration = len(y) / SR
    return {
        "duration": round(duration, 2),
        "tempo": round(float(np.atleast_1d(tempo)[0]), 1),
        "key": key,
        "key_confidence": conf,
        "loudness_db": round(float(20 * np.log10(max(float(np.sqrt(np.mean(y ** 2))), 1e-6))), 1),
        "dynamics_db": round(float(np.percentile(rms_db, 95) - np.percentile(rms_db, 10)), 1),
        "brightness_hz": round(float(librosa.feature.spectral_centroid(y=y, sr=SR)[0].mean())),
        "onsets_per_s": round(len(onsets) / duration, 2),
        "energy_curve": [round(float(v), 2) for v in curve / (curve.max() or 1)],
    }


def declared_bpm(title: str) -> float | None:
    """Loops on Freesound & co. usually state their tempo; that beats any estimate."""
    m = re.search(r"(?<!\d)(\d{2,3}(?:\.\d)?)\s?bpm", title, re.I)
    bpm = float(m.group(1)) if m else None
    return bpm if bpm and 40 <= bpm <= 300 else None


_SPARK = "▁▂▃▄▅▆▇█"


def describe(a: dict) -> str:
    bright = a["brightness_hz"]
    tone = "dark" if bright < 1200 else "warm" if bright < 2200 else "bright" if bright < 3500 else "very bright"
    busy = "sparse" if a["onsets_per_s"] < 1.5 else "moderate" if a["onsets_per_s"] < 4 else "busy"
    spark = "".join(_SPARK[min(7, int(v * 7.999))] for v in a["energy_curve"])
    m, s = divmod(round(a["duration"]), 60)
    sure = "clear" if a["key_confidence"] > 0.08 else "ambiguous"
    tempo = f"{a['tempo']:g} BPM (from title)" if a.get("tempo_source") == "title" else f"≈{a['tempo']:g} BPM"
    return (f"{m}:{s:02d} · {tempo} · {a['key']} ({sure}) · {a['loudness_db']:g} dBFS, dynamics "
            f"{a['dynamics_db']:g} dB · {tone} ({bright} Hz centroid) · {busy} ({a['onsets_per_s']:g} onsets/s) · "
            f"energy {spark}")


def _lut() -> np.ndarray:
    anchors = [(0, (8, 6, 22)), (0.35, (110, 30, 120)), (0.65, (230, 80, 70)), (0.85, (252, 170, 60)),
               (1.0, (252, 250, 190))]
    lut = np.zeros((256, 3), dtype=np.uint8)
    for i in range(256):
        x = i / 255
        for (x0, c0), (x1, c1) in zip(anchors, anchors[1:]):
            if x0 <= x <= x1:
                t = (x - x0) / (x1 - x0)
                lut[i] = [round(a + (b - a) * t) for a, b in zip(c0, c1)]
                break
    return lut


_COLORS = _lut()


def render(y: np.ndarray, a: dict, title: str = "", width: int = 1000) -> bytes:
    """Header with the numbers, waveform envelope, mel spectrogram with energy curve and a time axis."""
    head, wave_h, spec_h, axis_h = 52, 110, 240, 22
    im = Image.new("RGB", (width, head + wave_h + spec_h + axis_h), (16, 16, 20))
    d = ImageDraw.Draw(im)
    d.text((12, 8), title[:110] or "audio", fill=(240, 240, 240), font=_font(16))
    d.text((12, 30), describe(a), fill=(170, 170, 180), font=_font(12))

    cols = np.array_split(y, width)
    mid = head + wave_h // 2
    for x, c in enumerate(cols):
        if len(c):
            hi, lo = float(c.max()), float(c.min())
            d.line([(x, mid - hi * wave_h / 2), (x, mid - lo * wave_h / 2)], fill=(120, 170, 220))

    mel = librosa.feature.melspectrogram(y=y, sr=SR, n_mels=128)
    db = librosa.power_to_db(mel, ref=np.max)
    norm = np.clip((db + 80) / 80, 0, 1)[::-1]  # low frequencies at the bottom
    spec = Image.fromarray(_COLORS[(norm * 255).astype(np.uint8)]).resize((width, spec_h), Image.Resampling.BILINEAR)
    im.paste(spec, (0, head + wave_h))
    top = head + wave_h
    pts = [(int((i + 0.5) * width / len(a["energy_curve"])), top + spec_h - 8 - v * (spec_h - 16))
           for i, v in enumerate(a["energy_curve"])]
    d.line(pts, fill=(255, 255, 255), width=2)

    font = _font(11)
    dur = a["duration"]
    step = next(s for s in (5, 10, 15, 30, 60, 120, 300) if dur / s <= 12)
    for t in range(0, int(dur) + 1, step):
        x = int(t / dur * (width - 1))
        d.line([(x, top + spec_h), (x, top + spec_h + 5)], fill=(150, 150, 150))
        d.text((x + 2, top + spec_h + 5), f"{t // 60}:{t % 60:02d}", fill=(150, 150, 150), font=font)
    return encode_within_budget([im], max_side=width)[0]


def _fifths(key: str) -> int:
    note, mode = key.split()
    pc = NOTES.index(note)
    if mode == "minor":
        pc = (pc + 3) % 12  # relative major shares the pitch set
    return pc * 7 % 12


def similarity(ref: dict, other: dict) -> float:
    """0..1: tempo (half/double time counts as close), key on the circle of fifths, loudness, brightness."""
    ratio = max(other["tempo"], 1) / max(ref["tempo"], 1)
    d = min(abs(math.log2(ratio * k)) + (0.05 if k != 1 else 0) for k in (1, 2, 0.5))
    tempo = max(0.0, 1 - d / 0.25)
    dist = abs(_fifths(ref["key"]) - _fifths(other["key"]))
    key = 1 - min(dist, 12 - dist) / 6
    loud = 1 - min(abs(ref["loudness_db"] - other["loudness_db"]) / 20, 1)
    bright = 1 - min(abs(math.log2(max(other["brightness_hz"], 1) / max(ref["brightness_hz"], 1))) / 2, 1)
    return round(0.4 * tempo + 0.3 * key + 0.15 * loud + 0.15 * bright, 3)
