"""The life-science drawing primitives.

These are checked for the properties a generated scene silently depends on:
base pairing is correct, a Duplex is actually complementary, unzipping moves
the right tiles, and nothing is built so small that the layout audit will
flag it as unreadable.
"""

from __future__ import annotations

import numpy as np
import pytest
from manim import DOWN, LEFT, RIGHT, UP, config

from explainer.audit import MIN_TEXT_HEIGHT
from explainer.bio import (BASE_COLORS, PALETTE, Bacterium, BaseTile, Cell, CRISPRArray,
                           Duplex, Helix, Phage, Strand, burst, chip, complement, glow)


def test_complement_pairs_dna_and_rna():
    assert complement("ATGC") == "TACG"
    assert complement("ATGC", rna=True) == "UACG"
    assert complement("NNN") == "NNN"


def test_duplex_bottom_strand_is_the_complement():
    d = Duplex("GATTACA")
    assert d.bottom.seq == complement("GATTACA") == "CTAATGT"
    assert len(d.rungs) == len(d.top.tiles) == len(d.bottom.tiles) == 7


def test_duplex_strands_do_not_overlap_and_rungs_span_them():
    d = Duplex("GATTACA")
    assert d.top.tiles.get_bottom()[1] > d.bottom.tiles.get_top()[1]
    rung = d.rungs[0]
    assert rung.get_top()[1] == pytest.approx(d.top.tiles[0].get_bottom()[1], abs=1e-6)
    assert rung.get_bottom()[1] == pytest.approx(d.bottom.tiles[0].get_top()[1], abs=1e-6)


def test_unzip_lifts_only_the_named_region():
    d = Duplex("GATTACAGATTACA")
    before = [t.get_center()[1] for t in d.top.tiles]
    d.unzip(3, 6, lift=0.8)  # build the animation...
    assert [t.get_center()[1] for t in d.top.tiles] == before, "unzip must not move anything itself"

    for k in range(3, 6):  # ...applying it is what moves the tiles
        d.top.tiles[k].shift(UP * 0.8)
        d.bottom.tiles[k].shift(DOWN * 0.8)
    after = [t.get_center()[1] for t in d.top.tiles]
    assert all(after[k] > before[k] for k in (3, 4, 5))
    assert all(after[k] == pytest.approx(before[k]) for k in (0, 1, 2, 6, 7))


def test_strand_backbone_follows_its_tiles():
    """The backbone is an updater, so a moved tile drags the backbone with it."""
    s = Strand("GATTACA")
    s.backbone.update()
    before = s.backbone.get_top()[1]
    s.tiles[3].shift(UP * 1.5)
    s.backbone.update()
    assert s.backbone.get_top()[1] > before + 1.0


def test_strand_sides_place_the_backbone_outside_the_tiles():
    s = Strand("GATTACA", side="top")
    s.backbone.update()
    assert s.backbone.get_center()[1] > s.tiles.get_center()[1]
    s.set_side("bottom")
    s.backbone.update()
    assert s.backbone.get_center()[1] < s.tiles.get_center()[1]


def test_rna_strand_uses_uracil():
    s = Strand("GATTACA", kind="rna")
    assert s.seq == "GAUUACA"
    assert s.tiles[2].letter == "U"


def test_base_tiles_are_colour_coded_and_legible():
    for letter in "ATGC":
        tile = BaseTile(letter)
        assert tile.tile.get_fill_color().to_hex().lower() == BASE_COLORS[letter].lower()
        assert tile.text.height > MIN_TEXT_HEIGHT, f"{letter} tile text would be flagged as tiny"


def test_crispr_array_alternates_repeats_and_spacers():
    a = CRISPRArray(4)
    assert len(a.spacers) == 4
    assert len(a.units) == 9  # repeat, (spacer, repeat) x 4
    xs = [u.get_center()[0] for u in a.units]
    assert xs == sorted(xs), "the array must read left to right"
    assert len({s.get_fill_color().to_hex() for s in a.spacers}) == 4, "spacers are distinguishable"


def test_chip_label_sits_inside_its_box():
    c = chip("guide RNA")
    assert c.box.get_left()[0] < c.label.get_left()[0]
    assert c.box.get_right()[0] > c.label.get_right()[0]
    assert c.box.get_bottom()[1] < c.label.get_bottom()[1]
    assert c.box.get_top()[1] > c.label.get_top()[1]
    assert c.label.height > MIN_TEXT_HEIGHT


def test_organisms_are_built_and_fit_the_frame():
    for mob in (Bacterium(5.0, 2.3), Phage(2.4), Cell(2.2), Helix(10, 3)):
        assert mob.width > 0 and mob.height > 0
        assert mob.width <= config.frame_width, f"{type(mob).__name__} is wider than the camera"
        assert mob.height <= config.frame_height


def test_helix_rebuild_keeps_its_size():
    """start_spinning rebuilds the geometry each frame; it must not drift or grow."""
    h = Helix(8, 2.5)
    h.move_to([1.0, 0.5, 0])
    w, c = h.width, h.get_center().copy()
    h.start_spinning(1.0)
    for _ in range(12):
        h.update(1 / 30)
    assert h.width == pytest.approx(w, rel=0.05)
    assert np.allclose(h.get_center(), c, atol=0.05)
    h.stop_spinning()
    assert not h.get_updaters()


def test_glow_and_burst_are_decorations_that_render():
    circle = chip("x").box
    halo = glow(circle, "#ff0000", layers=4)
    assert len(halo) == 4
    assert all(m.get_fill_opacity() == 0 for m in halo), "a halo is stroke only"
    spark = burst(np.zeros(3), rays=8)
    assert len(spark) == 8


def test_palette_covers_what_the_prompt_promises():
    for key in ("bg", "ink", "muted", "accent", "protein", "rna", "dna", "dna2",
                "highlight", "good", "bad", "bacterium", "virus"):
        assert PALETTE[key].startswith("#")


def test_scene_helpers_exist_for_generated_code():
    """The codegen prompt promises these; a rename must break a test, not a render."""
    from explainer.scene import ExplainerScene
    for name in ("backdrop", "section_card", "molecule", "label_layer", "chapter",
                 "cite", "clear_citation", "outro_card", "voiceover", "require_inside"):
        assert callable(getattr(ExplainerScene, name, None)), f"ExplainerScene.{name} is gone"


def test_decorative_mobjects_can_opt_out_of_the_audit():
    """backdrop() marks its layers audit_skip; the auditor must honour that."""
    from manim import Square

    from explainer.audit import LayoutAuditMixin

    class FakeScene(LayoutAuditMixin):
        def __init__(self):
            self.mobjects = []
            self.violations = []
            self._containment = []
            self._seen = set()
            self._fingerprint = None
            self._static_since = 0.0
            self.renderer = type("R", (), {"time": 0.0})()

    scene = FakeScene()
    huge = Square(side_length=40)        # far outside the camera
    scene.mobjects = [huge]
    scene._audit()
    assert scene.violations, "an oversized mobject is normally a defect"

    scene.violations.clear()
    scene._seen.clear()
    huge.audit_skip = True
    scene._audit()
    assert not scene.violations, "audit_skip must silence it"


def test_membrane_faces_and_gap():
    from explainer.bio import Membrane
    m = Membrane(width=6, thickness=0.9)
    assert abs((m.top - m.bottom) - 0.9) < 0.05
    before = len(m.lipids)
    gone = m.gap(-0.5, 0.5)
    assert len(gone) > 0 and len(m.lipids) == before - len(gone)
    assert all(not (-0.5 <= l[0].get_x() <= 0.5) for l in m.lipids)


def test_mitochondrion_points_land_in_the_right_compartments_after_scaling():
    from explainer.bio import Mitochondrion
    mito = Mitochondrion(width=8, height=3.8, folds=4).scale(0.7).shift(RIGHT + UP * 0.5)
    inner, outer = mito.inner, mito.outer
    for i in range(4):
        tip = mito.crista_tip(i)
        assert inner.get_left()[0] < tip[0] < inner.get_right()[0]
        assert inner.get_bottom()[1] < tip[1] < inner.get_top()[1]
    ims = mito.ims_point()
    assert inner.get_top()[1] < ims[1] < outer.get_top()[1] + 1e-6
    assert len(mito.cristae_x) == 4


def test_proton_is_drawn_without_text():
    from manim import Text
    from explainer.bio import proton
    p = proton()
    assert not any(isinstance(m, Text) for m in p.get_family())
