"""Geometry checks for the layout auditor."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from explainer.audit import _contains, _intersection_area


def test_intersection_area():
    assert _intersection_area((0, 2, 0, 2), (1, 3, 1, 3)) == 1.0
    assert _intersection_area((0, 1, 0, 1), (2, 3, 2, 3)) == 0.0
    assert _intersection_area((0, 1, 0, 1), (1, 2, 0, 1)) == 0.0  # touching, not overlapping


def test_contains():
    assert _contains((0, 10, 0, 10), (1, 2, 1, 2))
    assert not _contains((0, 1, 0, 1), (0, 2, 0, 1))
