"""The music bed: quiet under the voice, a little fuller in the gaps, never loud."""

from __future__ import annotations

import numpy as np

from explainer import music
from explainer.channel import Channel

SR = music.SR


def _db(x):
    return 20 * np.log10(np.sqrt((x ** 2).mean()) + 1e-12)


def test_bed_sits_at_level_under_speech_and_rises_in_gaps():
    x = music.generate(40, [(1, 18), (22, 34)], "seed", level=-40, duck=6)
    assert x.shape == (40 * SR, 2)
    under = _db(x[5 * SR:15 * SR])
    gap = _db(x[int(19.2 * SR):int(20.8 * SR)])
    assert -43 < under < -37
    assert 3 < gap - under < 9
    assert np.abs(x).max() <= 0.5


def test_bed_fades_in_and_out():
    x = music.generate(20, [], "seed")
    assert np.abs(x[: SR // 10]).max() < 1e-3
    assert np.abs(x[-SR // 10:]).max() < 1e-3


def test_same_episode_same_music_different_episode_different_music():
    a = music.generate(10, [], "episode one")
    assert np.array_equal(a, music.generate(10, [], "episode one"))
    assert not np.array_equal(a, music.generate(10, [], "a different hook"))


def test_bed_is_cached_and_can_be_switched_off(tmp_path):
    first = music.bed_for(6, [(0.5, 4)], "s", tmp_path)
    mtime = first.stat().st_mtime_ns
    again = music.bed_for(6, [(0.5, 4)], "s", tmp_path)
    assert again == first and again.stat().st_mtime_ns == mtime
    assert music.bed_for(6, [], "s", tmp_path, source="") is None
    assert music.bed_for(6, [], "s", tmp_path, source="none") is None


def test_a_users_own_track_is_looped_to_length_and_levelled(tmp_path):
    t = np.arange(SR * 2) / SR
    tone = np.stack([np.sin(2 * np.pi * 220 * t)] * 2, axis=1) * 0.8
    track = music.write_wav(tone, tmp_path / "mine.wav")
    x = music.from_track(track, 20, [(0, 20)], level=-40)
    assert len(x) == 20 * SR
    assert -43 < _db(x[6 * SR:12 * SR]) < -37


def test_channel_defaults_to_a_quiet_generated_bed():
    ch = Channel()
    assert ch.music == "generated"
    assert ch.music_level <= -35
