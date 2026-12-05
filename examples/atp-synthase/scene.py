"""ATP synthase episode: Manim scene with Blender-rendered PDB structures.

Every molecule on screen is a deposited structure rendered headless in
Blender: the complete bovine enzyme (6ZPO, Spikes et al. 2020) and Walker's
1994 F1 head (1BMF). The rotor-in-stator shots use the renderer's per-layer
`turn`, so the c-ring and central stalk turn about the real rotor axis while
the stator holds still. Everything schematic is built from `explainer.bio`.

The episode is made for people learning from it, so each technical term gets
a card in the lower left the first time the narration says it, using the
spelling in the script's glossary, and the render colours double as a key:
rotor parts are greens and teals, stator parts blues and violets, the head
Walker's red alpha and gold beta.

Narration is read from the script.json beside the scene, so it is verbatim by
construction; `say()` only respells what the voice would misread.
"""

from __future__ import annotations

import json
import math
import random
import re
from pathlib import Path

import numpy as np
from manim import *

from explainer.bio import PALETTE, Membrane, chip, glow, proton
from explainer.clips import PlayClip
from explainer.scene import ExplainerScene

config.background_color = PALETTE["bg"]

INK = PALETTE["ink"]
MUTED = PALETTE["muted"]
ACCENT = PALETTE["accent"]
BG = PALETTE["bg"]
PANEL = PALETTE["panel"]

# One colour per named part, identical to the Blender layers in assets.json.
C = {
    "alpha": "#ff7a7a", "beta": "#ffd166", "gamma": "#4fd1c5", "foot": "#9ae6b4",
    "c_ring": "#7bd389", "oscp": "#c084fc", "stalk": "#a78bfa", "sub_a": "#7aa2f7",
    "minor": "#8a93a6", "glu": "#ff5c8a", "arg": "#6ec1ff", "proton": PALETTE["proton"],
    "ims": "#2a1f1a", "matrix": PALETTE["matrix"], "phosphate": "#ffe066", "adenosine": "#f7a541",
}


def _script() -> dict:
    here = Path(__file__).resolve().parent
    for p in (Path.cwd() / "script.json", here / "script.json"):
        if p.exists():
            return json.loads(p.read_text())
    raise FileNotFoundError("script.json not found beside the scene")


SCRIPT = _script()
HOOK = SCRIPT["hook"]
N = {s["id"]: s["narration"] for s in SCRIPT["sections"]}
TITLE = SCRIPT["title"]

# The voice reads "Fo" as "foe" and runs subunit names together. Subtitles
# keep the written form; only the audio is respelled.
SPOKEN = [(r"\bFo\b", "F O"), (r"\bF1\b", "F one"), (r"\bF6\b", "F six"),
          (r"\bOSCP\b", "O S C P"), (r"\bbeta TP\b", "beta T P"), (r"\bbeta DP\b", "beta D P")]


def say(text: str) -> str:
    for pat, rep in SPOKEN:
        text = re.sub(pat, rep, text)
    return text


# --------------------------------------------------------------------------- helpers


def body(text, size=26, color=INK, width=11.0, weight=NORMAL):
    t = Text(text, font_size=size, color=color, weight=weight)
    if t.width > width:
        t.scale_to_fit_width(width)
    return t


def term_card(name: str, meaning: str) -> VGroup:
    """The glossary card: the term as the narration says it, and one line on it."""
    head = Text(name, font_size=24, weight=BOLD, color=ACCENT)
    line = Text(meaning, font_size=19, color=INK)
    if line.width > 7.4:
        line.scale_to_fit_width(7.4)
    txt = VGroup(head, line).arrange(DOWN, buff=0.12, aligned_edge=LEFT)
    panel = RoundedRectangle(width=txt.width + 0.4, height=txt.height + 0.3, corner_radius=0.12)
    panel.set_fill(PANEL, 0.94).set_stroke(ACCENT, 1.5, opacity=0.6)
    txt.move_to(panel)
    card = VGroup(panel, txt).to_corner(DL, buff=0.32)
    return card


def leader(tag: Mobject, point, color=MUTED) -> Line:
    """A thin line from the side of a tag nearest the point, to the point."""
    p = np.array(point, dtype=float)
    c = tag.get_center()
    d = p - c
    side = tag.get_critical_point(np.sign([d[0], 0, 0]) if abs(d[0]) > abs(d[1]) * 1.6
                                  else np.sign([0, d[1], 0]))
    return Line(side, p, stroke_width=2, color=color)


def bracket(y0: float, y1: float, x: float, color=MUTED, tick=0.18) -> VGroup:
    """A square bracket from y0 to y1 at x, opening left."""
    return VGroup(Line([x, y0, 0], [x, y1, 0]), Line([x - tick, y0, 0], [x, y0, 0]),
                  Line([x - tick, y1, 0], [x, y1, 0])).set_stroke(color, 3)


def f1_icon(radius=0.45) -> VGroup:
    """The head seen end on: alpha and beta alternating round gamma."""
    g = VGroup()
    for k in range(6):
        sec = AnnularSector(inner_radius=radius * 0.32, outer_radius=radius, angle=PI / 3 * 0.94,
                            start_angle=PI / 2 + k * PI / 3)
        sec.set_fill(C["beta"] if k % 2 == 0 else C["alpha"], 1).set_stroke(BG, 1)
        g.add(sec)
    g.add(Circle(radius=radius * 0.24).set_fill(C["gamma"], 1).set_stroke(width=0))
    return g


def adp_icon(scale=1.0) -> VGroup:
    base = Square(0.22).set_fill(C["adenosine"], 1).set_stroke(width=0)
    ps = VGroup(*[Circle(0.075).set_fill(C["phosphate"], 1).set_stroke(BG, 1) for _ in range(2)])
    return VGroup(base, ps.arrange(RIGHT, buff=0.02)).arrange(RIGHT, buff=0.02).scale(scale)


def atp_icon(scale=1.0) -> VGroup:
    base = Square(0.22).set_fill(C["adenosine"], 1).set_stroke(width=0)
    ps = VGroup(*[Circle(0.075).set_fill(C["phosphate"], 1).set_stroke(BG, 1) for _ in range(3)])
    return VGroup(base, ps.arrange(RIGHT, buff=0.02)).arrange(RIGHT, buff=0.02).scale(scale)


def pi_icon(scale=1.0) -> Circle:
    return Circle(0.075 * scale).set_fill(C["phosphate"], 1).set_stroke(BG, 1)


def c_ring_icon(n: int, r: float = 0.17, color=C["c_ring"]) -> VGroup:
    big = r / math.sin(math.pi / n) * 1.08
    return VGroup(*[Circle(r).set_fill(color, 0.9).set_stroke(BG, 1.5)
                    .move_to([big * math.cos(2 * PI * k / n), big * math.sin(2 * PI * k / n), 0])
                    for k in range(n)])


class Explainer(ExplainerScene):
    voice = "Hugh"
    accent = ACCENT

    def construct(self):
        self._term = None
        self.backdrop()
        self.intro()
        self.proton_battery()
        self.anatomy()
        self.proton_turbine()
        self.binding_change()
        self.watching_it_spin()
        self.exchange_rate()
        self.outro()

    # ------------------------------------------------------------------ glossary cards
    def show_term(self, name: str, meaning: str):
        card = term_card(name, meaning)
        anims = [FadeIn(card, shift=UP * 0.15)]
        if self._term is not None:
            anims.append(FadeOut(self._term))
        self.play(*anims, run_time=0.6)
        self._term = card

    def drop_term(self):
        if self._term is not None:
            self.play(FadeOut(self._term), run_time=0.4)
            self._term = None

    def rest(self, beat, keep: float = 0.5):
        """Hold until `keep` seconds before the narration ends."""
        self.wait(max(0.2, beat.duration - (self.now - beat.start) - keep))

    # ------------------------------------------------------------------ intro
    def intro(self):
        self.chapter("Introduction")
        year = Text("1997", font_size=110, weight=BOLD, color=ACCENT)
        where = Text("Japan", font_size=28, color=MUTED).next_to(year, DOWN, buff=0.25)
        opening = VGroup(year, where)

        centre = np.array([1.0, -0.15, 0])
        field = Circle(radius=2.45).set_fill("#0a0d13", 1).set_stroke("#3a4256", 3).move_to(centre)
        view_tag = chip("under the microscope", MUTED, font_size=20, text_color=BG)
        view_tag.next_to(field, UP, buff=0.25)
        head = f1_icon(0.36).move_to(centre)
        filament = RoundedRectangle(width=2.15, height=0.13, corner_radius=0.06)
        filament.set_fill("#8dffb0", 1).set_stroke(width=0)
        filament.move_to(centre + RIGHT * (2.15 / 2 + 0.02))
        halo = glow(filament, "#8dffb0", width=18, opacity=0.4)
        halo.audit_skip = True
        rotor = VGroup(halo, filament)

        with self.voiceover(HOOK, spoken=say(HOOK)) as beat:
            self.play(FadeIn(year, shift=UP * 0.3), run_time=1.0)
            self.play(FadeIn(where), run_time=0.5)
            self.play(opening.animate.scale(0.42).to_corner(UL, buff=0.5), run_time=0.9)
            self.cite("Noji et al., 1997")
            self.play(FadeIn(field), FadeIn(view_tag), run_time=0.9)
            enzyme = chip("one enzyme, fixed to glass", C["beta"], font_size=20)
            enzyme.move_to([-4.3, 1.2, 0])
            enzyme_line = leader(enzyme, head.get_left())
            self.play(GrowFromCenter(head), FadeIn(enzyme), Create(enzyme_line), run_time=1.0)
            self.pace(beat, 0.14)

            fil_tag = chip("a filament ~100x its length", "#8dffb0", font_size=20)
            fil_tag.move_to([-4.3, 0.3, 0])
            self.play(GrowFromEdge(filament, LEFT), FadeIn(halo), FadeIn(fil_tag), run_time=1.2)
            self.pace(beat, 0.24)

            atp_tag = chip("+ ATP", C["phosphate"], font_size=22)
            atp_tag.move_to([-4.3, -0.6, 0])
            rng = random.Random(2)
            fuel = VGroup(*[atp_icon(0.8).move_to(centre + [rng.uniform(-1.8, 1.8),
                                                             rng.uniform(-1.8, 1.8), 0])
                            for _ in range(7)])
            self.play(FadeIn(atp_tag), LaggedStart(*[FadeIn(f, scale=0.5) for f in fuel],
                                                   lag_ratio=0.15), run_time=1.3)
            self.pace(beat, 0.32)

            spin = Text("↺  always the same way", font_size=22, color="#8dffb0")
            spin.move_to([-4.3, -1.5, 0])
            for k in range(6):
                anims = [Rotate(rotor, 2 * PI / 3, about_point=centre, rate_func=smooth)]
                if k == 1:
                    anims.append(FadeIn(spin))
                if k < len(fuel):
                    anims.append(FadeOut(fuel[k], scale=0.4))
                self.play(*anims, run_time=0.55)
                self.wait(0.35)
            self.pace(beat, 0.5)
            motor = chip("a rotary motor, made of protein", ACCENT, font_size=22)
            motor.next_to(field, DOWN, buff=0.25)
            self.play(FadeIn(motor, shift=UP * 0.15),
                      Rotate(rotor, 2 * PI / 3, about_point=centre, rate_func=smooth), run_time=0.9)
            self.pace(beat, 0.6)
            self.clear_citation()
            self.play(FadeOut(VGroup(field, view_tag, head, rotor, enzyme, enzyme_line, fil_tag,
                                     atp_tag, spin, motor, opening, *fuel[6:])), run_time=0.8)

            hero = self.molecule("synthase_hero", height=5.6).move_to([-2.2, -0.35, 0])
            title = Text(TITLE, font_size=38, weight=BOLD, color="#ffffff")
            title.scale_to_fit_width(min(title.width, 12.0)).to_edge(UP, buff=0.45)
            hero.start_turning(rate=0.5)
            self.play(FadeIn(hero, scale=1.04), run_time=1.4)
            self.play(Write(title), run_time=1.3)
            facts = VGroup(
                chip("turned by a current of protons", C["proton"], font_size=22),
                chip("3 ATP every turn", C["beta"], font_size=22),
                chip("makes most of the ATP you use", C["c_ring"], font_size=22),
            ).arrange(DOWN, buff=0.4, aligned_edge=LEFT).move_to([3.2, -0.4, 0])
            for i, f in enumerate(facts):
                self.play(FadeIn(f, shift=LEFT * 0.2), run_time=0.6)
                self.pace(beat, 0.8 + 0.06 * i)
            self.rest(beat)
        hero.stop_turning()
        self.play(FadeOut(hero), FadeOut(title), FadeOut(facts), run_time=0.7)

    # ------------------------------------------------------------------ 1
    def proton_battery(self):
        header = self.section_card(1, "A Battery Made of Protons", "where the energy is stored")
        text = N["proton_battery"]
        # The organelle is rendered in Blender, not drawn: an outline of arcs
        # beside the lit ATP synthase would be the first thing a viewer saw.
        mito = self.molecule("mito_cell", width=8.6).move_to([0.2, 0.35, 0])

        with self.voiceover(text, spoken=say(text)) as beat:
            self.sfx("whoosh")
            self.play(FadeIn(mito, scale=0.96), run_time=1.3)
            self.pace(beat, 0.08)

            def tag_layer(layer, label, where, towards, colour="#e8a87c"):
                tag = chip(label, colour, font_size=20).move_to(where)
                line = leader(tag, mito.edge_of(layer, towards), colour)
                self.sfx("tick", gain=0.7)
                self.play(FadeIn(tag), Create(line), run_time=0.7)
                return VGroup(tag, line)

            outer_lbl = tag_layer("outer", "outer membrane", [3.9, 2.75, 0], UP)
            inner_lbl = tag_layer("inner", "inner membrane", [-4.6, -2.2, 0], DOWN)
            self.pace(beat, 0.14)

            cristae_lbl = tag_layer("cristae", "cristae", [0.6, -2.3, 0], DOWN)
            self.show_term("cristae", "folds of the inner membrane that pack in more membrane")
            self.pace(beat, 0.2)

            matrix_lbl = tag_layer("matrix", "matrix", [-5.6, 0.35, 0], LEFT, C["sub_a"])
            self.show_term("mitochondrial matrix", "the space enclosed by the inner membrane")
            self.pace(beat, 0.25)

            # the intermembrane space is a gap, not a part: point between the two walls
            gap = (mito.edge_of("outer", UP) + mito.edge_of("inner", UP)) / 2
            ims_tag = chip("intermembrane space", "#e8a87c", font_size=20).move_to([-2.6, 2.75, 0])
            ims_line = leader(ims_tag, gap, "#e8a87c")
            self.sfx("tick", gain=0.7)
            self.play(FadeIn(ims_tag), Create(ims_line), run_time=0.8)
            self.show_term("intermembrane space", "the narrow gap between the two membranes")
            self.pace(beat, 0.31)

            labels = VGroup(outer_lbl, inner_lbl, cristae_lbl, matrix_lbl, ims_tag, ims_line)
            self.play(FadeOut(labels), FadeOut(mito, scale=1.6), run_time=0.9)

            # zoom: one stretch of inner membrane, matrix above, intermembrane space below
            mem_y = -0.55
            mem = Membrane(width=12.8, thickness=0.8).move_to([0, mem_y, 0])
            top_zone = Rectangle(width=12.8, height=2.9).set_fill(C["matrix"], 0.55).set_stroke(width=0)
            top_zone.next_to(mem, UP, buff=0)
            low_zone = Rectangle(width=12.8, height=1.75).set_fill(C["ims"], 0.6).set_stroke(width=0)
            low_zone.next_to(mem, DOWN, buff=0)
            zone_tags = VGroup(
                chip("matrix", C["sub_a"], font_size=20).move_to([-5.5, 2.2, 0]),
                chip("intermembrane space", "#e8a87c", font_size=20).move_to([-4.9, -2.2, 0]),
            )
            pump_x = (-3.9, -2.4, -0.9)
            for x in pump_x:
                mem.gap(x - 0.42, x + 0.42)
            mem.gap(4.3, 5.6)
            pumps = VGroup(*[RoundedRectangle(width=0.78, height=1.35, corner_radius=0.2)
                             .set_fill(PALETTE["protein"], 0.85).set_stroke(PALETTE["protein"], 2)
                             .move_to([x, mem_y, 0]) for x in pump_x])
            self.play(FadeIn(top_zone), FadeIn(low_zone), FadeIn(mem), run_time=1.0)
            self.play(FadeIn(zone_tags), LaggedStart(*[GrowFromCenter(p) for p in pumps],
                                                     lag_ratio=0.25), run_time=1.1)
            etc = chip("electron transport chain", PALETTE["protein"], font_size=20)
            etc.move_to([-2.4, 1.15, 0])
            self.play(FadeIn(etc), run_time=0.5)
            self.pace(beat, 0.4)

            # electrons hop pump to pump; each pump moves protons downwards
            path = VMobject().set_points_smoothly([[-5.4, mem_y + 0.1, 0], [-3.9, mem_y, 0],
                                                   [-2.4, mem_y + 0.1, 0], [-0.9, mem_y, 0],
                                                   [0.4, mem_y + 0.2, 0]])
            rng = random.Random(9)
            pumped = VGroup()
            for wave in range(3):
                e = Dot(radius=0.07, color=C["phosphate"]).move_to(path.get_start())
                self.add(e)
                ps = [proton(0.13).move_to([x + rng.uniform(-0.15, 0.15), 1.25, 0]) for x in pump_x]
                self.play(MoveAlongPath(e, path), LaggedStart(*[FadeIn(p) for p in ps],
                                                              lag_ratio=0.2), run_time=1.0)
                self.remove(e)
                ends = [[rng.uniform(-2.6, 3.6), rng.uniform(-2.3, -1.25), 0] for _ in ps]
                self.play(*[p.animate.move_to([p.get_x(), mem_y, 0]) for p in ps], run_time=0.35)
                self.play(*[p.animate.move_to(end) for p, end in zip(ps, ends)], run_time=0.6)
                pumped.add(*ps)
            self.pace(beat, 0.5)

            self.cite("Mitchell, 1961")
            mitchell = chip("1961 · Peter Mitchell", ACCENT, font_size=22).move_to([3.4, 2.2, 0])
            self.play(FadeIn(mitchell, shift=DOWN * 0.15), run_time=0.6)
            self.show_term("chemiosmotic coupling",
                           "food energy is stored as a proton gradient, then turned into ATP")
            idea = VGroup(chip("food", MUTED, font_size=20, text_color=BG),
                          chip("proton gradient", C["proton"], font_size=20),
                          chip("ATP", C["beta"], font_size=20)).arrange(RIGHT, buff=0.55)
            idea.next_to(mitchell, DOWN, buff=0.35).align_to(mitchell, RIGHT)
            arrows = VGroup(*[Arrow(idea[i].get_right(), idea[i + 1].get_left(), buff=0.06,
                                    stroke_width=3, color=MUTED, max_tip_length_to_length_ratio=0.35)
                              for i in range(2)])
            self.play(LaggedStart(FadeIn(idea[0]), GrowArrow(arrows[0]), FadeIn(idea[1]),
                                  GrowArrow(arrows[1]), FadeIn(idea[2]), lag_ratio=0.4), run_time=1.6)
            self.pace(beat, 0.6)
            doubt = chip("a chemical intermediate?", MUTED, font_size=19, text_color=BG)
            doubt.next_to(idea, DOWN, buff=0.3).align_to(idea, RIGHT)
            strike = Line(doubt.get_left(), doubt.get_right(), stroke_width=4, color=PALETTE["bad"])
            self.play(FadeIn(doubt), run_time=0.5)
            self.play(Create(strike), run_time=0.5)
            self.pace(beat, 0.67)
            self.play(FadeOut(VGroup(idea, arrows, doubt, strike, mitchell, etc)), run_time=0.6)

            minus = VGroup(*[Line(LEFT * 0.12, RIGHT * 0.12, stroke_width=5, color=C["sub_a"])
                             .move_to([x, mem_y + 0.62, 0]) for x in np.arange(0.6, 3.7, 0.75)])
            plus = VGroup(*[Text("+", font_size=30, color=C["proton"]).move_to([x, mem_y - 0.62, 0])
                            for x in np.arange(0.6, 3.7, 0.75)])
            parts = VGroup(chip("more protons outside: a pH difference", C["proton"], font_size=20),
                           chip("more charge outside: a voltage", C["sub_a"], font_size=20))
            parts.arrange(DOWN, buff=0.28, aligned_edge=LEFT).move_to([2.6, 1.85, 0])
            self.play(FadeIn(parts[0], shift=DOWN * 0.1), Indicate(pumped, color="#ffffff"), run_time=0.9)
            self.pace(beat, 0.74)
            self.play(FadeIn(parts[1], shift=DOWN * 0.1), LaggedStart(*[FadeIn(m) for m in minus],
                                                                      lag_ratio=0.1),
                      LaggedStart(*[FadeIn(p) for p in plus], lag_ratio=0.1), run_time=1.1)
            self.pace(beat, 0.8)
            self.show_term("proton-motive force", "the pH difference plus the voltage, together")
            pmf = chip("= proton-motive force", ACCENT, font_size=22)
            pmf.next_to(parts, DOWN, buff=0.28).align_to(parts, LEFT)
            self.play(FadeIn(pmf, scale=1.1), run_time=0.7)
            self.pace(beat, 0.87)

            synth = self.molecule("synthase_hero", height=3.3)
            synth.move_to([4.95, 0, 0])
            synth.shift([0, mem_y - synth.point("c_ring")[1], 0])
            self.play(FadeOut(VGroup(parts, pmf, minus, plus)), FadeIn(synth), run_time=0.8)
            name = chip("ATP synthase", ACCENT, font_size=22).next_to(synth, LEFT, buff=0.3)
            name.shift(UP * 0.9)
            self.play(FadeIn(name), run_time=0.5)
            back = Arrow([4.95, -2.35, 0], [4.95, mem_y + 0.15, 0], buff=0, stroke_width=6,
                         color=C["proton"], max_tip_length_to_length_ratio=0.18)
            queue = sorted(pumped, key=lambda p: -p.get_x())[:5]
            self.play(GrowArrow(back), *[p.animate.move_to([4.4 + 0.25 * (i % 3),
                                                            -2.0 + 0.22 * (i // 3), 0])
                                         for i, p in enumerate(queue)], run_time=1.0)
            self.pace(beat, 0.95)
            self.play(LaggedStart(*[p.animate.move_to([4.95, mem_y, 0]).set_opacity(0)
                                    for p in queue], lag_ratio=0.25), run_time=1.2)
            self.rest(beat)
        self.clear_citation()
        self.drop_term()
        self.play(FadeOut(VGroup(top_zone, low_zone, mem, pumps, zone_tags, pumped, name, back,
                                 header)), FadeOut(synth), run_time=0.8)

    # ------------------------------------------------------------------ 2
    def anatomy(self):
        header = self.section_card(2, "Two Motors, One Shaft", "every part, by name")
        text = N["anatomy"]
        with self.voiceover(text, spoken=say(text)) as beat:
            self.cite("Spikes et al., 2020")
            hero = self.molecule("synthase_hero", height=5.4).move_to([-1.6, 0.25, 0])
            self.play(FadeIn(hero), run_time=0.9)
            l, r, b, t = hero.layer_box("c_ring")
            band = VGroup(DashedLine([-5.2, t, 0], [2.2, t, 0], dash_length=0.12),
                          DashedLine([-5.2, b, 0], [2.2, b, 0], dash_length=0.12))
            band.set_stroke(PALETTE["lipid"], 2, opacity=0.7)
            mem_tag = Text("membrane", font_size=20, color=PALETTE["lipid"]).next_to(band, LEFT, buff=0.15)
            mem_tag.set_y((t + b) / 2)
            fo_br = bracket(b, t, 1.2)
            f1_br = bracket(t + 0.08, hero.get_top()[1], 1.2)
            fo_tag = chip("Fo", C["c_ring"], font_size=26).next_to(fo_br, RIGHT, buff=0.2)
            f1_tag = chip("F1", C["beta"], font_size=26).next_to(f1_br, RIGHT, buff=0.2)
            self.play(Create(band), FadeIn(mem_tag), run_time=0.8)
            self.play(Create(fo_br), FadeIn(fo_tag), run_time=0.7)
            self.show_term("Fo  (F-o)", "the membrane part; o for oligomycin, which jams it")
            oligo = chip("the letter o, not zero: oligomycin", MUTED, font_size=19, text_color=BG)
            oligo.next_to(fo_tag, DOWN, buff=0.2).align_to(fo_tag, LEFT)
            self.play(FadeIn(oligo), run_time=0.6)
            self.pace(beat, 0.1)
            self.play(Create(f1_br), FadeIn(f1_tag), run_time=0.7)
            self.show_term("F1  (F-one)", "the part that projects into the matrix and makes ATP")
            self.pace(beat, 0.14)
            self.play(FadeOut(VGroup(band, mem_tag, fo_br, f1_br, fo_tag, f1_tag, oligo)),
                      FadeOut(hero), run_time=0.6)

            asm = self.molecule("synthase_assembly", height=5.4).move_to([-2.4, 0.25, 0])
            asm.set_progress(0.0)
            self.add(asm)
            notes = VGroup()

            def note(text_, color, size=20):
                c = chip(text_, color, font_size=size)
                if c.width > 4.3:
                    c.scale_to_fit_width(4.3)
                c.move_to([4.4, 2.4 - 0.55 * len(notes), 0]).align_to([2.35, 0, 0], LEFT)
                notes.add(c)
                return c

            # c-ring
            self.play(PlayClip(asm, 0.0, 0.15))
            ring_tag = self.label_layer(asm, "c_ring", "c-ring", direction=RIGHT, color=C["c_ring"],
                                        font_size=20)
            self.play(FadeIn(ring_tag), FadeIn(note("c-ring: 8 identical c subunits", C["c_ring"])),
                      run_time=0.6)
            self.show_term("c-ring", "a ring of identical c subunits; eight in your mitochondria")
            self.pace(beat, 0.24)
            # subunit a
            self.play(PlayClip(asm, 0.15, 0.29))
            a_tag = self.label_layer(asm, "sub_a", "subunit a", direction=LEFT, color=C["sub_a"],
                                     font_size=20)
            self.play(FadeIn(a_tag), FadeIn(note("subunit a: fixed beside the ring",
                                                 C["sub_a"])), run_time=0.6)
            self.show_term("subunit a", "the fixed membrane subunit beside the c-ring")
            self.pace(beat, 0.31)
            # central stalk
            self.play(FadeOut(ring_tag), PlayClip(asm, 0.29, 0.46))
            g_tag = self.label_layer(asm, "gamma", "γ gamma", direction=RIGHT, color=C["gamma"],
                                     font_size=20)
            self.play(FadeIn(g_tag), FadeIn(note("central stalk: γ shaft, δ + ε at its foot",
                                                 C["gamma"])), run_time=0.6)
            self.show_term("central stalk  (γ, δ, ε)",
                           "the shaft: gamma the bent axle, delta and epsilon at its foot")
            self.pace(beat, 0.4)
            # the head
            self.play(FadeOut(a_tag), FadeOut(g_tag), PlayClip(asm, 0.46, 0.64))
            head_tag = self.label_layer(asm, "beta", "3 α + 3 β", direction=RIGHT,
                                        color=C["beta"], font_size=20)
            self.play(FadeIn(head_tag), FadeIn(note("α₃β₃ head: ATP is made on β",
                                                    C["beta"])), run_time=0.6)
            self.show_term("α₃β₃ head",
                           "three alpha and three beta subunits, alternating round gamma")
            self.pace(beat, 0.53)
            # peripheral stalk
            self.play(FadeOut(head_tag), PlayClip(asm, 0.64, 1.0))
            oscp_tag = self.label_layer(asm, "oscp", "OSCP", direction=RIGHT, color=C["oscp"],
                                        font_size=20)
            st_tag = self.label_layer(asm, "stalk", "peripheral stalk", direction=LEFT,
                                      color=C["stalk"], font_size=20)
            self.play(FadeIn(oscp_tag), FadeIn(st_tag),
                      FadeIn(note("peripheral stalk: OSCP, b, d, F6", C["stalk"])), run_time=0.7)
            self.show_term("peripheral stalk  (OSCP, b, d, F6)",
                           "the arm down one side that holds the head still")
            self.pace(beat, 0.68)
            self.play(FadeOut(VGroup(oscp_tag, st_tag, notes)), FadeOut(asm), run_time=0.6)

            # rotor and stator: the distinction that explains the rest
            hero2 = self.molecule("rotor_turning", height=5.4).move_to([-2.4, 0.25, 0])
            hero2.start_turning(rate=0.6)
            self.play(FadeIn(hero2), run_time=0.8)
            rotor_col = VGroup(Text("ROTOR  turns", font_size=24, weight=BOLD, color=C["c_ring"]),
                               chip("c-ring", C["c_ring"], font_size=20),
                               chip("γ  gamma", C["gamma"], font_size=20),
                               chip("δ  delta,  ε  epsilon", C["foot"], font_size=20))
            rotor_col.arrange(DOWN, buff=0.22, aligned_edge=LEFT)
            stator_col = VGroup(Text("STATOR  holds still", font_size=24, weight=BOLD, color=C["sub_a"]),
                                chip("α₃β₃ head", C["beta"], font_size=20),
                                chip("peripheral stalk + OSCP", C["stalk"], font_size=20),
                                chip("subunit a", C["sub_a"], font_size=20))
            stator_col.arrange(DOWN, buff=0.22, aligned_edge=LEFT)
            cols = VGroup(rotor_col, stator_col).arrange(DOWN, buff=0.55, aligned_edge=LEFT)
            cols.move_to([3.3, 0.35, 0])
            self.play(LaggedStart(*[FadeIn(m, shift=LEFT * 0.15) for m in rotor_col], lag_ratio=0.25),
                      run_time=1.3)
            self.show_term("rotor", "the parts that turn: the c-ring and the central stalk")
            self.pace(beat, 0.78)
            self.play(LaggedStart(*[FadeIn(m, shift=LEFT * 0.15) for m in stator_col], lag_ratio=0.25),
                      run_time=1.3)
            self.show_term("stator", "the parts that hold still: head, peripheral stalk, subunit a")
            self.pace(beat, 0.88)
            hero2.stop_turning()
            self.play(FadeOut(cols), FadeOut(hero2), run_time=0.6)

            # pairs of synthases shape the cristae
            self.clear_citation()
            self.cite("Kühlbrandt, 2019")
            apex = np.array([0.0, 0.2, 0])
            slope = math.radians(48)
            run = 3.4
            ridge = VMobject().set_points_as_corners([
                apex + run * np.array([-math.cos(slope), -math.sin(slope), 0]), apex,
                apex + run * np.array([math.cos(slope), -math.sin(slope), 0])])
            ridge.set_stroke(PALETTE["lipid"], 12)
            pair = Group()
            for side in (-1, 1):
                s = self.molecule("synthase_hero", height=2.7)
                off = s.point("c_ring") - s.get_center()
                ang = side * -(PI / 2 - slope)
                s.rotate(ang)
                rot = np.array([[math.cos(ang), -math.sin(ang), 0], [math.sin(ang), math.cos(ang), 0],
                                [0, 0, 1]])
                foot = apex + 0.7 * np.array([side * math.cos(slope), -math.sin(slope), 0])
                s.move_to(foot - rot @ off)
                pair.add(s)
            crest = chip("pairs of synthases bend the membrane into the crista edge",
                         PALETTE["lipid"], font_size=20, text_color=BG)
            crest.move_to([0, -2.2, 0])
            self.play(Create(ridge), run_time=0.8)
            self.play(FadeIn(pair), FadeIn(crest), run_time=0.9)
            self.rest(beat)
        self.clear_citation()
        self.drop_term()
        self.play(FadeOut(VGroup(ridge, crest, header)), FadeOut(pair), run_time=0.7)

    # ------------------------------------------------------------------ 3
    def proton_turbine(self):
        header = self.section_card(3, "How Protons Turn the Rotor", "a ratchet driven by heat")
        text = N["proton_turbine"]
        with self.voiceover(text, spoken=say(text)) as beat:
            self.cite("Allegretti et al., 2015")
            fo = self.molecule("fo_closeup", height=4.2).move_to([-1.7, -0.35, 0])
            fo.start_turning(rate=0.6)
            self.play(FadeIn(fo), run_time=0.9)
            ring_tag = self.label_layer(fo, "c_ring", "c-ring", direction=UP, color=C["c_ring"],
                                        font_size=20)
            glu_tag = self.label_layer(fo, "glu", "glutamate", direction=LEFT,
                                       color=C["glu"], font_size=19)
            self.play(FadeIn(ring_tag), run_time=0.5)
            self.pace(beat, 0.06)
            self.play(FadeIn(glu_tag), run_time=0.6)
            facts = VGroup(
                chip("one glutamate per c subunit", C["glu"], font_size=19),
                chip("with a proton: neutral, can face lipid", C["proton"], font_size=19),
                chip("without: charged, cannot", C["glu"], font_size=19),
            ).arrange(DOWN, buff=0.28, aligned_edge=LEFT).move_to([4.0, 1.6, 0])
            self.play(FadeIn(facts[0], shift=LEFT * 0.15), run_time=0.6)
            self.play(FadeIn(facts[1], shift=LEFT * 0.15), run_time=0.6)
            self.pace(beat, 0.13)
            self.play(FadeIn(facts[2], shift=LEFT * 0.15), run_time=0.6)
            self.pace(beat, 0.17)
            a_tag = self.label_layer(fo, "sub_a", "subunit a", direction=RIGHT, color=C["sub_a"],
                                     font_size=20)
            arg_tag = self.label_layer(fo, "arg", "arginine", direction=DOWN, color=C["arg"],
                                       font_size=19)
            self.play(FadeOut(facts), FadeIn(a_tag), run_time=0.6)
            self.show_term("half-channel", "a water-filled path in subunit a that reaches only halfway")
            flat = chip("long helices lying almost flat", C["sub_a"], font_size=19)
            flat.move_to([4.3, 2.2, 0])
            self.play(FadeIn(flat), FadeIn(arg_tag), run_time=0.6)
            self.pace(beat, 0.24)
            fo.stop_turning()
            self.play(FadeOut(VGroup(ring_tag, glu_tag, a_tag, arg_tag, flat)), FadeOut(fo),
                      run_time=0.6)

            # the turbine, from above
            cc = np.array([-2.0, 0.05, 0])
            R = 1.3
            sites = []
            ring = VGroup()
            for p in range(8):
                ang = math.radians(22.5 + 45 * p)
                pos = cc + R * np.array([math.cos(ang), math.sin(ang), 0])
                disc = Circle(radius=0.38).set_fill(C["c_ring"], 0.88).set_stroke(BG, 2).move_to(pos)
                glu = Dot(radius=0.09, color=C["glu"]).move_to(cc + (R + 0.24) *
                                                              np.array([math.cos(ang), math.sin(ang), 0]))
                site = VGroup(disc, glu)
                site.glu = glu
                site.load = None
                sites.append(site)
                ring.add(site)
            at_pos = list(range(8))       # which site sits at each position; 0 is the exit
            a_x0 = cc[0] + R + 0.44
            a_box = RoundedRectangle(width=1.35, height=2.4, corner_radius=0.2)
            a_box.set_fill(C["sub_a"], 0.55).set_stroke(C["sub_a"], 2)
            a_box.move_to([a_x0 + 0.675, cc[1], 0])
            entry_y = cc[1] + R * math.sin(math.radians(-22.5))
            exit_y = cc[1] + R * math.sin(math.radians(22.5))
            entry_mouth = np.array([a_box.get_right()[0] - 0.05, a_box.get_bottom()[1] + 0.05, 0])
            exit_mouth = np.array([a_box.get_right()[0] - 0.05, a_box.get_top()[1] - 0.05, 0])
            entry_end = np.array([a_x0 + 0.12, entry_y, 0])
            exit_end = np.array([a_x0 + 0.12, exit_y, 0])

            def channel(p0, p1, color):
                d = p1 - p0
                n = np.array([-d[1], d[0], 0]) / np.linalg.norm(d)
                return Polygon(p0 + n * 0.16, p0 - n * 0.16, p1 - n * 0.06, p1 + n * 0.06) \
                    .set_fill(color, 0.9).set_stroke(width=0)

            ch_in = channel(entry_mouth, entry_end, C["ims"])
            ch_out = channel(exit_mouth, exit_end, C["matrix"])
            arg = VGroup(Dot(radius=0.12, color=C["arg"]),
                         Line(LEFT * 0.06, RIGHT * 0.06, stroke_width=3, color=BG),
                         Line(DOWN * 0.06, UP * 0.06, stroke_width=3, color=BG))
            arg.move_to([a_x0 + 0.2, cc[1], 0])
            in_tag = chip("half-channel from the intermembrane space", "#e8a87c", font_size=18)
            in_tag.next_to(a_box, DOWN, buff=0.25).align_to(a_box, LEFT)
            out_tag = chip("half-channel to the matrix", C["sub_a"], font_size=18)
            out_tag.next_to(a_box, UP, buff=0.25).align_to(a_box, LEFT)
            lipid_tag = chip("membrane lipid", PALETTE["lipid"], font_size=18, text_color=BG)
            lipid_tag.move_to(cc + LEFT * 2.45 + UP * 1.3)
            a_label = Text("a", font_size=30, weight=BOLD, color=INK).move_to(a_box.get_center() + RIGHT * 0.25)

            # most sites start loaded; the one facing the entry is empty
            for p in range(1, 7):
                s = sites[at_pos[p]]
                h = proton(0.1).move_to(s.glu)
                s.add(h)
                s.load = h
            exit_site = sites[at_pos[0]]
            h0 = proton(0.1).move_to(exit_site.glu)
            exit_site.add(h0)
            exit_site.load = h0

            self.play(FadeIn(ring), FadeIn(lipid_tag), run_time=1.0)
            self.play(FadeIn(a_box), FadeIn(a_label), FadeIn(ch_in), FadeIn(ch_out), FadeIn(arg),
                      run_time=0.9)
            self.play(FadeIn(in_tag), FadeIn(out_tag), run_time=0.6)
            self.pace(beat, 0.36)

            count = [0]
            counter = Text("protons through: 0", font_size=22, color=C["proton"]).move_to([4.5, 2.5, 0])
            angle_txt = Text("rotor turned: 0°", font_size=22, color=C["c_ring"]).move_to([4.5, 2.0, 0])
            self.play(FadeIn(counter), FadeIn(angle_txt), run_time=0.5)

            def load_entry(run=0.9):
                s = sites[at_pos[7]]
                h = proton(0.1).move_to(entry_mouth + DOWN * 0.35)
                self.add(h)
                path = VMobject().set_points_as_corners([h.get_center(), entry_mouth, entry_end,
                                                         s.glu.get_center()])
                self.play(MoveAlongPath(h, path), run_time=run)
                s.add(h)
                s.load = h
                self.play(Flash(s.glu, color=C["proton"], line_length=0.12, num_lines=8),
                          run_time=0.35)

            def unload_exit(run=0.9):
                s = sites[at_pos[0]]
                h = s.load
                if h is None:
                    return
                s.remove(h)
                s.load = None
                path = VMobject().set_points_as_corners([h.get_center(), exit_end, exit_mouth,
                                                         exit_mouth + UP * 0.4])
                self.play(MoveAlongPath(h, path), Indicate(arg, color="#ffffff", scale_factor=1.3),
                          run_time=run)
                self.play(FadeOut(h, shift=UP * 0.2), run_time=0.25)
                count[0] += 1

            def step(run=0.8):
                nonlocal at_pos
                self.play(Rotate(ring, -PI / 4, about_point=cc), run_time=run)
                at_pos = at_pos[1:] + at_pos[:1]
                turned = 45 * count[0]
                self.play(Transform(counter, Text(f"protons through: {count[0]}", font_size=22,
                                                  color=C["proton"]).move_to(counter)),
                          Transform(angle_txt, Text(f"rotor turned: {turned}°", font_size=22,
                                                    color=C["c_ring"]).move_to(angle_txt)),
                          run_time=0.3)

            load_entry(run=1.3)
            self.pace(beat, 0.43)
            unload_exit(run=1.2)
            # heat jiggles the ring both ways; only one way is allowed
            heat = chip("heat jostles the ring", MUTED, font_size=19, text_color=BG).move_to([4.7, 1.0, 0])
            self.play(FadeIn(heat), run_time=0.4)
            self.play(Rotate(ring, PI / 14, about_point=cc), run_time=0.45)
            empty = sites[at_pos[0]]
            nope = Cross(empty, stroke_color=PALETTE["bad"], stroke_width=5).scale(0.6)
            back_tag = chip("empty, charged: cannot enter lipid", PALETTE["bad"],
                            font_size=18).move_to([4.7, 0.45, 0])
            self.play(FadeIn(nope), FadeIn(back_tag), run_time=0.5)
            self.play(Rotate(ring, -PI / 14, about_point=cc), FadeOut(nope), run_time=0.45)
            self.pace(beat, 0.6)
            fwd_tag = chip("loaded, neutral: can", PALETTE["good"], font_size=18).move_to([4.7, -0.1, 0])
            self.play(FadeIn(fwd_tag), run_time=0.4)
            step(run=1.0)
            self.pace(beat, 0.68)
            self.play(FadeOut(VGroup(heat, back_tag, fwd_tag)), run_time=0.4)
            arg_note = chip("arginine (+) pushes protons off", C["arg"],
                            font_size=18).move_to([4.7, -0.1, 0])
            for k in range(7):
                load_entry(run=0.55)
                unload_exit(run=0.55)
                if k == 1:
                    self.play(FadeIn(arg_note), run_time=0.4)
                step(run=0.55)
                if k == 3:
                    self.pace(beat, 0.84)
            eight = chip("8 protons in, 8 out: one turn", ACCENT, font_size=22).move_to([4.6, 1.0, 0])
            self.play(FadeIn(eight, scale=1.1), run_time=0.6)
            self.pace(beat, 0.92)
            self.rest(beat, keep=0.4)
        self.clear_citation()
        self.drop_term()
        self.play(FadeOut(VGroup(ring, a_box, a_label, ch_in, ch_out, arg, in_tag, out_tag, lipid_tag,
                                 counter, angle_txt, arg_note, eight, header)), run_time=0.7)

    # ------------------------------------------------------------------ 4
    def binding_change(self):
        header = self.section_card(4, "Three Sites, One Shaft", "the binding change mechanism")
        text = N["binding_change"]
        cc = np.array([-2.3, -0.05, 0])
        r_in, r_out = 0.72, 1.85
        sectors = VGroup()
        beta_mid = {}
        for k in range(6):
            mid = PI / 2 + k * PI / 3
            sec = AnnularSector(inner_radius=r_in, outer_radius=r_out, angle=PI / 3 * 0.95,
                                start_angle=mid - PI / 6 * 0.95)
            is_beta = k % 2 == 0
            sec.set_fill(C["beta"] if is_beta else C["alpha"], 0.9 if is_beta else 0.75)
            sec.set_stroke(BG, 2).shift(cc)
            sectors.add(sec)
            if is_beta:
                beta_mid[k // 2] = mid
        # gamma: an off-centre cam, its lobe pointing at the tight site
        cam = VGroup(Circle(radius=0.42).set_fill(C["gamma"], 1).set_stroke(width=0),
                     Circle(radius=0.26).set_fill(C["gamma"], 1).set_stroke(width=0).shift(UP * 0.36))
        cam.move_to(cc).shift(UP * 0.12)
        cam_pivot = cc.copy()
        state_names = {"O": ("O  open", MUTED), "L": ("L  loose", C["adenosine"]),
                       "T": ("T  tight", PALETTE["highlight"])}
        states = {0: "T", 1: "L", 2: "O"}      # beta 0 at 90 deg, 1 at 210, 2 at 330

        def site_point(i, r):
            a = beta_mid[i]
            return cc + r * np.array([math.cos(a), math.sin(a), 0])

        def state_chip(i):
            label, color = state_names[states[i]]
            c = chip(label, color, font_size=18, text_color=BG)
            c.move_to(site_point(i, r_out + 0.42))
            return c

        with self.voiceover(text, spoken=say(text)) as beat:
            self.cite("Boyer, 1993")
            self.play(LaggedStart(*[FadeIn(s, scale=0.9) for s in sectors], lag_ratio=0.12),
                      run_time=1.3)
            ab = VGroup(chip("α", C["alpha"], font_size=20), chip("β", C["beta"], font_size=20))
            ab.arrange(RIGHT, buff=0.2).move_to([1.5, 2.45, 0])
            iface = chip("catalytic site: β/α interface, mostly on β", C["beta"], font_size=19)
            iface.next_to(ab, DOWN, buff=0.3).align_to(ab, LEFT)
            self.play(FadeIn(ab), FadeIn(iface), FadeIn(cam), run_time=0.9)
            self.pace(beat, 0.09)

            chips = {i: state_chip(i) for i in range(3)}
            ligands = {i: VGroup() for i in range(3)}
            ligands[1].add(adp_icon(1.25).move_to(site_point(1, 1.32) + UP * 0.1),
                           pi_icon(1.25).move_to(site_point(1, 1.32) + DOWN * 0.18))
            ligands[0].add(atp_icon(1.25).move_to(site_point(0, 1.3)))
            self.play(FadeIn(chips[2]), run_time=0.5)
            self.pace(beat, 0.14)
            self.play(FadeIn(chips[1]), FadeIn(ligands[1]), run_time=0.6)
            self.pace(beat, 0.18)
            self.play(FadeIn(chips[0]), FadeIn(ligands[0]), run_time=0.6)
            legend = VGroup(
                VGroup(adp_icon(), Text("ADP", font_size=18, color=INK)).arrange(RIGHT, buff=0.15),
                VGroup(pi_icon(), Text("phosphate", font_size=18, color=INK)).arrange(RIGHT, buff=0.15),
                VGroup(atp_icon(), Text("ATP", font_size=18, color=INK)).arrange(RIGHT, buff=0.15),
            ).arrange(DOWN, buff=0.18, aligned_edge=LEFT).move_to([5.4, -1.6, 0])
            self.play(FadeIn(legend), run_time=0.5)
            self.pace(beat, 0.25)

            made = [0]
            made_txt = Text("ATP made: 0", font_size=22, color=C["beta"]).move_to([4.2, 0.55, 0])
            self.play(FadeIn(made_txt), run_time=0.4)

            def turn(run=1.4):
                anims = [Rotate(cam, 2 * PI / 3, about_point=cam_pivot)]
                release, form, bind = None, None, None
                for i in range(3):
                    s = states[i]
                    if s == "T":                 # tight -> open: release the ATP
                        release = i
                    elif s == "L":               # loose -> tight: ATP forms
                        form = i
                    else:                        # open -> loose: ADP and phosphate bind
                        bind = i
                out_atp = ligands[release]
                anims.append(out_atp.animate.move_to(site_point(release, 3.1)).set_opacity(0))
                newly = atp_icon(1.25).move_to(site_point(form, 1.3))
                anims.append(Transform(ligands[form], newly))
                incoming = VGroup(adp_icon(1.25).move_to(site_point(bind, 3.0) + UP * 0.1),
                                  pi_icon(1.25).move_to(site_point(bind, 3.0) + DOWN * 0.18))
                self.add(incoming)
                anims.append(incoming.animate.shift(site_point(bind, 1.32) - site_point(bind, 3.0)))
                for i in range(3):
                    states[i] = {"T": "O", "L": "T", "O": "L"}[states[i]]
                new_chips = {i: state_chip(i) for i in range(3)}
                anims += [Transform(chips[i], new_chips[i]) for i in range(3)]
                self.play(*anims, run_time=run)
                self.play(Flash(ligands[form], color=PALETTE["highlight"], line_length=0.15),
                          run_time=0.35)
                self.remove(out_atp)
                ligands[release] = VGroup()
                ligands[bind] = incoming
                made[0] += 1
                self.play(Transform(made_txt, Text(f"ATP made: {made[0]}", font_size=22,
                                                   color=C["beta"]).move_to(made_txt)), run_time=0.3)

            turn(run=1.6)
            self.pace(beat, 0.33)
            energy = chip("energy goes into letting the ATP go", PALETTE["highlight"], font_size=19)
            energy.move_to([4.2, -0.25, 0])
            self.play(FadeIn(energy, shift=LEFT * 0.15), run_time=0.6)
            self.show_term("binding change mechanism",
                           "Boyer: each site cycles open, loose, tight; energy releases the ATP")
            self.pace(beat, 0.43)
            turn(run=1.4)
            self.pace(beat, 0.49)
            self.play(FadeOut(VGroup(sectors, cam, *chips.values(), *ligands.values(), ab, iface,
                                     legend, made_txt, energy)), run_time=0.7)

            # Walker's head: the snapshot
            self.clear_citation()
            self.cite("Abrahams et al., 1994")
            f1 = self.molecule("f1_bottom", height=5.0).move_to([-2.4, 0.15, 0])
            self.play(FadeIn(f1, scale=1.04), run_time=1.0)
            seen = chip("the head, seen from the membrane", MUTED, font_size=18, text_color=BG)
            seen.move_to([3.7, 2.55, 0])
            self.play(FadeIn(seen), run_time=0.4)
            self.pace(beat, 0.6)
            tp = self.label_layer(f1, "beta_tp", "βTP", color=C["beta"], font_size=20)
            dp = self.label_layer(f1, "beta_dp", "βDP", color=C["beta"], font_size=20)
            e = self.label_layer(f1, "beta_e", "βE", color=C["beta"], font_size=20)
            names = VGroup(chip("βTP  holds an ATP mimic", C["beta"], font_size=19),
                           chip("βDP  holds ADP", C["beta"], font_size=19),
                           chip("βE  empty, swung open", C["beta"], font_size=19))
            names.arrange(DOWN, buff=0.28, aligned_edge=LEFT).move_to([3.7, 1.2, 0])
            for tag, line in zip((tp, dp, e), names):
                self.play(FadeIn(tag), FadeIn(line, shift=LEFT * 0.15), run_time=0.6)
                self.wait(0.5)
            self.pace(beat, 0.75)
            g = self.label_layer(f1, "gamma", "γ", direction=DOWN, color=C["gamma"], font_size=20)
            lop = chip("γ: bent and lopsided", C["gamma"], font_size=19)
            lop.next_to(names, DOWN, buff=0.4).align_to(names, LEFT)
            self.play(FadeIn(g), FadeIn(lop), run_time=0.6)
            self.pace(beat, 0.86)
            step = Arc(radius=2.85, start_angle=PI / 2 + 0.3, angle=2 * PI / 3 - 0.6,
                       arc_center=f1.get_center(), stroke_width=5, color=ACCENT).add_tip(tip_length=0.2)
            step_tag = chip("120° per step", ACCENT, font_size=20)
            step_tag.next_to(lop, DOWN, buff=0.4).align_to(lop, LEFT)
            self.play(Create(step), FadeIn(step_tag), run_time=0.9)
            three = chip("one turn = 3 ATP", ACCENT, font_size=22)
            three.next_to(step_tag, DOWN, buff=0.3).align_to(step_tag, LEFT)
            self.play(FadeIn(three, scale=1.1), run_time=0.6)
            self.rest(beat)
        self.clear_citation()
        self.drop_term()
        self.play(FadeOut(VGroup(tp, dp, e, g, names, lop, step, step_tag, three, seen, header)),
                  FadeOut(f1), run_time=0.7)

    # ------------------------------------------------------------------ 5
    def watching_it_spin(self):
        header = self.section_card(5, "Watching It Spin", "the proof, under a microscope")
        text = N["watching_it_spin"]
        with self.voiceover(text, spoken=say(text)) as beat:
            self.cite("Noji et al., 1997")
            glass = Rectangle(width=6.0, height=0.28).set_fill("#9fc7e8", 0.35).set_stroke("#9fc7e8", 2)
            glass.move_to([-2.6, -2.1, 0])
            head = VGroup(*[RoundedRectangle(width=0.5, height=1.1, corner_radius=0.12)
                            .set_fill(C["beta"] if k % 2 == 0 else C["alpha"], 0.95).set_stroke(BG, 1.5)
                            for k in range(5)]).arrange(RIGHT, buff=0.02)
            head.next_to(glass, UP, buff=0.02)
            shaft = RoundedRectangle(width=0.2, height=1.5, corner_radius=0.08)
            shaft.set_fill(C["gamma"], 1).set_stroke(width=0).next_to(head, UP, buff=-0.25)
            fil = RoundedRectangle(width=5.6, height=0.12, corner_radius=0.05)
            fil.set_fill("#8dffb0", 1).set_stroke(width=0)
            fil.next_to(shaft, UP, buff=0.0).align_to(shaft, LEFT)
            tags = VGroup(
                chip("glass", "#9fc7e8", font_size=18, text_color=BG).next_to(glass, DOWN, buff=0.15),
                chip("3 α + 3 β only, no c-ring", C["beta"], font_size=18).next_to(head, RIGHT, buff=0.3),
                chip("γ", C["gamma"], font_size=18).next_to(shaft, LEFT, buff=0.15),
                chip("actin filament", "#8dffb0", font_size=18).next_to(fil, UP, buff=0.2),
            )
            tags[2].shift(UP * 0.25)
            self.play(FadeIn(glass), FadeIn(tags[0]), run_time=0.6)
            self.play(FadeIn(head, shift=DOWN * 0.2), FadeIn(tags[1]), run_time=0.8)
            self.play(GrowFromEdge(shaft, DOWN), FadeIn(tags[2]), run_time=0.6)
            self.pace(beat, 0.14)
            self.play(GrowFromEdge(fil, LEFT), FadeIn(tags[3]), run_time=0.8)
            self.pace(beat, 0.2)
            rev = chip("ATP → ADP + phosphate turns the shaft", C["phosphate"], font_size=19)
            rev.move_to([3.2, 2.4, 0])
            self.play(FadeIn(rev), run_time=0.6)
            self.pace(beat, 0.33)
            setup = VGroup(glass, head, shaft, fil)
            self.play(FadeOut(tags), FadeOut(rev), run_time=0.4)
            self.play(setup.animate.scale(0.5).move_to([4.6, 0.6, 0]), run_time=0.8)

            # the stepping trace, drawn as the filament turns
            ax = Axes(x_range=[0, 12, 2], y_range=[0, 720, 120], x_length=6.4, y_length=3.7,
                      tips=False, axis_config={"stroke_color": MUTED, "stroke_width": 2})
            ax.move_to([-2.6, -0.2, 0])
            ylabels = VGroup(*[Text(f"{d}°", font_size=18, color=MUTED)
                               .next_to(ax.c2p(0, d), LEFT, buff=0.15) for d in (120, 360, 600)])
            xl = Text("time", font_size=20, color=MUTED).next_to(ax.x_axis, DOWN, buff=0.2)
            yl = Text("angle", font_size=20, color=MUTED).next_to(ax.y_axis, UP, buff=0.15)
            self.play(Create(ax), FadeIn(ylabels), FadeIn(xl), FadeIn(yl), run_time=1.0)
            view = Circle(radius=1.05).set_fill("#0a0d13", 1).set_stroke("#3a4256", 2).move_to([4.6, -1.7, 0])
            vc = view.get_center()
            vhead = f1_icon(0.2).move_to(vc)
            vfil = RoundedRectangle(width=0.95, height=0.08, corner_radius=0.04)
            vfil.set_fill("#8dffb0", 1).set_stroke(width=0).move_to(vc + RIGHT * 0.5)
            self.play(FadeIn(view), FadeIn(vhead), FadeIn(vfil), run_time=0.6)
            rng = random.Random(4)
            tcur, angle = 0.0, 0
            trace = VGroup()
            for k in range(6):
                dwell = rng.uniform(1.0, 1.9)
                flat = Line(ax.c2p(tcur, angle), ax.c2p(tcur + dwell, angle),
                            stroke_width=4, color="#8dffb0")
                trace.add(flat)
                self.play(Create(flat), run_time=0.45)
                tcur += dwell
                rise = Line(ax.c2p(tcur, angle), ax.c2p(tcur + 0.1, angle + 120),
                            stroke_width=4, color="#8dffb0")
                trace.add(rise)
                self.play(Create(rise), Rotate(vfil, 2 * PI / 3, about_point=vc), run_time=0.3)
                tcur += 0.1
                angle += 120
                if k == 1:
                    self.pace(beat, 0.5)
            steps_tag = chip("120° steps, one ATP each", "#8dffb0", font_size=20)
            steps_tag.move_to([-2.6, 2.35, 0])
            self.play(FadeIn(steps_tag), run_time=0.6)
            self.pace(beat, 0.6)

            # one step, magnified
            self.clear_citation()
            self.cite("Yasuda et al., 2001")
            inset = Rectangle(width=3.3, height=2.2).set_fill(PANEL, 0.96).set_stroke(ACCENT, 2)
            inset.move_to([-1.2, -0.2, 0])
            o = inset.get_corner(DL) + np.array([0.35, 0.35, 0])
            u = 0.012
            stair = VMobject().set_points_as_corners([
                o, o + [0.6, 0, 0], o + [0.68, 90 * u, 0], o + [1.6, 90 * u, 0],
                o + [1.66, 120 * u, 0], o + [2.6, 120 * u, 0]]).set_stroke(ACCENT, 4)
            s90 = Text("90°", font_size=20, color=ACCENT).next_to(o + [0.66, 45 * u, 0], RIGHT, buff=0.08)
            s30 = Text("30°", font_size=20, color=ACCENT).next_to(o + [1.64, 105 * u, 0], RIGHT, buff=0.08)
            self.play(FadeIn(inset), run_time=0.4)
            self.play(Create(stair), run_time=1.0)
            self.play(FadeIn(s90), FadeIn(s30), run_time=0.5)
            bead = chip("a gold bead and a faster camera", MUTED, font_size=18, text_color=BG)
            bead.next_to(inset, UP, buff=0.2)
            self.play(FadeIn(bead), run_time=0.5)
            self.pace(beat, 0.72)
            drive = chip("ATP binding drives the 90°", ACCENT, font_size=19)
            drive.next_to(inset, DOWN, buff=0.2)
            self.play(FadeIn(drive), run_time=0.5)
            self.pace(beat, 0.78)
            self.clear_citation()
            self.play(FadeOut(VGroup(ax, ylabels, xl, yl, steps_tag, inset, stair, s90, s30, bead,
                                     drive, view, vhead, vfil, setup, trace)), run_time=0.7)

            # one machine, two directions
            spend = VGroup(Arc(radius=0.55, start_angle=0.3, angle=1.6 * PI, stroke_width=6,
                               color=C["phosphate"]).add_tip(tip_length=0.2),
                           chip("spend ATP: turns one way", C["phosphate"], font_size=20))
            spend[1].next_to(spend[0], RIGHT, buff=0.35)
            make = VGroup(Arc(radius=0.55, start_angle=PI - 0.3, angle=-1.6 * PI, stroke_width=6,
                              color=C["proton"]).add_tip(tip_length=0.2),
                          chip("push protons: turns back, makes ATP", C["proton"], font_size=20))
            make[1].next_to(make[0], RIGHT, buff=0.35)
            both = VGroup(spend, make).arrange(DOWN, buff=0.6, aligned_edge=LEFT).move_to([0, 0.5, 0])
            self.play(FadeIn(spend, shift=UP * 0.15), run_time=0.7)
            self.play(FadeIn(make, shift=UP * 0.15), run_time=0.7)
            self.pace(beat, 0.92)
            nobel = chip("Nobel Prize in Chemistry, 1997: Boyer and Walker", ACCENT, font_size=20)
            nobel.next_to(both, DOWN, buff=0.6)
            self.play(FadeIn(nobel, scale=1.05), run_time=0.7)
            self.rest(beat)
        self.play(FadeOut(VGroup(both, nobel, header)), run_time=0.7)

    # ------------------------------------------------------------------ 6
    def exchange_rate(self):
        header = self.section_card(6, "The Exchange Rate", "protons per ATP")
        text = N["exchange_rate"]
        with self.voiceover(text, spoken=say(text)) as beat:
            three = chip("one turn = 3 ATP: three catalytic sites", C["beta"], font_size=21)
            three.move_to([0, 2.45, 0])
            self.play(FadeIn(three, shift=DOWN * 0.15), run_time=0.7)
            self.pace(beat, 0.08)
            rings = Group()
            specs = [(8, "8 · cow and human mitochondria", "Watt et al., 2010"),
                     (10, "10 · yeast", "Stock et al., 1999"),
                     (15, "up to 15 · bacteria, chloroplasts", None)]
            xs = (-4.3, -0.6, 3.6)
            groups = []
            for (n, label, _), x in zip(specs, xs):
                icon = c_ring_icon(n, r=0.2 if n < 15 else 0.17).move_to([x, 0.75, 0])
                num = Text(str(n), font_size=34, weight=BOLD, color=INK).move_to(icon)
                cap = Text(label, font_size=19, color=MUTED).next_to(icon, DOWN, buff=0.3)
                groups.append(VGroup(icon, num, cap))
            self.cite("Stock et al., 1999")
            self.play(FadeIn(groups[1], shift=UP * 0.15), run_time=0.8)
            self.pace(beat, 0.17)
            self.play(FadeIn(groups[2], shift=UP * 0.15), run_time=0.8)
            self.pace(beat, 0.22)
            self.clear_citation()
            self.cite("Watt et al., 2010")
            self.play(FadeIn(groups[0], shift=UP * 0.15), run_time=0.8)
            self.play(Indicate(groups[0], color=ACCENT, scale_factor=1.08), run_time=0.8)
            self.pace(beat, 0.3)

            sums = VGroup(
                body("8 protons per turn  ÷  3 ATP per turn  =  2.7 protons per ATP", 26),
                body("+ 1 proton to bring phosphate in and swap ATP out", 24, color=MUTED),
                body("≈ 3.7 protons for every ATP an animal cell makes", 26, color=ACCENT,
                     weight=BOLD),
            ).arrange(DOWN, buff=0.3).move_to([0, -1.9, 0])
            for i, line in enumerate(sums):
                self.play(FadeIn(line, shift=UP * 0.1), run_time=0.8)
                self.pace(beat, 0.38 + 0.07 * i)
            gear = chip("a smaller ring: each ATP is cheaper in protons", C["c_ring"], font_size=20)
            gear.next_to(groups[0], UP, buff=0.3).shift(RIGHT * 1.6)
            self.play(FadeIn(gear), FadeOut(three), run_time=0.6)
            self.pace(beat, 0.58)
            self.clear_citation()
            self.play(FadeOut(VGroup(*groups, sums, gear)), run_time=0.7)

            # the recap: every part, named once more, on the moving machine
            m = self.molecule("rotor_turning", height=6.0).move_to([-0.4, -0.1, 0])
            m.start_turning(rate=0.6)
            self.play(FadeIn(m), run_time=0.8)
            rotor_tags = [
                self.label_layer(m, "c_ring", "c-ring", direction=RIGHT, color=C["c_ring"], font_size=20),
                self.label_layer(m, "gamma", "γ gamma", direction=RIGHT, color=C["gamma"], font_size=20),
                self.label_layer(m, "foot", "δ + ε", direction=RIGHT, color=C["foot"], font_size=20),
            ]
            rotor_head = Text("ROTOR", font_size=24, weight=BOLD, color=C["c_ring"]).move_to([4.6, 2.6, 0])
            self.play(FadeIn(rotor_head), run_time=0.4)
            for tag in rotor_tags:
                self.play(FadeIn(tag), run_time=0.5)
                self.wait(0.6)
            self.pace(beat, 0.74)
            stator_tags = [
                self.label_layer(m, "beta", "α₃β₃ head", direction=LEFT,
                                 color=C["beta"], font_size=20),
                self.label_layer(m, "oscp", "OSCP", direction=LEFT, color=C["oscp"], font_size=20),
                self.label_layer(m, "stalk", "peripheral stalk", direction=LEFT, color=C["stalk"],
                                 font_size=20),
                self.label_layer(m, "sub_a", "subunit a", direction=LEFT, color=C["sub_a"], font_size=20),
            ]
            stator_head = Text("STATOR", font_size=24, weight=BOLD, color=C["sub_a"]).move_to([-5.2, 2.6, 0])
            self.play(FadeIn(stator_head), run_time=0.4)
            for tag in stator_tags:
                self.play(FadeIn(tag), run_time=0.5)
                self.wait(0.45)
            self.pace(beat, 0.87)
            self.play(FadeOut(VGroup(*rotor_tags, *stator_tags, rotor_head, stator_head)),
                      m.animate.move_to([-3.6, -0.1, 0]), run_time=0.9)
            chain = VGroup(chip("protons turn the ring", C["proton"], font_size=22),
                           chip("the ring turns the shaft", C["gamma"], font_size=22),
                           chip("the shaft squeezes out ATP", C["beta"], font_size=22))
            chain.arrange(DOWN, buff=0.55, aligned_edge=LEFT).move_to([2.4, 0.2, 0])
            arrows = VGroup(*[Arrow(chain[i].get_bottom(), chain[i + 1].get_top(), buff=0.08,
                                    stroke_width=3, color=MUTED, max_tip_length_to_length_ratio=0.3)
                              for i in range(2)])
            self.play(FadeIn(chain[0], shift=LEFT * 0.15), run_time=0.6)
            self.pace(beat, 0.92)
            self.play(GrowArrow(arrows[0]), FadeIn(chain[1], shift=LEFT * 0.15), run_time=0.6)
            self.pace(beat, 0.96)
            self.play(GrowArrow(arrows[1]), FadeIn(chain[2], shift=LEFT * 0.15), run_time=0.6)
            self.rest(beat, keep=0.3)
        m.stop_turning()
        self.play(FadeOut(VGroup(chain, arrows, header)), FadeOut(m), run_time=0.8)

    # ------------------------------------------------------------------ outro
    def outro(self):
        self.chapter("What next?")
        card = self.outro_card(accent=ACCENT)   # the channel's sign-off plays silent
        self.wait(2.4)
        self.play(FadeOut(card), run_time=0.8)
