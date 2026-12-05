"""Mechanical layout checks that run inside the scene while it renders.

This is what makes "iterate until it's good" more than vibes. A model looking at
frames is unreliable and slow; most real defects in generated Manim are geometric
and can be proven from mobject bounding boxes:

  * out_of_frame   — something is partly or wholly outside the camera
  * text_overlap   — two text mobjects sit on top of each other
  * not_contained  — text escapes a shape it was supposed to sit inside
                     (declare with `self.require_inside(label, funnel)`)
  * tiny_text      — rendered too small to read at social sizes
  * static_shot    — nothing on screen changed for a long stretch

Violations are written to `<scene>.audit.json` next to the video and fed back to
the codegen model as concrete, addressable defects.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
from manim import Mobject, Text, config

try:  # Tex is optional (needs LaTeX); treat it as text when present
    from manim import MathTex, Tex
    TEXT_TYPES: tuple[type, ...] = (Text, Tex, MathTex)
except Exception:  # pragma: no cover
    TEXT_TYPES = (Text,)

FRAME_TOLERANCE = 0.05   # scene units of slack at the camera edge
MIN_OVERLAP_AREA = 0.04  # ignore hairline touches
MIN_TEXT_HEIGHT = 0.12   # scene units; ~16px at 1080p (1 unit = 135px)
MAX_STATIC_SECONDS = 7.0   # a frozen frame for longer than this is a pacing defect
MIN_CLIP_FPS = 8.0         # a clip advancing slower than this reads as a stutter

# Only "error" violations block the repair loop. Advisories are reported but do
# not trigger a rewrite: legible-but-small text is a judgement call, and making
# the model chase it causes churn without improving the video.
SEVERITY = {
    "out_of_frame": "error",
    "text_overlap": "error",
    "not_contained": "error",
    "tiny_text": "warn",
    "static_shot": "warn",
    # A clip that jumps back to its first frame is never what anyone wanted, so
    # it blocks. A slow clip might be a deliberate crawl, so it only advises.
    "clip_restart": "error",
    "clip_judder": "warn",
}


@dataclass
class Violation:
    kind: str
    time: float
    detail: str

    @property
    def severity(self) -> str:
        return SEVERITY.get(self.kind, "error")

    @property
    def blocking(self) -> bool:
        return self.severity == "error"

    def __str__(self) -> str:
        return f"[{self.time:6.2f}s] {self.severity}/{self.kind}: {self.detail}"


def _bbox(m: Mobject) -> tuple[float, float, float, float] | None:
    """(left, right, bottom, top), or None when the mobject has no extent."""
    try:
        # Text/VGroup carry no points themselves — their glyphs do, so ask the family.
        if not any(sm.has_points() for sm in m.get_family()):
            return None
        left, right = m.get_left()[0], m.get_right()[0]
        bottom, top = m.get_bottom()[1], m.get_top()[1]
    except Exception:
        return None
    if not all(np.isfinite([left, right, bottom, top])):
        return None
    if right - left <= 0 or top - bottom <= 0:
        return None
    return float(left), float(right), float(bottom), float(top)


def _intersection_area(a, b) -> float:
    dx = min(a[1], b[1]) - max(a[0], b[0])
    dy = min(a[3], b[3]) - max(a[2], b[2])
    return dx * dy if dx > 0 and dy > 0 else 0.0


def _contains(outer, inner) -> bool:
    return (outer[0] <= inner[0] and outer[1] >= inner[1]
            and outer[2] <= inner[2] and outer[3] >= inner[3])


def _label(m: Mobject) -> str:
    if isinstance(m, TEXT_TYPES):
        # Text.text has whitespace stripped for glyph lookup; original_text keeps it.
        raw = (getattr(m, "original_text", None) or getattr(m, "text", None)
               or getattr(m, "tex_string", ""))
        raw = str(raw).strip().replace("\n", " ")
        if raw:
            return f"{type(m).__name__}({raw[:40]!r})"
    return type(m).__name__


def _is_visible(m: Mobject) -> bool:
    """Skip fully transparent mobjects — mid-fade states are not defects."""
    try:
        stroke = float(np.max(m.get_stroke_opacity())) if m.get_stroke_opacity() is not None else 0.0
    except Exception:
        stroke = 1.0
    try:
        fill = float(np.max(m.get_fill_opacity())) if m.get_fill_opacity() is not None else 0.0
    except Exception:
        fill = 1.0
    return max(stroke, fill) > 0.08


class LayoutAuditMixin:
    """Mix into a Scene to audit the frame after every animation."""

    audit_enabled: bool = True

    def setup(self):
        super().setup()
        self.violations: list[Violation] = []
        self._containment: list[tuple[Mobject, Mobject, str]] = []
        self._seen: set[tuple[str, str]] = set()  # dedupe: a defect persists across frames
        self._fingerprint: tuple | None = None
        self._static_since: float = 0.0
        self._clip_seen: dict[int, tuple[int, float]] = {}

    # -- public helpers ----------------------------------------------------
    def require_inside(self, inner: Mobject, outer: Mobject, note: str = ""):
        """Assert `inner` stays within `outer` for the rest of the scene.

        Use for labels inside a funnel/box/circle — the frame check cannot catch
        those, since the text is still comfortably inside the camera.
        """
        self._containment.append((inner, outer, note))

    # -- hooks -------------------------------------------------------------
    def play(self, *args, **kwargs):
        super().play(*args, **kwargs)
        # Credit the animation even if it ended where it began. Manim spells
        # `wait` as `play(Wait(...))`, so a bare wait must not count: that is
        # the dead air this measures.
        try:
            from manim import Wait
            if any(not isinstance(a, Wait) for a in args):
                self._animated = True
        except Exception:
            self._animated = True
        self._audit()

    def wait(self, *args, **kwargs):
        super().wait(*args, **kwargs)
        self._audit()

    # -- the checks --------------------------------------------------------
    def _record(self, kind: str, detail: str):
        key = (kind, detail)
        if key in self._seen:
            return
        self._seen.add(key)
        t = float(getattr(self.renderer, "time", 0.0))
        self.violations.append(Violation(kind, t, detail))

    def _text_mobjects(self) -> list[Mobject]:
        found = []
        for top in self.mobjects:
            if getattr(top, "audit_skip", False):
                continue
            for m in top.get_family():
                if isinstance(m, TEXT_TYPES) and _is_visible(m):
                    found.append(m)
        return found

    def _fingerprint_scene(self) -> tuple:
        """What the viewer can distinguish: every visible box, plus a clip's frame.

        A playing molecule clip keeps one bounding box while its pixels change,
        so its current frame has to be part of the fingerprint or every clip
        would look frozen.
        """
        items = []
        for top in self.mobjects:
            if getattr(top, "audit_skip", False) or not _is_visible(top):
                continue
            box = _bbox(top)
            if box is None:
                continue
            items.append((_label(top), tuple(round(v, 2) for v in box),
                          getattr(top, "current_frame", None)))
        return tuple(sorted(items))

    def _check_pacing(self, now: float):
        """Flag a shot that has not changed in a long time.

        Advisory, never blocking: a long hold under narration is a judgement
        call, but it is the one thing that makes an explainer feel dead, and it
        is as measurable as a bounding box.
        """
        fp = self._fingerprint_scene()
        # Comparing end states alone misses every animation that returns a
        # mobject to where it started — Indicate, Flash, Circumscribe, a wobble.
        # The viewer saw those, so they are not dead air; without this the
        # check reports a shot as frozen while things are visibly happening.
        played, self._animated = getattr(self, "_animated", False), False
        if played or fp != self._fingerprint:
            self._fingerprint = fp
            self._static_since = now
            return
        held = now - self._static_since
        if held >= MAX_STATIC_SECONDS and fp:
            self._record("static_shot",
                         f"nothing changed for {held:.0f}s ending at {now:.1f}s "
                         f"({len(fp)} mobject(s) on screen); split the beat or animate it")
            self._static_since = now  # report once per stretch, then start a new one

    def _check_clips(self, now: float):
        """Catch clips that restart or crawl.

        Geometry cannot see this: a molecule clip occupies the same box whether
        it is turning smoothly, stuttering at three frames a second, or snapping
        back to its first frame every time something fades in next to it. The
        frame index is the only evidence, so check it directly.
        """
        seen = getattr(self, "_clip_seen", None)
        if seen is None:
            seen = self._clip_seen = {}
        for top in self.mobjects:
            frames = getattr(top, "n_frames", None)
            if not frames or frames < 2 or not _is_visible(top):
                continue
            # An animation that has just finished may have restored a copy of
            # the clip, leaving a stale image that the next updater tick will
            # correct before anything is drawn. Settle it first, so the check
            # sees what the viewer will see rather than that intermediate.
            try:
                top.update(0)
            except Exception:
                pass
            current = getattr(top, "current_frame", None)
            if current is None:
                continue
            key = id(top)
            before = seen.get(key)
            slow_runs = getattr(self, "_clip_slow", None)
            if slow_runs is None:
                slow_runs = self._clip_slow = {}
            seen[key] = (current, now)
            if before is None:
                continue
            was, then = before
            elapsed = now - then
            if elapsed <= 1e-6:
                continue
            moved = current - was
            if moved < 0:
                # Going backwards is what a loop does when it comes round, and
                # a turntable run slower than its own frame rate can wrap from
                # anywhere given enough time. So ask what the wrap would have
                # cost: if carrying on forwards to here would have needed a
                # higher frame rate than the clip actually has, it did not wrap
                # — something put it back.
                natural = float(getattr(top, "fps", 24) or 24)
                forward = (frames - was) + current
                if forward / elapsed > natural * 1.5:
                    self._record("clip_restart",
                                 f"{_label(top)} jumped back from frame {was} to {current} "
                                 f"at {now:.1f}s; something restored a copy of it, so the "
                                 f"motion starts over")
            elif moved > 0:  # noqa: PLR5501
                fps = moved / elapsed
                slow = fps < MIN_CLIP_FPS and elapsed >= 2.0
                # A clip that turns and is then deliberately stopped averages
                # out to a crawl over the window that spans both, so require
                # the stutter to persist before believing it.
                runs = slow_runs.get(key, 0) + 1 if slow else 0
                slow_runs[key] = runs
                if runs >= 2:
                    self._record("clip_judder",
                                 f"{_label(top)} advanced {moved} frame(s) in {elapsed:.1f}s "
                                 f"({fps:.1f} fps) ending at {now:.1f}s; play it at its own "
                                 f"rate and loop it, do not stretch one pass over the beat")

    def _audit(self):
        if not self.audit_enabled:
            return
        now_t = float(getattr(self.renderer, "time", 0.0))
        self._check_pacing(now_t)
        self._check_clips(now_t)
        half_w = config.frame_width / 2 + FRAME_TOLERANCE
        half_h = config.frame_height / 2 + FRAME_TOLERANCE

        for top in self.mobjects:
            if getattr(top, "audit_skip", False) or not _is_visible(top):
                continue
            box = _bbox(top)
            if box is None:
                continue
            left, right, bottom, top_y = box
            if left < -half_w or right > half_w or bottom < -half_h or top_y > half_h:
                self._record(
                    "out_of_frame",
                    f"{_label(top)} spans x[{left:.2f},{right:.2f}] y[{bottom:.2f},{top_y:.2f}] "
                    f"but the camera is x[{-half_w:.2f},{half_w:.2f}] y[{-half_h:.2f},{half_h:.2f}]",
                )

        texts = self._text_mobjects()
        for i, a in enumerate(texts):
            box_a = _bbox(a)
            if box_a is None:
                continue
            if (box_a[3] - box_a[2]) < MIN_TEXT_HEIGHT:
                self._record("tiny_text", f"{_label(a)} is only {box_a[3] - box_a[2]:.2f} units tall")
            for b in texts[i + 1:]:
                box_b = _bbox(b)
                if box_b is None:
                    continue
                if _contains(box_a, box_b) or _contains(box_b, box_a):
                    continue
                if _intersection_area(box_a, box_b) > MIN_OVERLAP_AREA:
                    self._record("text_overlap", f"{_label(a)} overlaps {_label(b)}")

        for inner, outer, note in self._containment:
            bi, bo = _bbox(inner), _bbox(outer)
            if bi is None or bo is None:
                continue
            if not _is_visible(inner) or not _is_visible(outer):
                continue
            if not _contains(bo, bi):
                suffix = f" ({note})" if note else ""
                self._record(
                    "not_contained",
                    f"{_label(inner)} escapes {_label(outer)}{suffix}: "
                    f"inner x[{bi[0]:.2f},{bi[1]:.2f}] vs outer x[{bo[0]:.2f},{bo[1]:.2f}]",
                )

    # -- output ------------------------------------------------------------
    def write_audit(self, path: Path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps([asdict(v) for v in self.violations], indent=2))


def load_audit(path: Path) -> list[Violation]:
    data = json.loads(Path(path).read_text())
    return [Violation(**d) for d in data]
