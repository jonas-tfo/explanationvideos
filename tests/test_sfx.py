"""Sound effects: quiet, clean at the edges, and in the right register."""
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from explainer import sfx


def centroid(x: np.ndarray) -> float:
    mag = np.abs(np.fft.rfft(x))
    freqs = np.fft.rfftfreq(len(x), 1 / sfx.RATE)
    return float((mag * freqs).sum() / mag.sum())


@pytest.mark.parametrize("name", sorted(sfx.EFFECTS))
def test_every_effect_is_quiet_and_short(name):
    """A cue that makes someone reach for the volume has already failed."""
    x = sfx.render(name)
    assert np.max(np.abs(x)) == pytest.approx(sfx.PEAK, abs=1e-6)
    assert 0.02 < len(x) / sfx.RATE < 1.0, "a cue, not a passage"


@pytest.mark.parametrize("name", sorted(sfx.EFFECTS))
def test_no_effect_starts_or_ends_on_a_step(name):
    """Regression: `rise` stopped at full amplitude, which is an audible click."""
    x = sfx.render(name)
    assert abs(x[0]) < 1e-3
    assert abs(x[-1]) < 2e-3, "ends abruptly; it will click"


@pytest.mark.parametrize("name", sorted(sfx.EFFECTS))
def test_no_effect_clips_or_drifts(name):
    x = sfx.render(name)
    assert np.all(np.abs(x) <= 1.0)
    assert abs(float(x.mean())) < 0.01, "DC offset thumps between cues"


def test_each_effect_sits_in_its_own_register():
    """A thud must be low and a snap bright, or they do not read as themselves.

    Regression: a one-pole filter rolls off at 6 dB an octave, so the noise-based
    effects measured brighter than the snap they were meant to sit under.
    """
    c = {n: centroid(sfx.render(n)) for n in sfx.EFFECTS}
    assert c["thud"] < 600, "a thud has to be felt, not heard"
    assert c["whoosh"] < 1800, "air, not hiss"
    assert c["snap"] > 5000, "a break should be bright"
    assert c["thud"] < c["pop"] < c["snap"]


def test_an_effect_is_written_once_and_reused(tmp_path):
    first = sfx.path_for("pop", tmp_path)
    stamp = first.stat().st_mtime_ns
    again = sfx.path_for("pop", tmp_path)
    assert again == first
    assert again.stat().st_mtime_ns == stamp, "regenerated instead of reused"


def test_gain_changes_the_file_not_just_the_name(tmp_path):
    loud = sfx.path_for("pop", tmp_path, gain=1.0)
    soft = sfx.path_for("pop", tmp_path, gain=0.25)
    assert loud != soft
    assert np.max(np.abs(sfx.render("pop", 0.25))) < np.max(np.abs(sfx.render("pop", 1.0)))


def test_the_written_file_is_real_mono_audio(tmp_path):
    with wave.open(str(sfx.path_for("chime", tmp_path))) as w:
        assert w.getnchannels() == 1
        assert w.getsampwidth() == 2
        assert w.getframerate() == sfx.RATE
        assert w.getnframes() > 0


def test_an_unknown_effect_says_what_there_is():
    with pytest.raises(KeyError) as e:
        sfx.render("explosion")
    assert "pop" in str(e.value), "the error should list the vocabulary"
