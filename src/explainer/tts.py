"""Local speech synthesis through Ollama (default model: phonon)."""

from __future__ import annotations

import contextlib
import hashlib
import json
import subprocess
import urllib.request
import wave
from pathlib import Path


def repair_wav(data: bytes) -> bytes:
    """Phonon streams WAVs with placeholder (0xFFFFFFFF) RIFF and data sizes.

    Left alone, `wave` reports ~2^31 frames (a 3 s clip measured as 89,478 s) and
    muxers can mis-time the stream. Patch both length fields to the real payload.
    """
    buf = bytearray(data)
    if buf[:4] != b"RIFF" or buf[8:12] != b"WAVE":
        return bytes(buf)
    pos = 12
    while pos + 8 <= len(buf):
        chunk_id = bytes(buf[pos:pos + 4])
        size = int.from_bytes(buf[pos + 4:pos + 8], "little")
        body = pos + 8
        if chunk_id == b"data":
            if size in (0xFFFFFFFF, 0) or body + size > len(buf):
                size = len(buf) - body
                buf[pos + 4:pos + 8] = size.to_bytes(4, "little")
            break
        pos = body + size + (size & 1)
    buf[4:8] = (len(buf) - 8).to_bytes(4, "little")
    return bytes(buf)


def synthesize(text: str, out_path: Path, voice: str = "default", model: str = "phonon",
               host: str = "http://127.0.0.1:11434", timeout: float = 300) -> Path:
    payload = json.dumps({"model": model, "input": text, "voice": voice}).encode()
    req = urllib.request.Request(
        f"{host}/v1/audio/speech", data=payload, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    if data[:4] != b"RIFF":
        raise RuntimeError(f"expected WAV from {model}, got {data[:80]!r}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".part")
    tmp.write_bytes(repair_wav(data))
    tmp.replace(out_path)  # atomic: a half-written file never lands in the cache
    return out_path


def duration(path: Path) -> float:
    with contextlib.closing(wave.open(str(path))) as w:
        frames, rate = w.getnframes(), float(w.getframerate())
        if frames and frames < 2 ** 30:
            return frames / rate
        width = w.getsampwidth() * w.getnchannels()
    return max(path.stat().st_size - 44, 0) / (width * rate)


def cache_path(text: str, voice: str, model: str, cache_dir: Path) -> Path:
    key = hashlib.sha1(f"{model}|{voice}|{text}".encode()).hexdigest()[:16]
    return Path(cache_dir) / f"{key}.wav"


def list_voices(model: str = "phonon") -> list[str]:
    out = subprocess.run(["ollama", "show", model], capture_output=True, text=True).stdout
    voices, in_section = [], False
    for line in out.splitlines():
        if line.strip() == "Voices":
            in_section = True
            continue
        if in_section:
            if line.strip() and not line.startswith("    "):
                break
            if line.strip():
                voices.append(line.strip())
    return voices
