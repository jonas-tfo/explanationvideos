"""Starter scene for network-graph explainers.

Smoke test:
    manim -ql network_graph_scene.py NetworkGraphExplainer

Structure (one idea per beat):
    1. Title card
    2. Current graph: cluttered, low-signal edges
    3. Highlight high-signal bridges and warm-path nodes
    4. Optimized graph: prune clutter, keep the bridges
    5. Takeaway card

Edit NODES / EDGES / BRIDGES / WARM_PATH to fit your story.
"""

from manim import (
    BLUE_C,
    GREY_B,
    GREY_D,
    ORANGE,
    UP,
    WHITE,
    YELLOW,
    Create,
    FadeIn,
    FadeOut,
    Graph,
    Indicate,
    LaggedStart,
    Scene,
    Text,
    VGroup,
    Write,
    config,
)

config.background_color = "#0f1117"

NODES = list(range(1, 13))
CLUSTER_A = [1, 2, 3, 4, 5]
CLUSTER_B = [8, 9, 10, 11, 12]
BRIDGE_NODES = [6, 7]

EDGES = [
    # cluster A
    (1, 2), (1, 3), (2, 3), (3, 4), (4, 5), (2, 5),
    # cluster B
    (8, 9), (9, 10), (10, 11), (11, 12), (8, 12), (9, 11),
    # bridges
    (5, 6), (6, 7), (7, 8),
    # low-signal clutter
    (1, 10), (2, 12), (3, 9), (4, 11), (1, 7), (12, 6),
]
BRIDGES = [(5, 6), (6, 7), (7, 8)]
CLUTTER = [(1, 10), (2, 12), (3, 9), (4, 11), (1, 7), (12, 6)]
WARM_PATH = [3, 4, 5, 6, 7, 8]
TARGET_CLUSTER = CLUSTER_B


def title_card(text: str, sub: str | None = None) -> VGroup:
    title = Text(text, font_size=48, weight="BOLD", color=WHITE)
    group = VGroup(title)
    if sub:
        subtitle = Text(sub, font_size=26, color=GREY_B).next_to(title, direction=-UP, buff=0.3)
        group.add(subtitle)
    return group


class NetworkGraphExplainer(Scene):
    def construct(self):
        # 1. Title
        card = title_card("Signal over noise", "Why a few bridges matter more than many follows")
        self.play(Write(card[0]), FadeIn(card[1:], shift=UP * 0.2))
        self.wait(1)
        self.play(FadeOut(card))

        # 2. Current graph
        graph = Graph(
            NODES,
            EDGES,
            layout="kamada_kawai",
            layout_scale=3.2,
            vertex_config={"radius": 0.14, "color": GREY_B},
            edge_config={"stroke_color": GREY_D, "stroke_width": 2},
        )
        label = Text("Current graph", font_size=30, color=GREY_B).to_edge(UP)
        self.play(FadeIn(label), Create(graph), run_time=2.5)
        self.wait(0.5)

        # 3. Highlight bridges + warm path
        self.play(
            *[graph.edges[e].animate.set_stroke(ORANGE, width=5) for e in BRIDGES],
            *[graph.vertices[v].animate.set_color(ORANGE) for v in BRIDGE_NODES],
            label.animate.become(Text("High-signal bridges", font_size=30, color=ORANGE).to_edge(UP)),
        )
        self.play(
            LaggedStart(*[Indicate(graph.vertices[v], color=YELLOW) for v in WARM_PATH], lag_ratio=0.2)
        )
        self.play(*[graph.vertices[v].animate.set_color(BLUE_C) for v in TARGET_CLUSTER])
        self.wait(0.5)

        # 4. Prune clutter
        self.play(
            *[FadeOut(graph.edges[e]) for e in CLUTTER],
            label.animate.become(Text("Optimized graph", font_size=30, color=WHITE).to_edge(UP)),
            run_time=1.5,
        )
        self.wait(1)

        # 5. Takeaway
        self.play(FadeOut(graph), FadeOut(label))
        takeaway = Text("Fewer edges. Shorter warm paths.", font_size=40, color=WHITE)
        self.play(Write(takeaway))
        self.wait(1.5)
