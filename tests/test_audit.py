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


def test_static_shot_is_flagged_as_an_advisory():
    """A frozen frame is a pacing defect, and it is measurable."""
    from manim import Square

    from explainer.audit import MAX_STATIC_SECONDS, LayoutAuditMixin

    class FakeScene(LayoutAuditMixin):
        def __init__(self):
            self.mobjects = [Square(side_length=2)]
            self.violations = []
            self._containment = []
            self._seen = set()
            self._fingerprint = None
            self._static_since = 0.0
            self.renderer = type("R", (), {"time": 0.0})()

    scene = FakeScene()
    scene._audit()
    scene.renderer.time = MAX_STATIC_SECONDS - 1
    scene._audit()
    assert not scene.violations, "a short hold is fine"

    scene.renderer.time = MAX_STATIC_SECONDS + 1
    scene._audit()
    assert [v.kind for v in scene.violations] == ["static_shot"]
    assert not scene.violations[0].blocking, "pacing is advice, not a blocker"

    # moving something resets the clock
    scene.violations.clear()
    scene._seen.clear()
    scene.mobjects[0].shift([1, 0, 0])
    scene.renderer.time += 1
    scene._audit()
    scene.renderer.time += MAX_STATIC_SECONDS - 1
    scene._audit()
    assert not scene.violations


def test_a_playing_clip_does_not_look_static():
    """A molecule clip's box never moves while its pixels change."""
    from manim import Square

    from explainer.audit import MAX_STATIC_SECONDS, LayoutAuditMixin

    class FakeClip(Square):
        current_frame = 0

    class FakeScene(LayoutAuditMixin):
        def __init__(self, mob):
            self.mobjects = [mob]
            self.violations = []
            self._containment = []
            self._seen = set()
            self._fingerprint = None
            self._static_since = 0.0
            self.renderer = type("R", (), {"time": 0.0})()

    clip = FakeClip(side_length=2)
    scene = FakeScene(clip)
    for i in range(1, 8):
        clip.current_frame = i
        scene.renderer.time = i * (MAX_STATIC_SECONDS / 3)
        scene._audit()
    assert not scene.violations



class FakeClip:
    """Stands in for a MoleculeClip: a box that also carries a frame index."""

    def __init__(self, frames=96, current=0):
        self.n_frames = frames
        self.current_frame = current
        self.audit_skip = False


def _clip_scene(monkeypatch, clip):
    import explainer.audit as audit

    monkeypatch.setattr(audit, "_is_visible", lambda m: True)
    monkeypatch.setattr(audit, "_label", lambda m: "MoleculeClip")

    class FakeScene(audit.LayoutAuditMixin):
        def __init__(self):
            self.mobjects = [clip]
            self.violations = []
            self._containment = []
            self._seen = set()
            self._fingerprint = None
            self._static_since = 0.0
            self.renderer = type("R", (), {"time": 0.0})()

    return FakeScene()


def test_a_clip_that_restarts_is_an_error(monkeypatch):
    """The bug that shipped: a Transform restores a copy and motion starts over."""
    from explainer.audit import SEVERITY

    clip = FakeClip(frames=96, current=40)
    scene = _clip_scene(monkeypatch, clip)
    scene._check_clips(0.0)
    clip.current_frame = 0                       # snapped back to the first frame
    scene._check_clips(0.6)

    assert [v.kind for v in scene.violations] == ["clip_restart"]
    assert SEVERITY["clip_restart"] == "error", "a restart is never intentional"
    assert scene.violations[0].blocking


def test_a_seamless_loop_coming_round_is_not_a_restart(monkeypatch):
    clip = FakeClip(frames=96, current=92)
    scene = _clip_scene(monkeypatch, clip)
    scene._check_clips(0.0)
    clip.current_frame = 3                       # wrapped past the end, as a loop does
    scene._check_clips(0.2)

    assert scene.violations == []


def test_a_clip_stretched_over_a_beat_is_flagged_as_judder(monkeypatch):
    """67 frames across 22 seconds is three a second, which reads as a stutter."""
    clip = FakeClip(frames=192, current=0)
    scene = _clip_scene(monkeypatch, clip)
    scene._check_clips(0.0)
    clip.current_frame = 67
    scene._check_clips(22.0)
    clip.current_frame = 134                     # still crawling in the next window
    scene._check_clips(44.0)

    assert [v.kind for v in scene.violations] == ["clip_judder"]
    assert not scene.violations[0].blocking, "a slow crawl may be deliberate"


def test_a_clip_playing_at_its_own_rate_is_fine(monkeypatch):
    clip = FakeClip(frames=192, current=0)
    scene = _clip_scene(monkeypatch, clip)
    scene._check_clips(0.0)
    clip.current_frame = 192                     # 24fps
    scene._check_clips(8.0)

    assert scene.violations == []


def test_a_deliberately_held_clip_is_left_to_the_pacing_check(monkeypatch):
    """Frozen is static_shot's business; judder is only for something moving."""
    clip = FakeClip(frames=192, current=50)
    scene = _clip_scene(monkeypatch, clip)
    scene._check_clips(0.0)
    scene._check_clips(10.0)                     # unchanged

    assert scene.violations == []


def test_a_slow_turntable_wrapping_is_not_mistaken_for_a_reset(monkeypatch):
    """The false positive that made this check hard to get right.

    A clip driven slower than its own frame rate reaches its end and comes
    round again quickly from a high frame number. That is a loop, not a reset.
    """
    clip = FakeClip(frames=96, current=95)
    clip.fps = 24
    clip.duration = 4.0
    scene = _clip_scene(monkeypatch, clip)
    scene._check_clips(0.0)
    clip.current_frame = 23               # wrapped: 24 frames forward in 2.7s
    scene._check_clips(2.7)

    assert scene.violations == []


def test_a_jump_back_too_large_to_be_a_wrap_is_a_reset(monkeypatch):
    """Wrapping here would need far more frames per second than the clip has."""
    clip = FakeClip(frames=192, current=60)
    clip.fps = 24
    clip.duration = 8.0
    scene = _clip_scene(monkeypatch, clip)
    scene._check_clips(0.0)
    clip.current_frame = 4                # would need 136 frames in 0.5s to wrap
    scene._check_clips(0.5)

    assert [v.kind for v in scene.violations] == ["clip_restart"]


def test_a_clip_that_turns_then_stops_is_not_called_juddery(monkeypatch):
    """Averaging across a deliberate stop_turning() looked like a crawl."""
    clip = FakeClip(frames=120, current=0)
    clip.fps = 24
    scene = _clip_scene(monkeypatch, clip)
    scene._check_clips(0.0)
    clip.current_frame = 13          # turned briefly, then anchored on purpose
    scene._check_clips(9.1)
    scene._check_clips(18.0)         # held still from here on

    assert scene.violations == []


def test_an_animation_that_ends_where_it_began_is_not_dead_air():
    """Indicate, Flash and Circumscribe leave no trace in the end state.

    Regression: the pacing check compared fingerprints at sample points only,
    so a shot led by Indicate steps was reported frozen while the viewer was
    watching things move.
    """
    from manim import Square

    from explainer.audit import MAX_STATIC_SECONDS, LayoutAuditMixin

    class FakeScene(LayoutAuditMixin):
        def __init__(self):
            self.mobjects = [Square(side_length=2)]
            self.violations = []
            self._containment = []
            self._seen = set()
            self._fingerprint = None
            self._static_since = 0.0
            self.renderer = type("R", (), {"time": 0.0})()

    scene = FakeScene()
    scene._audit()
    # something was played, and it finished in exactly its starting state
    scene.renderer.time = MAX_STATIC_SECONDS - 1
    scene._animated = True
    scene._audit()
    scene.renderer.time = MAX_STATIC_SECONDS + 1
    scene._audit()
    assert scene.violations == [], "the Indicate should have reset the clock"

    # but with nothing played at all, it is still dead air
    scene.renderer.time += MAX_STATIC_SECONDS + 1
    scene._audit()
    assert [v.kind for v in scene.violations] == ["static_shot"]
