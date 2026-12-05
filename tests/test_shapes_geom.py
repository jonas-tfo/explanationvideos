"""The modelled organelle's geometry, checked without Blender.

A crista is a fold of the inner membrane. Every version of this shape that
looked wrong looked wrong for the same reason — the folds escaped the membrane
they are folds of — and none of it was reachable from a test until the maths
moved out of the Blender script. These are the invariants a reader would check
by eye, written down so nobody has to.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "explainer" / "blender"))

import shapes_geom as geom  # noqa: E402

RX, RY, RZ = geom.MITO_RADII
IRX, IRY, IRZ = (r * s for r, s in zip(geom.MITO_RADII, geom.MITO_INNER))


def ellipsoid(p, rx, ry, rz):
    """<1 inside, 1 on the surface, >1 outside."""
    x, y, z = p
    return (x / rx) ** 2 + (y / ry) ** 2 + (z / rz) ** 2


@pytest.fixture(scope="module")
def sheets():
    return geom.mitochondrion_cristae()


def test_no_fold_escapes_the_membrane_it_is_a_fold_of(sheets):
    """Regression, twice over: cristae poking through the inner membrane
    rendered the organelle as a row of fingers standing proud of the body."""
    worst = max(ellipsoid(v, IRX, IRY, IRZ) for rows in sheets for row in rows for v in row)
    assert worst <= 1.0, f"a crista vertex sits outside the inner membrane ({worst:.3f})"


def test_the_folds_are_well_inside_the_outer_membrane(sheets):
    """The intermembrane space has to read as a gap, not a seam."""
    worst = max(ellipsoid(v, RX, RY, RZ) for rows in sheets for row in rows for v in row)
    assert worst < 0.85, f"cristae crowd the outer membrane ({worst:.3f})"


def test_folds_alternate_sides_and_reach_past_the_middle(sheets):
    """Interdigitation is what makes a section read as a mitochondrion rather
    than as a comb."""
    tips = []
    for rows in sheets:
        mid = [v[2] for v in rows[len(rows) // 2]]          # the tip row
        tips.append(sum(mid) / len(mid))
    signs = [t > 0 for t in tips]
    assert all(a != b for a, b in zip(signs, signs[1:])), "folds do not alternate"
    # each one starts at a wall and crosses the midplane
    assert all(abs(t) > 0.01 for t in tips), "a fold has no reach at all"
    assert min(t for t in tips if t > 0) < 0.25 * IRZ, "folds stop short of the middle"


def test_every_sheet_is_a_closed_hairpin_with_real_surface(sheets):
    assert len(sheets) >= 7, "too few cristae to read as a folded membrane"
    for rows in sheets:
        assert len(rows) >= 20 and len({len(r) for r in rows}) == 1
        # a sheet with no width is invisible edge-on, which is how plates failed
        span = max(v[1] for v in rows[0]) - min(v[1] for v in rows[0])
        assert span > 0.3 * IRY, f"sheet is only {span:.3f} wide"


def test_the_membranes_nest(sheets):
    """outer ⊃ inner ⊃ matrix, with daylight between each pair."""
    inner = [r * s for r, s in zip(geom.MITO_RADII, geom.MITO_INNER)]
    matrix = [r * s for r, s in zip(geom.MITO_RADII, geom.MITO_MATRIX)]
    for i, (o, n, m) in enumerate(zip(geom.MITO_RADII, inner, matrix)):
        assert o > n > m, f"axis {i} does not nest: {o} {n} {m}"
        assert (o - n) / o > 0.05, f"axis {i}: intermembrane space too thin to see"
