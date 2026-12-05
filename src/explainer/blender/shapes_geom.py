"""Pure geometry for the modelled shapes — no bpy, so it can be tested.

`render_molecule.py` only runs inside Blender, which means the maths that
decides where a vertex goes was unreachable from the test suite, and the
mitochondrion shipped twice with its cristae poking through the membrane they
are supposed to be folds of. Anything here is plain Python and plain numbers:
the Blender side turns the vertices into a mesh and does nothing else to them.
"""

from __future__ import annotations

import math

# Proportions of the organelle, as multiples of the outer membrane's radii.
# A mitochondrion is a capsule about twice as long as it is wide, with the
# inner membrane close enough to the outer one that the gap between them —
# the intermembrane space — reads as a gap rather than a second body.
MITO_RADII = (1.55, 0.80, 0.80)
MITO_INNER = (0.88, 0.84, 0.84)
MITO_MATRIX = (0.80, 0.74, 0.74)


def mitochondrion_cristae(folds: int = 9, limb: float = 0.045, cols: int = 9
                          ) -> list[list[list[tuple[float, float, float]]]]:
    """The cristae, as one grid of vertices per fold.

    A crista is a fold of the inner membrane, so it has to be a sheet. Each is
    a hairpin in the long-axis plane — in from the wall, round the tip, back
    out — swept sideways into a ribbon: seen from the side you get the folded
    line of a thin section, and from any other angle it still has real surface.
    Flat plates look like floating leaves, and tubes look like hoops.

    Every vertex is placed as a *fraction* of the inner membrane's local
    half-height rather than scaled by a flat taper, which is the only way a
    fold is guaranteed to stay inside the membrane at the edges of its sweep.
    Getting that wrong rendered the organelle as a row of fingers.
    """
    rx, ry, rz = MITO_RADII
    irx, iry, irz = (r * s for r, s in zip(MITO_RADII, MITO_INNER))
    limb_f = limb / irz

    def ceiling(px: float, py: float) -> float:
        """Half-height of the inner membrane over (px, py); 0 outside it."""
        s = 1.0 - (px / irx) ** 2 - (py / iry) ** 2
        return irz * math.sqrt(s) if s > 0 else 0.0

    sheets = []
    for k in range(folds):
        x0 = ((k + 0.5) / folds * 2 - 1) * irx * 0.78
        side = 1 if k % 2 == 0 else -1
        # The hairpin, in fractions of the local ceiling. It stops short of the
        # far wall, so folds interleave from alternating sides as in a section.
        wall_f, tip_f = side * 0.95, -side * 0.28
        path = []
        for i in range(9):                                   # in from the wall
            path.append((x0 - limb, wall_f + (tip_f - wall_f) * (i / 8)))
        for i in range(1, 10):                               # round the tip
            a = math.pi * i / 10
            path.append((x0 - limb * math.cos(a), tip_f - side * limb_f * math.sin(a)))
        for i in range(9):                                   # and back out
            path.append((x0 + limb, tip_f + (wall_f - tip_f) * (i / 8)))

        half = iry * 0.82 * math.sqrt(max(0.0, 1.0 - (x0 / irx) ** 2))
        rows = []
        for px, pz in path:
            row = []
            for j in range(cols):
                py = half * (j / (cols - 1) * 2 - 1)         # -1 .. 1 across
                row.append((px, py, pz * ceiling(px, py)))
            rows.append(row)
        sheets.append(rows)
    return sheets
