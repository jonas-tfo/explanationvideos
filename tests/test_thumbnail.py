"""Thumbnail templates: geometry only, no rendering."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pytest

from explainer.thumbnail import SAFE_W, BADGE_FREE_H, TEMPLATES, ThumbSpec, variants


@pytest.mark.parametrize("name", sorted(TEMPLATES))
def test_every_template_fits_the_safe_area(name):
    spec = ThumbSpec(headline="Teaching Cells To Build Their Own Medicine",
                     kicker="molecular biology", number="1961")
    group = TEMPLATES[name](spec)
    assert group.width <= SAFE_W + 1e-6, f"{name} too wide: {group.width}"
    assert group.height <= BADGE_FREE_H + 1e-6, f"{name} too tall: {group.height}"


@pytest.mark.parametrize("name", sorted(TEMPLATES))
def test_templates_survive_a_one_word_headline(name):
    group = TEMPLATES[name](ThumbSpec(headline="Proteins", number="1961"))
    assert group.width > 0 and group.height > 0


def test_variants_differ_in_template_and_headline():
    out = variants(["One", "Two", "Three"], "kick", "#f28c28", "#0f1117", number="1961")
    assert len(out) == len(TEMPLATES)
    assert len({n for n, _ in out}) == len(TEMPLATES)      # every template used
    assert len({s.headline for _, s in out}) > 1           # headlines vary


def test_number_template_skipped_without_a_number():
    names = {n for n, _ in variants(["One"], "k", "#fff", "#000")}
    assert "number" not in names


def test_number_template_falls_back_when_empty():
    group = TEMPLATES["number"](ThumbSpec(headline="No Number Here"))
    assert group.width > 0   # falls back to stacked rather than raising
