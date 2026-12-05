"""A quiet, original music bed, generated to fit the episode it sits under.

Explainer channels tend to run soft ambient piano under the narration: barely
there while someone is talking, a little more present in the pauses, so the
silence between sentences does not feel like dead air. Licensed tracks are
the usual answer, but a track never fits the cut, and the well-known ones
belong to someone. This module writes its own instead:

    pad      slow sustained chords, detuned and low-passed, one every 8 s
    piano    a few soft notes per chord, struck from the chord and its
             pentatonic neighbours, with an inharmonic, decaying tone
    bass     the chord root, two octaves down, very soft
    room     a synthetic reverb tail, so it all sounds played in a space

It is rendered to the exact length of the video, and the level is shaped
from the narration cues: `level` dBFS while the voice is speaking and
`duck` dB more in the gaps, with half-second ramps between them, a fade in
at the start and a longer fade out at the end. Every episode gets its own
key and progression, seeded from its narration, so two videos do not share
a soundtrack, but re-renders of the same episode do.

Generated audio is cached by its inputs, so the render/repair loop does not
pay for it more than once.
"""

from __future__ import annotations

import hashlib
import json
import math
import wave
from pathlib import Path

import numpy as np

SR = 32000
VERSION = 1          # bump when the sound changes, so the cache is not reused
CHORD_SECONDS = 8.0

# Progressions as semitone offsets from the key's root, voiced in the middle
# register. All are diatonic, unresolved and slow: nothing here should pull
# attention away from the voice.
PROGRESSIONS = [
    [[0, 4, 7, 11, 14], [-3, 0, 4, 7, 11], [-7, -3, 0, 4, 7], [-5, -1, 2, 7, 9]],   # I-vi-IV-V
    [[0, 4, 7, 14], [-7, -3, 0, 7, 11], [-3, 0, 4, 7], [-7, -3, 0, 2, 7]],          # I-IV-vi-IV
    [[-3, 0, 4, 7, 11], [-7, -3, 0, 4, 9], [0, 4, 7, 11, 14], [-5, -1, 2, 5, 9]],   # vi-IV-I-V
]
PENTATONIC = [0, 2, 4, 7, 9]
KEYS = [50, 51, 53, 55, 57]   # D, E flat, F, G, A, as the MIDI note of the root


def _hz(midi: float) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def _seed(text: str) -> int:
    return int(hashlib.sha1(text.encode()).hexdigest()[:8], 16)


def _pad(chords, total: int, rng: np.random.Generator) -> np.ndarray:
    out = np.zeros((total, 2))
    seg = int(CHORD_SECONDS * SR)
    fade = int(2.5 * SR)
    for i in range(math.ceil(total / seg) + 1):
        notes = chords[i % len(chords)]
        start = i * seg - fade
        n = seg + 2 * fade
        lo, hi = max(0, start), min(total, start + n)
        if hi <= lo:
            continue
        t = np.arange(lo - start, hi - start) / SR
        env = np.ones_like(t)
        a = fade / SR
        env = np.minimum(env, np.clip(t / a, 0, 1))
        env = np.minimum(env, np.clip((n / SR - t) / a, 0, 1))
        env = 0.5 - 0.5 * np.cos(np.pi * env)
        chunk = np.zeros((len(t), 2))
        for note in notes:
            f = _hz(note)
            for side, cents in ((0, -4.0), (1, 4.0)):
                ff = f * 2 ** (cents / 1200)
                phase = rng.uniform(0, 2 * np.pi)
                tone = (np.sin(2 * np.pi * ff * t + phase)
                        + 0.22 * np.sin(4 * np.pi * ff * t + phase)
                        + 0.06 * np.sin(6 * np.pi * ff * t + phase))
                chunk[:, side] += tone
        chunk *= env[:, None] / max(1, len(notes))
        out[lo:hi] += chunk
    return out


def _piano_note(midi: float, seconds: float = 4.5) -> np.ndarray:
    f = _hz(midi)
    t = np.arange(int(seconds * SR)) / SR
    tone = np.zeros_like(t)
    b = 0.0004                              # string stiffness: partials run sharp
    for k in range(1, 7):
        fk = k * f * math.sqrt(1 + b * k * k)
        if fk > SR / 2.2:
            break
        tone += np.sin(2 * np.pi * fk * t) * np.exp(-t * (0.9 + 0.7 * k)) / k ** 1.4
    attack = np.clip(t / 0.006, 0, 1)
    return tone * attack


def _piano(chords, total: int, rng: np.random.Generator) -> np.ndarray:
    out = np.zeros((total, 2))
    seg = CHORD_SECONDS
    for i in range(math.ceil(total / (seg * SR))):
        notes = chords[i % len(chords)]
        root = min(notes)
        pool = sorted({n + 12 for n in notes} | {root + 12 + p for p in PENTATONIC}
                      | {root + 24 + p for p in PENTATONIC[:3]})
        beats = rng.choice(np.arange(0, seg, 0.5), size=rng.integers(2, 5), replace=False)
        for beat in sorted(beats):
            start = int((i * seg + beat) * SR)
            if start >= total:
                continue
            note = _piano_note(float(rng.choice(pool)))
            vel = rng.uniform(0.55, 1.0)
            pan = rng.uniform(0.3, 0.7)
            end = min(total, start + len(note))
            piece = note[:end - start] * vel
            out[start:end, 0] += piece * math.sqrt(1 - pan)
            out[start:end, 1] += piece * math.sqrt(pan)
    return out


def _bass(chords, total: int) -> np.ndarray:
    seg = int(CHORD_SECONDS * SR)
    out = np.zeros(total)
    for i in range(math.ceil(total / seg)):
        f = _hz(min(chords[i % len(chords)]) - 12)
        lo, hi = i * seg, min(total, (i + 1) * seg)
        t = np.arange(hi - lo) / SR
        env = np.clip(t / 1.5, 0, 1) * np.clip((CHORD_SECONDS - t) / 1.5, 0, 1)
        out[lo:hi] = np.sin(2 * np.pi * f * t) * env
    return np.stack([out, out], axis=1)


def _reverb(x: np.ndarray, rng: np.random.Generator, seconds: float = 3.2,
            wet: float = 0.38) -> np.ndarray:
    from scipy.signal import butter, fftconvolve, sosfilt
    n = int(seconds * SR)
    t = np.arange(n) / SR
    decay = np.exp(-6.9 * t / seconds)      # -60 dB at `seconds`
    sos = butter(2, 3200, "low", fs=SR, output="sos")
    out = np.empty_like(x)
    for side in (0, 1):
        ir = sosfilt(sos, rng.standard_normal(n)) * decay
        ir[: int(0.012 * SR)] = 0           # a short pre-delay keeps the attack clean
        ir /= np.sqrt((ir ** 2).sum())
        out[:, side] = (1 - wet) * x[:, side] + wet * fftconvolve(x[:, side], ir)[: len(x)]
    return out


def level_envelope(total: int, cues: list[tuple[float, float]], level: float, duck: float,
                   fade_in: float = 3.0, fade_out: float = 5.0, ramp: float = 0.5) -> np.ndarray:
    """Gain per sample: `level` dB under speech, `level + duck` in the gaps."""
    t = np.arange(total) / SR
    speaking = np.zeros(total)
    for start, end in cues:
        speaking[int(max(0, start - 0.15) * SR):int(min(total / SR, end + 0.3) * SR)] = 1.0
    # Smooth the switch so the bed swells and dips instead of stepping.
    width = max(1, int(ramp * SR))
    kernel = np.hanning(2 * width + 1)
    kernel /= kernel.sum()
    speaking = np.convolve(speaking, kernel, mode="same")
    db = level + duck * (1 - speaking)
    gain = 10 ** (db / 20)
    gain *= np.clip(t / fade_in, 0, 1) ** 2
    gain *= np.clip((total / SR - t) / fade_out, 0, 1) ** 1.5
    return gain


def generate(duration: float, cues: list[tuple[float, float]], seed_text: str,
             level: float = -40.0, duck: float = 6.0) -> np.ndarray:
    """A stereo float array, `duration` seconds long, shaped around the cues."""
    seed = _seed(seed_text)
    rng = np.random.default_rng(seed)
    key = KEYS[seed % len(KEYS)]
    prog = PROGRESSIONS[(seed // len(KEYS)) % len(PROGRESSIONS)]
    chords = [[key + n for n in chord] for chord in prog]
    total = max(1, int(duration * SR))

    mix = (0.55 * _pad(chords, total, rng) + 0.45 * _piano(chords, total, rng)
           + 0.18 * _bass(chords, total))
    from scipy.signal import butter, sosfilt
    sos = butter(2, 2400, "low", fs=SR, output="sos")
    mix = sosfilt(sos, mix, axis=0)
    mix = _reverb(mix, rng)
    rms = float(np.sqrt((mix ** 2).mean())) or 1.0
    mix /= rms                              # unit RMS, so `level` means dBFS RMS
    mix *= level_envelope(total, cues, level, duck)[:, None]
    peak = float(np.abs(mix).max())
    if peak > 0.5:                          # it is a bed; it never gets loud
        mix *= 0.5 / peak
    return mix


def write_wav(samples: np.ndarray, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return path


def from_track(track: Path, duration: float, cues: list[tuple[float, float]],
               level: float = -40.0, duck: float = 6.0) -> np.ndarray:
    """Your own (licensed) track, looped to length and levelled like a generated bed."""
    from pydub import AudioSegment
    seg = AudioSegment.from_file(str(track)).set_frame_rate(SR).set_channels(2)
    raw = np.frombuffer(seg.raw_data, dtype=np.int16 if seg.sample_width == 2 else np.int32)
    x = raw.reshape(-1, 2).astype(float) / float(2 ** (8 * seg.sample_width - 1))
    total = max(1, int(duration * SR))
    x = np.tile(x, (math.ceil(total / len(x)), 1))[:total]
    x /= float(np.sqrt((x ** 2).mean())) or 1.0
    return x * level_envelope(total, cues, level, duck)[:, None]


def bed_for(duration: float, cues: list[tuple[float, float]], seed_text: str,
            cache_dir: Path, level: float = -40.0, duck: float = 6.0,
            source: str = "generated") -> Path | None:
    """The cached music bed for this cut, made on first use.

    `source` is "generated", a path to an audio file, or "" / "none" for no music.
    """
    if not source or source.lower() in ("none", "off", "false"):
        return None
    track = None if source == "generated" else Path(source).expanduser()
    if track is not None and not track.exists():
        raise FileNotFoundError(f"music track {track} not found")
    key = hashlib.sha1(json.dumps({
        "v": VERSION, "d": round(duration, 2), "seed": seed_text, "level": level, "duck": duck,
        "cues": [[round(a, 2), round(b, 2)] for a, b in cues],
        "track": hashlib.sha1(track.read_bytes()).hexdigest() if track else None,
    }).encode()).hexdigest()[:16]
    path = Path(cache_dir) / "music" / f"bed-{key}.wav"
    if not path.exists():
        samples = (from_track(track, duration, cues, level, duck) if track
                   else generate(duration, cues, seed_text, level, duck))
        write_wav(samples, path)
    return path
