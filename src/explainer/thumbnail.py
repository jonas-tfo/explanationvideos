"""Thumbnail generation with Manim.

Produces several distinct candidates per episode so there is something to choose
between, rather than one take-it-or-leave-it image.

Design constraints, which are not the same as the video's:
  * it is judged at ~320x180 in a feed, so the headline is 2-5 words, huge
  * high contrast, one accent colour, no sentence-length text
  * nothing within 0.6 units of the edge (YouTube overlays a duration badge
    bottom-right and a progress bar along the bottom on watched videos)

Templates are real layout code, not generated source, so episode text is passed
as data and never interpolated into a Python file.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from manim import (
    DOWN,
    LEFT,
    ORIGIN,
    RIGHT,
    UP,
    Circle,
    Dot,
    Line,
    Rectangle,
    Scene,
    Text,
    VGroup,
)

SAFE_W = 12.6          # usable width  (frame is 14.22)
SAFE_H = 6.6           # usable height (frame is 8.0)
BADGE_FREE_H = 5.9     # keep the headline above YouTube's duration badge
MUTED = "#9aa0aa"


@dataclass
class ThumbSpec:
    headline: str
    kicker: str = ""
    accent: str = "#f28c28"
    background: str = "#0f1117"
    number: str = ""        # a year or figure, for the number-led template


# --------------------------------------------------------------------------- helpers


def _fit(mobj, width: float, height: float, grow: bool = True):
    """Scale to fill a box without distorting.

    Growing matters as much as shrinking here: a thumbnail is judged at ~320px
    wide, so leftover whitespace is wasted legibility, not elegant restraint.
    """
    if mobj.width <= 0 or mobj.height <= 0:
        return mobj
    factor = min(width / mobj.width, height / mobj.height)
    if factor < 1 or (grow and factor > 1):
        mobj.scale(factor)
    return mobj


def _headline(text: str, accent: str, width: float, height: float, max_chars: int = 18) -> VGroup:
    """Big bold headline, wrapped by words so it never becomes one thin line."""
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if len(trial) > max_chars and cur:
            lines.append(cur)
            cur = w
        else:
            cur = trial
    if cur:
        lines.append(cur)
    group = VGroup(*[Text(l, font_size=96, weight="BOLD", color="#ffffff") for l in lines])
    group.arrange(DOWN, buff=0.22, aligned_edge=LEFT)
    return _fit(group, width, height)


def _motif(accent: str, scale: float = 1.0) -> VGroup:
    """An abstract node cluster. Reads as 'a system' without claiming anything."""
    nodes = VGroup()
    positions = [ORIGIN, UP * 1.1, DOWN * 1.1, LEFT * 1.25 + UP * 0.4, RIGHT * 1.25 + DOWN * 0.4]
    for i, pos in enumerate(positions):
        c = Circle(radius=0.42 if i == 0 else 0.26, color=accent, stroke_width=6)
        c.set_fill(accent, opacity=0.18 if i == 0 else 0.0)
        c.move_to(pos)
        nodes.add(c)
    edges = VGroup(*[
        Line(nodes[0].get_center(), nodes[i].get_center(), color=accent, stroke_width=4,
             stroke_opacity=0.65)
        for i in range(1, len(nodes))
    ])
    return VGroup(edges, nodes).scale(scale)


# --------------------------------------------------------------------------- templates


def t_stacked(spec: ThumbSpec) -> VGroup:
    """Centred headline with a kicker above and an accent rule beneath."""
    head = _headline(spec.headline, spec.accent, SAFE_W * 0.86, 4.0)
    head.move_to(ORIGIN)
    parts = VGroup(head)
    rule = Line(LEFT * (head.width / 2), RIGHT * (head.width / 2), color=spec.accent, stroke_width=10)
    rule.next_to(head, DOWN, buff=0.45)
    parts.add(rule)
    if spec.kicker:
        kick = Text(spec.kicker.upper(), font_size=34, color=spec.accent)
        _fit(kick, SAFE_W * 0.7, 0.5)
        kick.next_to(head, UP, buff=0.5)
        parts.add(kick)
    return _fit(parts.move_to(ORIGIN), SAFE_W, BADGE_FREE_H)


def t_split(spec: ThumbSpec) -> VGroup:
    """Headline left, abstract motif right."""
    head = _headline(spec.headline, spec.accent, SAFE_W * 0.56, 4.4, max_chars=13)
    head.to_edge(LEFT, buff=0.9)
    motif = _motif(spec.accent, scale=1.15).move_to(RIGHT * 4.1)
    group = VGroup(head, motif)
    if spec.kicker:
        kick = Text(spec.kicker.upper(), font_size=30, color=MUTED)
        _fit(kick, SAFE_W * 0.5, 0.45)
        kick.next_to(head, UP, aligned_edge=LEFT, buff=0.45)
        group.add(kick)
    return _fit(group, SAFE_W, BADGE_FREE_H)


def t_number(spec: ThumbSpec) -> VGroup:
    """Number or year leading, headline beneath. Good for a historical angle."""
    if not spec.number:
        return t_stacked(spec)
    num = Text(spec.number, font_size=200, weight="BOLD", color=spec.accent)
    _fit(num, SAFE_W * 0.6, 2.9)
    head = _headline(spec.headline, spec.accent, SAFE_W * 0.8, 2.2, max_chars=22)
    group = VGroup(num, head).arrange(DOWN, buff=0.5)
    return _fit(group.move_to(ORIGIN), SAFE_W, BADGE_FREE_H)


def t_band(spec: ThumbSpec) -> VGroup:
    """Accent band behind the kicker, headline below. Strong at small sizes."""
    head = _headline(spec.headline, spec.accent, SAFE_W * 0.86, 3.6)
    label = spec.kicker or "EXPLAINED"
    kick = Text(label.upper(), font_size=40, weight="BOLD", color=spec.background)
    _fit(kick, SAFE_W * 0.5, 0.55)
    band = Rectangle(width=kick.width + 0.9, height=kick.height + 0.55,
                     stroke_width=0, fill_color=spec.accent, fill_opacity=1.0)
    badge = VGroup(band, kick)
    kick.move_to(band)
    group = VGroup(badge, head).arrange(DOWN, buff=0.6)
    return _fit(group.move_to(ORIGIN), SAFE_W, BADGE_FREE_H)


def t_focus(spec: ThumbSpec) -> VGroup:
    """Headline over a large soft accent disc. Most graphic of the set."""
    disc = Circle(radius=3.1, color=spec.accent, stroke_width=0)
    disc.set_fill(spec.accent, opacity=0.16)
    ring = Circle(radius=3.1, color=spec.accent, stroke_width=7, stroke_opacity=0.9)
    head = _headline(spec.headline, spec.accent, 4.9, 3.7, max_chars=11)
    head.move_to(ORIGIN)
    dots = VGroup(*[
        Dot(radius=0.12, color=spec.accent).move_to(
            Circle(radius=3.55).point_from_proportion(p / 6)) for p in range(6)
    ])
    group = VGroup(disc, ring, dots, head)
    return _fit(group.move_to(ORIGIN), SAFE_W, BADGE_FREE_H)


TEMPLATES = {
    "stacked": t_stacked,
    "split": t_split,
    "number": t_number,
    "band": t_band,
    "focus": t_focus,
}


# --------------------------------------------------------------------------- scenes


def make_scene(template_name: str, spec: ThumbSpec) -> type:
    """Build a one-frame Scene class for a template + spec."""
    builder = TEMPLATES[template_name]

    class _Thumb(Scene):
        def construct(self):
            self.camera.background_color = spec.background
            self.add(builder(spec))

    _Thumb.__name__ = f"Thumb_{template_name}"
    return _Thumb


def variants(headlines: list[str], kicker: str, accent: str, background: str,
             number: str = "") -> list[tuple[str, ThumbSpec]]:
    """Pair templates with headlines so each candidate differs in BOTH."""
    names = list(TEMPLATES)
    if not number:
        names = [n for n in names if n != "number"]
    out = []
    for i, name in enumerate(names):
        head = headlines[i % len(headlines)] if headlines else "Explained"
        out.append((name, ThumbSpec(headline=head, kicker=kicker, accent=accent,
                                    background=background, number=number)))
    return out


def write_spec(path: Path, headlines: list[str], kicker: str, accent: str,
               background: str, number: str = ""):
    Path(path).write_text(json.dumps({
        "headlines": headlines, "kicker": kicker, "accent": accent,
        "background": background, "number": number,
    }, indent=2))


SCENE_STUB = '''"""Generated thumbnail scenes. Rendered one frame each with `manim -s`."""
import json
from pathlib import Path

from explainer.thumbnail import make_scene, variants

_spec = json.loads(Path(__file__).with_name("thumbnails.json").read_text())

for _i, (_name, _s) in enumerate(variants(
        _spec["headlines"], _spec["kicker"], _spec["accent"],
        _spec["background"], _spec.get("number", "")), 1):
    _cls = make_scene(_name, _s)
    # Manim only collects Scene subclasses it believes were defined in this
    # module, so claim them before registering.
    _cls.__name__ = _cls.__qualname__ = f"Thumb{_i:02d}"
    _cls.__module__ = __name__
    globals()[_cls.__name__] = _cls
'''
