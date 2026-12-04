"""Explainer: how modern protein design workflows work.

Core visual thesis: protein design has become a generative pipeline — specify a
target, generate a backbone, design a sequence for it, then predict the structure
back and keep only designs that fold to what you asked for.

Smoke test:
    manim -ql protein_design_scene.py ProteinDesignWorkflow
Final:
    manim -qh protein_design_scene.py ProteinDesignWorkflow
"""

from manim import (
    BLUE_B,
    BLUE_D,
    DOWN,
    GREEN_B,
    GREY_B,
    GREY_D,
    LEFT,
    ORANGE,
    RIGHT,
    TEAL_B,
    UP,
    WHITE,
    YELLOW,
    Arrow,
    Circle,
    Create,
    FadeIn,
    FadeOut,
    GrowArrow,
    Line,
    Polygon,
    Rectangle,
    Succession,
    Text,
    Transform,
    VGroup,
    Write,
    config,
)
from explainer.scene import ExplainerScene

config.background_color = "#0f1117"

ACCENT = ORANGE
STAGE_COLORS = [BLUE_B, TEAL_B, GREEN_B, YELLOW]


def helix(turns: int = 5, color=BLUE_B, height: float = 2.2, width: float = 0.5) -> VGroup:
    """A cheap alpha-helix glyph: stacked ellipse-ish arcs. Reads as a helix at speed."""
    from manim import Arc, PI

    arcs = VGroup()
    step = height / (turns * 2)
    for i in range(turns * 2):
        arc = Arc(radius=width, start_angle=0, angle=PI, color=color, stroke_width=5)
        arc.rotate(PI if i % 2 else 0)
        arc.stretch_to_fit_height(step * 1.6)
        arc.move_to(DOWN * (height / 2) + UP * step * i)
        arcs.add(arc)
    return arcs


def stage_box(label: str, tool: str, color) -> VGroup:
    box = Rectangle(width=2.6, height=1.25, color=color, stroke_width=3)
    box.set_fill(color, opacity=0.08)
    name = Text(label, font_size=22, color=WHITE, weight="BOLD")
    sub = Text(tool, font_size=16, color=GREY_B)
    text = VGroup(name, sub).arrange(DOWN, buff=0.12).move_to(box)
    return VGroup(box, text)


class ProteinDesignWorkflow(ExplainerScene):
    voice = "Hugh"

    def construct(self):
        self.beat_title()
        self.beat_spec()
        self.beat_pipeline()
        self.beat_filter()
        self.beat_loop()

    # 1 ---------------------------------------------------------------- title
    def beat_title(self):
        title = Text("How modern protein design works", font_size=46, weight="BOLD", color=WHITE)
        sub = Text("generate, design, verify, repeat", font_size=26, color=GREY_B)
        VGroup(title, sub).arrange(DOWN, buff=0.35)

        with self.voiceover(
            "For decades, building a new protein meant mutating one that already existed. "
            "Today the workflow runs the other way around."
        ) as beat:
            self.play(Write(title), run_time=min(2.0, beat.duration * 0.5))
            self.play(FadeIn(sub, shift=UP * 0.2), run_time=0.8)
        self.play(FadeOut(title), FadeOut(sub), run_time=0.6)

    # 2 ------------------------------------------------------------ the spec
    def beat_spec(self):
        heading = Text("Start from the function you want", font_size=30, color=WHITE).to_edge(UP)

        target = Circle(radius=0.9, color=GREY_B, stroke_width=3).set_fill(GREY_D, opacity=0.5)
        target_label = Text("target site", font_size=20, color=GREY_B).next_to(target, DOWN, buff=0.25)
        target_group = VGroup(target, target_label).shift(LEFT * 3.2)

        spec_lines = [
            "bind this epitope",
            "hold this geometry",
            "stay folded at 60 °C",
        ]
        specs = VGroup(*[Text(f"— {s}", font_size=24, color=WHITE) for s in spec_lines])
        specs.arrange(DOWN, aligned_edge=LEFT, buff=0.35).shift(RIGHT * 1.6)

        with self.voiceover(
            "It starts with a specification, not a sequence. Bind this site. Hold this geometry. "
            "Survive this temperature. The design problem is to find a protein that satisfies it."
        ):
            self.play(FadeIn(heading), run_time=0.6)
            self.play(Create(target), FadeIn(target_label), run_time=1.0)
            self.play(
                Succession(*[FadeIn(line, shift=RIGHT * 0.2) for line in specs], lag_ratio=0.9),
                run_time=2.4,
            )
        self.play(FadeOut(heading), FadeOut(target_group), FadeOut(specs), run_time=0.6)

    # 3 -------------------------------------------------------- the pipeline
    def beat_pipeline(self):
        heading = Text("The generative pipeline", font_size=30, color=WHITE).to_edge(UP)
        stages = VGroup(
            stage_box("Backbone", "RFdiffusion", STAGE_COLORS[0]),
            stage_box("Sequence", "ProteinMPNN", STAGE_COLORS[1]),
            stage_box("Structure", "AlphaFold / ESMFold", STAGE_COLORS[2]),
            stage_box("Filter", "pAE, pLDDT, RMSD", STAGE_COLORS[3]),
        ).arrange(RIGHT, buff=0.55).scale(0.92).shift(DOWN * 0.3)

        arrows = VGroup(*[
            Arrow(stages[i].get_right(), stages[i + 1].get_left(), buff=0.1,
                  stroke_width=3, max_tip_length_to_length_ratio=0.25, color=GREY_B)
            for i in range(len(stages) - 1)
        ])

        self.play(FadeIn(heading), run_time=0.5)

        with self.voiceover(
            "First, a diffusion model hallucinates a backbone: a three-dimensional shape with no "
            "amino acids in it yet, shaped to present the site you asked for."
        ):
            self.play(FadeIn(stages[0]), run_time=0.8)
            glyph = helix(color=STAGE_COLORS[0]).scale(0.55).next_to(stages[0], UP, buff=0.5)
            self.play(Create(glyph), run_time=1.5)
            self.glyph = glyph

        with self.voiceover(
            "Then an inverse-folding model reads that shape and writes a sequence likely to fold "
            "into it. Backbone first, sequence second — the opposite of how nature is usually read."
        ):
            self.play(GrowArrow(arrows[0]), FadeIn(stages[1]), run_time=1.0)
            seq = Text("M K V L I A E D G ...", font_size=22, color=STAGE_COLORS[1], font="Menlo")
            seq.next_to(stages[1], UP, buff=0.5)
            self.play(Transform(self.glyph, seq), run_time=1.4)

        with self.voiceover(
            "That sequence then goes through a structure predictor, run as a check: fold it from "
            "scratch and see whether it lands back on the shape you designed."
        ):
            self.play(GrowArrow(arrows[1]), FadeIn(stages[2]), run_time=1.0)
            folded = helix(color=STAGE_COLORS[2]).scale(0.55).next_to(stages[2], UP, buff=0.5)
            self.play(Transform(self.glyph, folded), run_time=1.4)

        with self.voiceover(
            "Confidence scores and the deviation from the intended structure decide what survives. "
            "Almost everything is thrown away here, and that is the point."
        ):
            self.play(GrowArrow(arrows[2]), FadeIn(stages[3]), run_time=1.0)
            check = Text("RMSD < 2 Å", font_size=22, color=STAGE_COLORS[3])
            check.next_to(stages[3], UP, buff=0.5)
            self.play(Transform(self.glyph, check), run_time=1.0)

        self.pipeline = VGroup(heading, stages, arrows, self.glyph)
        self.play(FadeOut(self.pipeline), run_time=0.6)

    # 4 ----------------------------------------------------------- the funnel
    def beat_filter(self):
        heading = Text("Compute is cheap, pipetting is not", font_size=30, color=WHITE).to_edge(UP)
        funnel = Polygon(
            [-3.0, 1.6, 0], [3.0, 1.6, 0], [0.55, -1.7, 0], [-0.55, -1.7, 0],
            color=GREY_B, stroke_width=3,
        ).set_fill(BLUE_D, opacity=0.12)

        # font size shrinks with the funnel so no tier label overruns the walls
        tiers = [
            ("10⁵ designs generated", 1.05, WHITE, 24),
            ("10³ pass the filters", 0.05, STAGE_COLORS[3], 20),
            ("~10² ordered", -0.95, GREEN_B, 17),
        ]
        labels = VGroup()
        for text, y, color, size in tiers:
            t = Text(text, font_size=size, color=color).move_to([0, y, 0])
            labels.add(t)

        hit = Text("a handful bind", font_size=24, color=ACCENT, weight="BOLD")
        hit.next_to(funnel, DOWN, buff=0.4)

        with self.voiceover(
            "Because generating a candidate costs a GPU-second and testing one costs a week, "
            "the pipeline is built as a funnel. Hundreds of thousands of designs in silico, "
            "a few hundred ever made, and a handful that actually work."
        ):
            self.play(FadeIn(heading), Create(funnel), run_time=1.2)
            self.play(
                Succession(*[FadeIn(line, shift=DOWN * 0.15) for line in labels], lag_ratio=0.9),
                run_time=2.4,
            )
            self.play(FadeIn(hit, scale=1.2), run_time=0.8)

        self.play(FadeOut(heading), FadeOut(funnel), FadeOut(labels), FadeOut(hit), run_time=0.6)

    # 5 ------------------------------------------------------------- the loop
    def beat_loop(self):
        nodes = VGroup(
            *[
                VGroup(
                    Circle(radius=0.62, color=c, stroke_width=3).set_fill(c, opacity=0.1),
                    Text(t, font_size=18, color=WHITE),
                )
                for t, c in [
                    ("design", STAGE_COLORS[0]),
                    ("predict", STAGE_COLORS[2]),
                    ("assay", GREEN_B),
                    ("retrain", ACCENT),
                ]
            ]
        )
        positions = [LEFT * 3.6, LEFT * 1.2, RIGHT * 1.2, RIGHT * 3.6]
        for node, pos in zip(nodes, positions):
            node.move_to(pos)
            node[1].move_to(node[0])

        links = VGroup(*[
            Arrow(nodes[i][0].get_right(), nodes[i + 1][0].get_left(), buff=0.08,
                  stroke_width=3, max_tip_length_to_length_ratio=0.3, color=GREY_B)
            for i in range(3)
        ])
        feedback = Line(
            nodes[3][0].get_bottom() + DOWN * 0.1,
            nodes[0][0].get_bottom() + DOWN * 0.1,
            color=ACCENT, stroke_width=3,
        ).shift(DOWN * 0.8)
        feedback_in = Line(nodes[3][0].get_bottom(), feedback.get_right(), color=ACCENT, stroke_width=3)
        feedback_out = Arrow(feedback.get_left(), nodes[0][0].get_bottom(), buff=0.0,
                             color=ACCENT, stroke_width=3, max_tip_length_to_length_ratio=0.3)
        feedback_label = Text("measured binders become training data", font_size=20, color=ACCENT)
        feedback_label.next_to(feedback, DOWN, buff=0.25)

        with self.voiceover(
            "And the wet-lab results do not just grade the model, they feed it. Every measured "
            "binder and every failure becomes training data for the next round."
        ):
            self.play(
                Succession(*[FadeIn(n, scale=1.1) for n in nodes], lag_ratio=0.7),
                run_time=1.8,
            )
            self.play(Succession(*[GrowArrow(a) for a in links], lag_ratio=0.8), run_time=1.2)
            self.play(Create(feedback_in), Create(feedback), Create(feedback_out), run_time=1.0)
            self.play(FadeIn(feedback_label), run_time=0.6)

        loop = VGroup(nodes, links, feedback, feedback_in, feedback_out, feedback_label)

        with self.voiceover(
            "That loop is the real shift. Protein design stopped being a craft and became a "
            "search problem with a fast simulator and a slow oracle."
        ):
            self.play(loop.animate.scale(0.75).shift(UP * 1.1), run_time=1.0)
            closing = Text("a fast simulator, a slow oracle", font_size=34, color=WHITE, weight="BOLD")
            closing.shift(DOWN * 2.1)
            self.play(Write(closing), run_time=1.6)
            self.closing = closing
        self.wait(0.8)
