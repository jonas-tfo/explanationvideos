"""Thumbnail templates: geometry only, no rendering."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pytest

from explainer.thumbnail import (
    BADGE_FREE_H,
    FRAME_H,
    FRAME_W,
    FULL_BLEED,
    SAFE_W,
    TEMPLATES,
    ThumbSpec,
    variants,
)


@pytest.fixture(scope="module")
def hero(tmp_path_factory):
    """A real PNG: the hero templates load an image, so a stub path will not do."""
    from PIL import Image

    path = tmp_path_factory.mktemp("hero") / "frame.png"
    Image.new("RGBA", (400, 400), (200, 120, 60, 255)).save(path)
    return str(path)


@pytest.mark.parametrize("name", sorted(TEMPLATES))
def test_every_template_fits_the_safe_area(name, hero):
    spec = ThumbSpec(headline="Teaching Cells To Build Their Own Medicine",
                     kicker="molecular biology", number="1961", hero=hero)
    group = TEMPLATES[name](spec)
    wide, tall = ((FRAME_W, FRAME_H) if name in FULL_BLEED else (SAFE_W, BADGE_FREE_H))
    assert group.width <= wide + 1e-6, f"{name} too wide: {group.width}"
    assert group.height <= tall + 1e-6, f"{name} too tall: {group.height}"


@pytest.mark.parametrize("name", sorted(FULL_BLEED))
def test_full_bleed_art_may_reach_the_edge_but_its_text_may_not(name, hero):
    """The exemption is for the background only. YouTube paints a duration
    badge and a progress bar along the bottom, and a headline under them is
    lost whatever the template intended."""
    group = TEMPLATES[name](ThumbSpec(headline="Teaching Cells To Build Their Own",
                                      kicker="molecular biology", hero=hero))
    band = group[-1]                       # the lower-third: plate, then headline
    text = band[-1]
    assert text.get_bottom()[1] >= -BADGE_FREE_H / 2, (
        f"{name} headline reaches {text.get_bottom()[1]:.2f}, into the badge strip")
    assert text.width <= SAFE_W + 1e-6, f"{name} headline too wide: {text.width}"


@pytest.mark.parametrize("name", sorted(TEMPLATES))
def test_templates_survive_a_one_word_headline(name, hero):
    group = TEMPLATES[name](ThumbSpec(headline="Proteins", number="1961", hero=hero))
    assert group.width > 0 and group.height > 0


def test_variants_differ_in_template_and_headline(hero):
    out = variants(["One", "Two", "Three"], "kick", "#f28c28", "#0f1117",
                   number="1961", hero=hero)
    assert len(out) == len(TEMPLATES)
    assert len({n for n, _ in out}) == len(TEMPLATES)      # every template used
    assert len({s.headline for _, s in out}) > 1           # headlines vary


def test_number_template_skipped_without_a_number():
    names = {n for n, _ in variants(["One"], "k", "#fff", "#000")}
    assert "number" not in names


def test_number_template_falls_back_when_empty():
    group = TEMPLATES["number"](ThumbSpec(headline="No Number Here"))
    assert group.width > 0   # falls back to stacked rather than raising


def test_hero_templates_are_dropped_when_the_episode_has_no_rendered_frame():
    """A hero template with no image renders a broken candidate, so it must
    not be offered at all."""
    from explainer.thumbnail import NEEDS_HERO, variants

    names = {n for n, _ in variants(["A Headline"], "Kicker", "#f28c28", "#0f1117")}
    assert not (names & NEEDS_HERO), f"offered {names & NEEDS_HERO} with no hero"
    assert names, "every template was dropped"


def test_hero_templates_appear_once_there_is_a_frame(tmp_path):
    from explainer.thumbnail import NEEDS_HERO, variants

    img = tmp_path / "frame.png"
    img.write_bytes(b"not really a png, but it exists")
    names = {n for n, _ in variants(["A Headline"], "Kicker", "#f28c28", "#0f1117",
                                    hero=str(img))}
    assert NEEDS_HERO <= names, f"hero templates missing: {NEEDS_HERO - names}"


def test_pick_hero_takes_the_biggest_render_and_not_its_first_frame(tmp_path):
    """Biggest area picks a hero structure over an icon; the middle frame
    avoids the flattest view, which is often where a turntable starts."""
    import json

    from explainer.thumbnail import pick_hero

    assets = tmp_path / "assets"
    for name, n in (("icon", 1), ("hero", 5)):
        (assets / name).mkdir(parents=True)
        for i in range(1, n + 1):
            (assets / name / f"frame_{i:04d}.png").write_bytes(b"x")
    manifest = assets / "manifest.json"
    manifest.write_text(json.dumps({"assets": {
        "icon": {"width": 200, "height": 200, "frames": ["icon/frame_0001.png"]},
        "hero": {"width": 1100, "height": 1100,
                 "frames": [f"hero/frame_{i:04d}.png" for i in range(1, 6)]},
    }}))
    assert pick_hero(manifest).endswith("hero/frame_0003.png")


def test_pick_hero_is_quiet_when_there_is_nothing_to_show(tmp_path):
    """A missing or unreadable manifest must cost the image, not the episode."""
    from explainer.thumbnail import pick_hero

    assert pick_hero(tmp_path / "nope.json") == ""
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    assert pick_hero(bad) == ""
    empty = tmp_path / "empty.json"
    empty.write_text('{"assets": {}}')
    assert pick_hero(empty) == ""
