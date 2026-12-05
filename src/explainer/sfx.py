"""Small synthesised sound effects, cached as wav files.

Why synthesised rather than sampled: an explainer needs maybe six noises, each
a few hundred milliseconds, and they have to sit *under* a voice without ever
competing with it. Library samples arrive mastered loud and bright for games
and UI, so every one of them would need trimming, filtering and levelling
anyway — and they come with licences to track. A few lines of numpy give a
deterministic, quiet, dependency-free set that is tuned for this one job.

The rule they are built to: a sound effect marks a *transition*, never a
state. One per visual event, none under running narration, and all of them
quiet enough that muting them changes nothing about whether the video makes
sense.

    self.sfx("pop")          # a label lands
    self.play(FadeIn(tag))
"""

from __future__ import annotations

import hashlib
import struct
import wave
from pathlib import Path

import numpy as np

RATE = 44100

# Peak amplitude per effect, before the scene's own gain. These are deliberately
# low: the voice is the signal, and a cue that makes someone reach for the
# volume has already failed.
PEAK = 0.18


def _env(n: int, attack: float = 0.004, decay: float = 1.0, power: float = 2.4) -> np.ndarray:
    """An attack-then-decay envelope. Nothing clicks at its edges."""
    t = np.linspace(0, 1, n, endpoint=False)
    a = max(1, int(attack * RATE))
    env = np.exp(-power * t / max(decay, 1e-6))
    env[:a] *= np.linspace(0, 1, a)
    env[-64:] *= np.linspace(1, 0, 64)      # never end on a step
    return env


def _noise(n: int, seed: int) -> np.ndarray:
    return np.random.default_rng(seed).standard_normal(n)


def _lowpass(x: np.ndarray, cutoff: float, poles: int = 1) -> np.ndarray:
    """Lowpass by cascading one-pole sections.

    One pole rolls off at only 6 dB an octave, which leaves white noise still
    sounding like hiss well above the cutoff — a "whoosh" built on it measures
    brighter than the snap it is supposed to sit beneath. Two or three poles
    cost nothing here and actually darken the sound.
    """
    a = np.exp(-2 * np.pi * cutoff / RATE)
    out = np.asarray(x, dtype=float)
    for _ in range(max(1, poles)):
        acc, buf = 0.0, np.empty_like(out)
        for i, v in enumerate(out):
            acc = a * acc + (1 - a) * v
            buf[i] = acc
        out = buf
    return out


def _tone(freq, n: int, shape=None) -> np.ndarray:
    """A sine whose pitch may glide: `freq` is a number or a per-sample array."""
    f = np.full(n, float(freq)) if np.isscalar(freq) else np.asarray(freq, dtype=float)
    phase = 2 * np.pi * np.cumsum(f) / RATE
    wave_ = np.sin(phase)
    return wave_ if shape is None else wave_ * shape


def _tick() -> np.ndarray:
    """A soft click: a label or a chip appearing."""
    n = int(0.055 * RATE)
    body = _lowpass(_noise(n, 1), 2600, poles=2) * 6.0
    return (body + 0.7 * _tone(1500, n)) * _env(n, decay=0.18, power=5.0)


def _pop() -> np.ndarray:
    """A short pitch-drop: something lands, or snaps into place."""
    n = int(0.11 * RATE)
    glide = np.linspace(760, 300, n)
    return _tone(glide, n) * _env(n, decay=0.3, power=4.2)


def _whoosh() -> np.ndarray:
    """Filtered noise that swells and fades: something travels across frame."""
    n = int(0.42 * RATE)
    t = np.linspace(0, 1, n, endpoint=False)
    swell = np.sin(np.pi * t) ** 1.6
    return _lowpass(_noise(n, 7), 900, poles=3) * 14.0 * swell


def _chime() -> np.ndarray:
    """Two partials, slow decay: a reveal worth pausing on. Use sparingly."""
    n = int(0.75 * RATE)
    env = _env(n, attack=0.008, decay=0.45, power=3.0)
    return (_tone(1174.7, n) + 0.55 * _tone(1760.0, n) + 0.3 * _tone(2637.0, n)) * env / 1.85


def _thud() -> np.ndarray:
    """Low and brief: an impact, a cut, a door closing on a step."""
    n = int(0.22 * RATE)
    glide = np.linspace(150, 58, n)
    body = _tone(glide, n)
    knock = _lowpass(_noise(n, 11), 320, poles=3) * 9.0
    return (body + 0.22 * knock) * _env(n, decay=0.26, power=4.0)


def _snap() -> np.ndarray:
    """Bright and very short: a bond breaking, a strand cut."""
    n = int(0.07 * RATE)
    return (_lowpass(_noise(n, 3), 7000) * 2.2 + 0.6 * _tone(3100, n)) \
        * _env(n, attack=0.001, decay=0.1, power=7.0)


def _rise() -> np.ndarray:
    """A short upward sweep: a build into a reveal."""
    n = int(0.55 * RATE)
    t = np.linspace(0, 1, n, endpoint=False)
    glide = 220 * (1 + 2.4 * t ** 1.8)
    # swell in, then taper: without the tail it stops at full amplitude and clicks
    shape = (t ** 1.3) * np.clip((1 - t) / 0.18, 0, 1)
    return _tone(glide, n) * shape


EFFECTS = {
    "tick": _tick,      # a label or chip appears
    "pop": _pop,        # something lands in place
    "whoosh": _whoosh,  # something travels across frame
    "chime": _chime,    # a reveal; at most two or three an episode
    "thud": _thud,      # an impact
    "snap": _snap,      # a bond breaks, a strand is cut
    "rise": _rise,      # a build into a reveal
}


def render(name: str, gain: float = 1.0) -> np.ndarray:
    if name not in EFFECTS:
        raise KeyError(f"no sound effect {name!r} (have: {', '.join(sorted(EFFECTS))})")
    x = np.asarray(EFFECTS[name](), dtype=float)
    peak = float(np.max(np.abs(x))) or 1.0
    return x / peak * PEAK * float(gain)


def path_for(name: str, cache_dir: Path, gain: float = 1.0) -> Path:
    """Write the effect to the cache if it is not there, and return its path."""
    key = hashlib.sha1(f"{name}:{gain}:{PEAK}:{RATE}".encode()).hexdigest()[:12]
    out = Path(cache_dir) / "sfx" / f"{name}-{key}.wav"
    if out.exists():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    samples = np.clip(render(name, gain), -1.0, 1.0)
    pcm = (samples * 32767).astype("<i2")
    tmp = out.with_suffix(".part")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.tobytes())
    tmp.replace(out)
    return out


__all__ = ["EFFECTS", "render", "path_for", "RATE", "PEAK"]
