"""Unit tests that need neither a GPU, a render, nor a model."""
import sys, struct, wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from explainer import tts
from explainer.llm import extract_json, extract_python


def _wav(n_frames=1200, rate=24000, placeholder=True):
    data = b"\x00\x01" * n_frames
    riff = 0xFFFFFFFF if placeholder else 36 + len(data)
    size = 0xFFFFFFFF if placeholder else len(data)
    return (b"RIFF" + struct.pack("<I", riff) + b"WAVEfmt " + struct.pack("<I", 16)
            + struct.pack("<HHIIHH", 1, 1, rate, rate * 2, 2, 16)
            + b"data" + struct.pack("<I", size) + data)


def test_repair_wav_fixes_placeholder_sizes(tmp_path):
    fixed = tts.repair_wav(_wav())
    assert fixed[4:8] != b"\xff\xff\xff\xff"
    p = tmp_path / "a.wav"; p.write_bytes(fixed)
    with wave.open(str(p)) as w:
        assert w.getnframes() == 1200
    assert abs(tts.duration(p) - 0.05) < 1e-6


def test_repair_wav_leaves_valid_file_alone():
    good = _wav(placeholder=False)
    assert tts.repair_wav(good) == good


def test_duration_survives_unrepaired_placeholder(tmp_path):
    p = tmp_path / "b.wav"; p.write_bytes(_wav())
    assert 0.0 < tts.duration(p) < 1.0  # not 89,478 seconds


def test_cache_path_is_stable_and_keyed(tmp_path):
    a = tts.cache_path("hi", "Hugh", "phonon", tmp_path)
    assert a == tts.cache_path("hi", "Hugh", "phonon", tmp_path)
    assert a != tts.cache_path("hi", "Delia", "phonon", tmp_path)
    assert a != tts.cache_path("ho", "Hugh", "phonon", tmp_path)


def test_extract_json_tolerates_fences_and_chatter():
    assert extract_json('Sure!\n```json\n{"a": 1}\n```\n') == {"a": 1}
    assert extract_json('{"a": [1,2]}') == {"a": [1, 2]}


def test_extract_python_picks_longest_block():
    text = "```python\nx=1\n```\nand\n```python\nfrom manim import *\nclass A: pass\n```"
    assert "class A" in extract_python(text)
