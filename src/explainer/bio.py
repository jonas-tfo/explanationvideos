"""A small visual vocabulary for life-science explainers.

Generated scenes kept drawing Cas9 as a star and DNA as two lines. These are
the shapes a biology channel needs over and over, built once, styled
consistently, and sized so they pass the layout audit:

    DNA       Duplex (base-pair ladder with letters), Helix (spinning backbone)
    RNA       Strand(kind="rna")
    genomes   CRISPRArray (repeats + spacers)
    organisms Bacterium, Phage, Cell
    membranes Membrane (lipid bilayer, with gaps for proteins), proton()
    styling   chip(), glow(), burst(), PALETTE, BASE_COLORS

Everything is a plain VGroup subclass, so it composes with Manim normally.
Colours match `explainer.molecules.PALETTE`, so a Blender-rendered protein and
a hand-drawn diagram of it share a colour.
"""

from __future__ import annotations

import math
import random

import numpy as np
from manim import (DOWN, LEFT, ORIGIN, RIGHT, UP, AnimationGroup, Circle, Line,
                   Polygon, RegularPolygon, Rectangle, RoundedRectangle, Text,
                   VGroup, VMobject)

PALETTE = {
    "bg": "#0f1117",
    "panel": "#171b26",
    "ink": "#e8ecf4",
    "muted": "#8a93a6",
    "accent": "#f28c28",
    "protein": "#7aa2f7",
    "rna": "#f7a541",
    "dna": "#4fd1c5",
    "dna2": "#9ae6b4",
    "highlight": "#ff5c8a",
    "good": "#7bd389",
    "bad": "#ff6b6b",
    "bacterium": "#3b8f6e",
    "virus": "#c084fc",
    "proton": "#ffb347",
    "lipid": "#d9c7a7",
    "matrix": "#1b2a3a",
}

BASE_COLORS = {"A": "#ff7a7a", "T": "#ffd166", "U": "#ffd166", "G": "#7bd389", "C": "#6ec1ff",
               "N": "#9aa3b5"}
PAIR = {"A": "T", "T": "A", "G": "C", "C": "G", "U": "A", "N": "N"}
RNA_PAIR = {"A": "U", "T": "A", "G": "C", "C": "G", "U": "A", "N": "N"}


def complement(seq: str, rna: bool = False) -> str:
    table = RNA_PAIR if rna else PAIR
    return "".join(table.get(c, "N") for c in seq.upper())


def thread(start, end, amp: float = 0.14, waves: int = 5, n: int = 64,
           color: str = PALETTE["rna"], width: float = 4.0) -> VMobject:
    """A wavy strand running from `start` to `end`, tapering at both ends.

    Nucleic acid travelling somewhere — a phage genome going down a tail, a
    transcript leaving an array — is a flexible molecule, and a straight line
    reads as a laser rather than DNA. The taper keeps the ends tidy where they
    meet whatever they are entering.
    """
    import numpy as np

    a, b = np.array(start, dtype=float), np.array(end, dtype=float)
    span = b - a
    length = float(np.linalg.norm(span)) or 1.0
    unit = span / length
    perp = np.array([-unit[1], unit[0], 0.0])
    pts = []
    for i in range(n):
        t = i / (n - 1)
        swing = math.sin(waves * math.pi * t) * math.sin(math.pi * t)
        pts.append(a + span * t + perp * amp * swing)
    strand = VMobject()
    strand.set_points_smoothly(pts)
    strand.set_stroke(color, width)
    return strand


def chip(text: str, color: str = PALETTE["accent"], font_size: int = 24,
         text_color: str = PALETTE["bg"], pad: float = 0.16, filled: bool = True) -> VGroup:
    """A rounded label. Filled chips read well on top of busy renders."""
    label = Text(text, font_size=font_size, color=text_color if filled else color, weight="BOLD")
    box = RoundedRectangle(width=label.width + 2 * pad, height=label.height + 1.4 * pad,
                           corner_radius=min(0.18, (label.height + 1.4 * pad) / 2))
    if filled:
        box.set_fill(color, 1).set_stroke(width=0)
    else:
        box.set_fill(PALETTE["bg"], 0.85).set_stroke(color, 2)
    label.move_to(box)
    g = VGroup(box, label)
    g.box, g.label = box, label
    return g


def glow(mob: VMobject, color: str | None = None, layers: int = 6, width: float = 16,
         opacity: float = 0.35) -> VGroup:
    """Soft halo behind a shape: stacked strokes of falling opacity."""
    color = color or mob.get_color()
    halo = VGroup()
    for i in range(layers):
        k = (i + 1) / layers
        c = mob.copy().set_fill(opacity=0).set_stroke(color, width=width * k,
                                                       opacity=opacity * (1 - k) ** 1.5 + 0.02)
        halo.add(c)
    return halo


def burst(point=ORIGIN, color: str = PALETTE["highlight"], rays: int = 10, r0: float = 0.18,
          r1: float = 0.55) -> VGroup:
    """A spark of short rays, for a cut or a binding event."""
    g = VGroup()
    for i in range(rays):
        a = 2 * math.pi * i / rays + 0.2
        d = np.array([math.cos(a), math.sin(a), 0])
        g.add(Line(point + d * r0, point + d * r1, stroke_width=4, color=color))
    return g


# --------------------------------------------------------------------------- nucleic acids


class BaseTile(VGroup):
    def __init__(self, letter: str, size: float = 0.42, show_letter: bool = True,
                 font_size: int = 20, dim: bool = False):
        super().__init__()
        letter = letter.upper()
        color = BASE_COLORS.get(letter, BASE_COLORS["N"])
        self.letter = letter
        self.tile = RoundedRectangle(width=size, height=size * 1.18, corner_radius=size * 0.18)
        self.tile.set_fill(color, 0.35 if dim else 0.95).set_stroke(color, 1.5, opacity=0.9)
        self.add(self.tile)
        if show_letter:
            self.text = Text(letter, font_size=font_size, weight="BOLD",
                             color=PALETTE["bg"] if not dim else color).move_to(self.tile)
            self.add(self.text)


class Strand(VGroup):
    """One strand as a row of base tiles on a backbone. kind: 'dna' or 'rna'.

    The backbone is a smooth curve through the tiles that re-fits itself every
    frame, so moving tiles (unzipping, pairing, bending) drags the sugar-
    phosphate backbone along instead of leaving a straight line behind.
    `side` says which edge of the tiles it runs along: 'top', 'bottom', 'center'.
    """

    def __init__(self, seq: str, kind: str = "dna", spacing: float = 0.5, size: float = 0.42,
                 show_letters: bool = True, font_size: int = 20, backbone_color: str | None = None,
                 side: str = "center"):
        super().__init__()
        seq = seq.upper().replace("T", "U") if kind == "rna" else seq.upper()
        self.seq, self.kind, self.side = seq, kind, side
        self.tiles = VGroup(*[BaseTile(c, size, show_letters, font_size) for c in seq])
        self.tiles.arrange(RIGHT, buff=spacing - size)
        color = backbone_color or (PALETTE["rna"] if kind == "rna" else PALETTE["dna"])
        self.backbone = VMobject().set_stroke(color, 6)
        self.backbone.add_updater(lambda m: self._fit_backbone(m))
        self._fit_backbone(self.backbone)
        self.add(self.backbone, self.tiles)

    def _anchor(self, tile):
        if self.side == "top":
            return tile.get_top() + UP * 0.06
        if self.side == "bottom":
            return tile.get_bottom() + DOWN * 0.06
        return tile.get_center()

    def _fit_backbone(self, m):
        pts = [self._anchor(t) for t in self.tiles]
        if len(pts) == 1:
            pts = [pts[0] + LEFT * 0.2, pts[0] + RIGHT * 0.2]
        step = pts[1] - pts[0]
        ends = [pts[0] - step * 0.35] + pts + [pts[-1] + (pts[-1] - pts[-2]) * 0.35]
        m.set_points_smoothly(ends)
        return m

    def set_side(self, side: str):
        self.side = side
        self._fit_backbone(self.backbone)
        return self

    def __getitem__(self, i):  # strand[3] -> the tile, strand[2:5] -> VGroup of tiles
        if isinstance(i, slice):
            return VGroup(*self.tiles.submobjects[i])
        return self.tiles[i]

    def __len__(self):
        return len(self.tiles)


class Duplex(VGroup):
    """Double-stranded DNA as a ladder: top strand, complementary bottom, rungs.

    `unzip(i, j)` / `zip()` return animations that open and close a region,
    which is how an R-loop, a helicase or Cas9 interrogation reads on screen.
    """

    def __init__(self, seq: str, spacing: float = 0.5, size: float = 0.42, gap: float = 0.55,
                 show_letters: bool = True, font_size: int = 20,
                 colors: tuple[str, str] = (PALETTE["dna"], PALETTE["dna2"])):
        super().__init__()
        self.seq = seq.upper()
        self.gap, self.size = gap, size
        self.top = Strand(self.seq, "dna", spacing, size, show_letters, font_size, colors[0])
        self.bottom = Strand(complement(self.seq), "dna", spacing, size, show_letters, font_size,
                             colors[1])
        self.bottom.next_to(self.top, DOWN, buff=gap)
        # Backbones run along the outside edge of each strand.
        self.top.set_side("top")
        self.bottom.set_side("bottom")
        self.rungs = VGroup(*[
            Line(a.get_bottom(), b.get_top(), stroke_width=3, color=PALETTE["muted"], stroke_opacity=0.7)
            for a, b in zip(self.top.tiles, self.bottom.tiles)])
        self.add(self.rungs, self.top, self.bottom)

    def __len__(self):
        return len(self.seq)

    def unzip(self, i: int, j: int, lift: float = 0.9):
        """Animations that pull bases i..j-1 apart (top up, bottom down) and drop their rungs."""
        from manim import FadeOut
        anims = []
        for k in range(i, j):
            anims.append(self.top.tiles[k].animate.shift(UP * lift))
            anims.append(self.bottom.tiles[k].animate.shift(DOWN * lift))
            anims.append(FadeOut(self.rungs[k]))
        return AnimationGroup(*anims)

    def region(self, i: int, j: int, strand: str = "both") -> VGroup:
        g = VGroup()
        if strand in ("both", "top"):
            g.add(*self.top.tiles[i:j])
        if strand in ("both", "bottom"):
            g.add(*self.bottom.tiles[i:j])
        return g


class Helix(VGroup):
    """A 2D double helix that can rotate in place (call .start_spinning()).

    Backbone strokes thin and dim as they pass 'behind', which is enough depth
    cue to read as 3D without any 3D camera.
    """

    def __init__(self, length: float = 10, turns: float = 3, radius: float = 0.6,
                 rungs_per_turn: int = 10, colors=(PALETTE["dna"], PALETTE["dna2"]),
                 seed: int = 7, phase: float = 0.0, stroke: float = 6):
        super().__init__()
        self.length, self.turns, self.radius = length, turns, radius
        self.colors, self.rungs_per_turn, self.stroke = colors, rungs_per_turn, stroke
        rng = random.Random(seed)
        self.bases = [rng.choice("ATGC") for _ in range(int(turns * rungs_per_turn))]
        self.phase = phase
        self._build()
        self._natural_width = self.width

    def _build(self):
        self.submobjects = []
        n = 140
        xs = np.linspace(-self.length / 2, self.length / 2, n)
        k = 2 * math.pi * self.turns / self.length
        for s, offset in enumerate((0.0, math.pi * 0.8)):
            segs = VGroup()
            for a, b in zip(xs[:-1], xs[1:]):
                ang = k * (a + b) / 2 + self.phase + offset
                depth = (math.cos(ang) + 1) / 2   # 1 = front, 0 = back
                seg = Line([a, self.radius * math.sin(k * a + self.phase + offset), 0],
                           [b, self.radius * math.sin(k * b + self.phase + offset), 0])
                seg.set_stroke(self.colors[s], width=self.stroke * (0.45 + 0.55 * depth),
                               opacity=0.35 + 0.65 * depth)
                segs.add(seg)
            self.add(segs)
        rungs = VGroup()
        for i, base in enumerate(self.bases):
            x = -self.length / 2 + (i + 0.5) * self.length / len(self.bases)
            ang = k * x + self.phase
            y1 = self.radius * math.sin(ang)
            y2 = self.radius * math.sin(ang + math.pi * 0.8)
            depth = (math.cos(ang + 0.4 * math.pi) + 1) / 2
            mid = (y1 + y2) / 2
            c1, c2 = BASE_COLORS[base], BASE_COLORS[PAIR[base]]
            w = 3.5 * (0.5 + 0.5 * depth)
            rungs.add(Line([x, y1, 0], [x, mid, 0], stroke_width=w, color=c1, stroke_opacity=0.4 + 0.6 * depth))
            rungs.add(Line([x, mid, 0], [x, y2, 0], stroke_width=w, color=c2, stroke_opacity=0.4 + 0.6 * depth))
        self.submobjects.insert(0, rungs)
        self.rungs = rungs

    def start_spinning(self, speed: float = 1.2):
        """Rotate about the long axis. Start after any FadeIn; stop before FadeOut."""
        scale = self.width / self._natural_width
        center = self.get_center()

        def spin(m, dt):
            m.phase += speed * dt
            m._build()
            m.scale(scale).move_to(center)
        self.add_updater(spin)
        return self

    def stop_spinning(self):
        self.clear_updaters()
        return self


# --------------------------------------------------------------------------- genomes


class CRISPRArray(VGroup):
    """Repeats (grey diamonds) separated by spacers (coloured blocks).

    Spacers are the bacterium's memory of past viruses; `add_spacer` returns
    the new block plus the animation that makes room for it at the front.
    """

    SPACER_COLORS = ["#c084fc", "#f472b6", "#60a5fa", "#34d399", "#fbbf24", "#f87171"]

    def __init__(self, n_spacers: int = 4, spacer_w: float = 0.85, h: float = 0.42,
                 leader: bool = True):
        super().__init__()
        self.spacer_w, self.h = spacer_w, h
        self.leader = None
        if leader:
            self.leader = RoundedRectangle(width=1.0, height=h, corner_radius=0.08)
            self.leader.set_fill(PALETTE["panel"], 1).set_stroke(PALETTE["muted"], 1.5)
            self.add(self.leader)
        self.units = VGroup()
        self.units.add(self._repeat())
        for i in range(n_spacers):
            self.units.add(self._spacer(self.SPACER_COLORS[(i + 1) % len(self.SPACER_COLORS)]))
            self.units.add(self._repeat())
        self.add(self.units)
        self._layout()

    def _repeat(self):
        d = Polygon(LEFT * 0.22, UP * self.h / 2, RIGHT * 0.22, DOWN * self.h / 2)
        return d.set_fill("#c9ced8", 1).set_stroke(width=0)

    def _spacer(self, color):
        return RoundedRectangle(width=self.spacer_w, height=self.h, corner_radius=0.06).set_fill(
            color, 0.95).set_stroke(width=0)

    def _layout(self):
        items = ([self.leader] if self.leader else []) + list(self.units)
        VGroup(*items).arrange(RIGHT, buff=0.06)

    @property
    def spacers(self) -> VGroup:
        return VGroup(*self.units[1::2])


# --------------------------------------------------------------------------- organisms


class Bacterium(VGroup):
    def __init__(self, width: float = 4.0, height: float = 1.8, color: str = PALETTE["bacterium"],
                 seed: int = 3):
        super().__init__()
        rng = random.Random(seed)
        self.body = RoundedRectangle(width=width, height=height, corner_radius=height / 2)
        self.body.set_fill(color, 0.28).set_stroke(color, 4)
        self.inner = RoundedRectangle(width=width - 0.18, height=height - 0.18,
                                      corner_radius=(height - 0.18) / 2)
        self.inner.set_fill(opacity=0).set_stroke(color, 1.5, opacity=0.6)
        # Nucleoid: a loose loop of genomic DNA
        pts = []
        for i in range(60):
            t = 2 * math.pi * i / 60
            r = 1 + 0.18 * math.sin(5 * t + rng.random())
            pts.append([r * math.cos(t) * width * 0.22, r * math.sin(t) * height * 0.22, 0])
        self.genome = VMobject().set_points_smoothly(pts + [pts[0]]).set_stroke(PALETTE["dna"], 2.5, 0.85)
        self.pili = VGroup()
        for i in range(7):
            a = rng.uniform(0, 2 * math.pi)
            p = np.array([math.cos(a) * width / 2, math.sin(a) * height / 2, 0])
            p = self.body.point_from_proportion((a / (2 * math.pi)) % 1)
            out = p + (p - self.body.get_center()) / np.linalg.norm(p - self.body.get_center() + 1e-9) * 0.35
            self.pili.add(Line(p, out, stroke_width=1.5, color=color, stroke_opacity=0.6))
        self.add(self.pili, self.body, self.inner, self.genome)


class Phage(VGroup):
    """Bacteriophage: icosahedral head, tail sheath, baseplate, legs."""

    def __init__(self, height: float = 2.4, color: str = PALETTE["virus"]):
        super().__init__()
        s = height / 2.4
        self.head = RegularPolygon(6, start_angle=math.pi / 2).scale(0.55 * s)
        self.head.set_fill(color, 0.35).set_stroke(color, 3)
        facets = VGroup(*[Line(self.head.get_center(), v, stroke_width=1.2, color=color, stroke_opacity=0.5)
                          for v in self.head.get_vertices()])
        dna = VMobject().set_points_smoothly([
            self.head.get_center() + 0.28 * s * np.array([math.cos(t) * (1 - t / 14), math.sin(t) * (1 - t / 14), 0])
            for t in np.linspace(0, 12, 50)]).set_stroke(PALETTE["dna"], 1.8, 0.9)
        top = self.head.get_bottom()
        collar = Rectangle(width=0.32 * s, height=0.1 * s).set_fill(color, 0.8).set_stroke(width=0)
        collar.next_to(top, DOWN, buff=0)
        sheath = VGroup(*[Rectangle(width=0.22 * s, height=0.1 * s).set_fill(color, 0.55).set_stroke(color, 1)
                          for _ in range(7)]).arrange(DOWN, buff=0.015 * s).next_to(collar, DOWN, buff=0)
        plate = Rectangle(width=0.5 * s, height=0.08 * s).set_fill(color, 0.9).set_stroke(width=0)
        plate.next_to(sheath, DOWN, buff=0)
        legs = VGroup()
        for side in (-1, 1):
            for k, spread in enumerate((0.25, 0.45)):
                start = plate.get_center() + RIGHT * side * 0.2 * s
                knee = start + np.array([side * spread * s, -0.15 * s, 0])
                foot = knee + np.array([side * 0.08 * s, -0.32 * s, 0])
                legs.add(VMobject().set_points_as_corners([start, knee, foot]).set_stroke(color, 2.2))
        self.dna = dna
        self.add(legs, sheath, collar, plate, self.head, facets, dna)


class Cell(VGroup):
    """A eukaryotic cell: wobbly membrane, nucleus with chromatin."""

    def __init__(self, radius: float = 2.2, color: str = "#5b7cfa", seed: int = 11):
        super().__init__()
        rng = random.Random(seed)
        pts = []
        phases = [rng.uniform(0, 6.28) for _ in range(3)]
        for i in range(80):
            t = 2 * math.pi * i / 80
            r = radius * (1 + 0.05 * math.sin(3 * t + phases[0]) + 0.03 * math.sin(5 * t + phases[1]))
            pts.append([r * math.cos(t), r * math.sin(t) * 0.86, 0])
        self.membrane = VMobject().set_points_smoothly(pts + [pts[0]])
        self.membrane.set_fill(color, 0.12).set_stroke(color, 4)
        self.nucleus = Circle(radius=radius * 0.38).set_fill("#9f7aea", 0.18).set_stroke("#9f7aea", 3)
        self.nucleus.shift(RIGHT * radius * 0.08 + UP * radius * 0.05)
        chrom = VGroup()
        for j in range(5):
            c = self.nucleus.get_center() + np.array([rng.uniform(-0.5, 0.5), rng.uniform(-0.4, 0.4), 0]) * radius * 0.4
            squig = [c + np.array([0.12 * k * radius * 0.3, 0.1 * math.sin(k * 1.7 + j) * radius * 0.3, 0])
                     for k in range(-3, 4)]
            chrom.add(VMobject().set_points_smoothly(squig).set_stroke(PALETTE["dna"], 2.2, 0.8))
        self.chromatin = chrom
        self.add(self.membrane, self.nucleus, chrom)


# --------------------------------------------------------------------------- membranes


def proton(radius: float = 0.1, color: str = PALETTE["proton"]) -> VGroup:
    """A hydrogen ion: a filled dot with a plus drawn in lines, not text.

    Protons come by the dozen, and dozens of `Text("H+")` would trip the
    text-overlap audit every time two of them passed. Lines never do.
    """
    dot = Circle(radius=radius).set_fill(color, 1).set_stroke(PALETTE["bg"], 1.2)
    arm = radius * 0.55
    plus = VGroup(Line(LEFT * arm, RIGHT * arm), Line(DOWN * arm, UP * arm))
    plus.set_stroke(PALETTE["bg"], max(1.5, radius * 22))
    g = VGroup(dot, plus)
    g.dot = dot
    return g


class Membrane(VGroup):
    """A lipid bilayer seen edge-on: two rows of heads, tails meeting inside.

    `top` and `bottom` give the outer faces, so things can be docked on
    either side; `gap(x0, x1)` removes the lipids in a span and returns them,
    to make room for a protein that crosses the membrane.
    """

    def __init__(self, width: float = 12.0, spacing: float = 0.26, head: float = 0.085,
                 thickness: float = 0.9, color: str = PALETTE["lipid"]):
        super().__init__()
        n = max(2, int(width / spacing))
        xs = np.linspace(-width / 2, width / 2, n)
        half = thickness / 2
        self.lipids = VGroup()
        for x in xs:
            for side in (1, -1):
                h = Circle(radius=head).set_fill(color, 0.95).set_stroke(width=0)
                h.move_to([x, side * (half - head), 0])
                tails = VGroup(*[
                    Line([x + dx, side * (half - 2 * head), 0], [x + dx * 1.6, side * 0.04, 0],
                         stroke_width=1.6, color=color, stroke_opacity=0.55)
                    for dx in (-head * 0.45, head * 0.45)])
                lipid = VGroup(h, tails)
                lipid.x = x
                self.lipids.add(lipid)
        self.add(self.lipids)
        self.thickness = thickness

    @property
    def top(self) -> float:
        return self.get_top()[1]

    @property
    def bottom(self) -> float:
        return self.get_bottom()[1]

    def gap(self, x0: float, x1: float) -> VGroup:
        """Take out the lipids between scene x0 and x1; returns them (for FadeOut)."""
        gone = VGroup(*[l for l in self.lipids if x0 <= l[0].get_x() <= x1])
        for l in gone:
            self.lipids.remove(l)
        return gone


class Mitochondrion(VGroup):
    """Legacy: a drawn mitochondrion, kept only for small diagram insets.

    Prefer the rendered `mitochondrion` shape asset. An organelle drawn from
    arcs looks flat beside the rendered molecules in the same episode, which
    is exactly the contrast a viewer notices first. Not exported for that
    reason — importing it is a deliberate choice, not a default.

    Outer membrane, a folded inner membrane with cristae, and the matrix.

    Built so each named compartment can be pointed at: `outer`, `inner`,
    `matrix` (the region inside the inner membrane), `cristae` (one fold per
    entry) and `ims_point()` (a spot in the intermembrane space).
    """

    def __init__(self, width: float = 8.0, height: float = 3.8, folds: int = 4,
                 color: str = "#e8a87c", matrix_color: str = PALETTE["matrix"]):
        super().__init__()
        self.outer = RoundedRectangle(width=width, height=height, corner_radius=height / 2)
        self.outer.set_fill("#2a1f1a", 0.55).set_stroke(color, 4)
        inset = 0.26
        w, h = width - 2 * inset, height - 2 * inset
        r = h / 2
        depth = h * 0.62
        finger = min(0.34, (w - 2 * r) / (folds * 2.6))
        top, bot = [], []
        xs = np.linspace(-w / 2 + r, w / 2 - r, folds + 2)[1:-1]
        for i, x in enumerate(xs):
            # cristae alternate from the top and the bottom, like the textbook cut
            if i % 2 == 0:
                top += [[x - finger, h / 2, 0], [x - finger * 0.7, h / 2 - depth, 0],
                        [x + finger * 0.7, h / 2 - depth, 0], [x + finger, h / 2, 0]]
            else:
                bot += [[x - finger, -h / 2, 0], [x - finger * 0.7, -h / 2 + depth, 0],
                        [x + finger * 0.7, -h / 2 + depth, 0], [x + finger, -h / 2, 0]]
        pts = [[-w / 2 + r, h / 2, 0]] + top + [[w / 2 - r, h / 2, 0]]
        pts += [[w / 2 - r + r * math.sin(a), r * math.cos(a), 0]
                for a in np.linspace(0, math.pi, 14)[1:-1]]
        pts += [[w / 2 - r, -h / 2, 0]] + bot[::-1] + [[-w / 2 + r, -h / 2, 0]]
        pts += [[-w / 2 + r - r * math.sin(a), -r * math.cos(a), 0]
                for a in np.linspace(0, math.pi, 14)[1:-1]]
        self.inner = Polygon(*pts).round_corners(radius=0.09)
        self.inner.set_fill(matrix_color, 0.9).set_stroke(color, 3)
        self.matrix = self.inner
        self.cristae_x = list(xs)
        self.cristae_from_top = [i % 2 == 0 for i in range(len(xs))]
        self._h, self._depth, self._inset, self._w0 = h, depth, inset, width
        rng = random.Random(5)
        self.granules = VGroup(*[
            Circle(radius=rng.uniform(0.04, 0.07)).set_fill("#5b6b86", 0.8).set_stroke(width=0)
            .move_to([rng.uniform(-w / 2 + r, w / 2 - r), rng.uniform(-h * 0.12, h * 0.12), 0])
            for _ in range(10)])
        self.add(self.outer, self.inner, self.granules)

    def _to_scene(self, x: float, y: float):
        """Model coordinates (as built, centred on the origin) -> scene, after any scaling."""
        k = self.outer.width / self._w0
        return self.outer.get_center() + np.array([x, y, 0]) * k

    def crista_tip(self, i: int):
        """The deepest point of fold i, in scene coordinates."""
        x = self.cristae_x[i]
        y = self._h / 2 - self._depth if self.cristae_from_top[i] else -self._h / 2 + self._depth
        return self._to_scene(x, y)

    def ims_point(self, x: float = -0.2):
        """A point in the thin gap between the two membranes, along the top edge.

        `x` is a fraction of the width from the centre.
        """
        return self._to_scene(x * self._w0, self._h / 2 + self._inset / 2)


__all__ = [
    "PALETTE", "BASE_COLORS", "complement", "chip", "glow", "burst",
    "BaseTile", "Strand", "Duplex", "Helix", "CRISPRArray", "Bacterium", "Phage", "Cell",
    "Membrane", "proton",
]
