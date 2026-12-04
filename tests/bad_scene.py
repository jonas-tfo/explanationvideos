"""Fixture with three deliberate defects; the audit must find all three."""
from manim import *
from explainer.scene import ExplainerScene

config.background_color = "#0f1117"

class Explainer(ExplainerScene):
    def construct(self):
        # defect 1: pushed off the right edge
        wide = Text("this line hangs off the edge", font_size=40).shift(RIGHT * 5)
        self.add(wide); self.wait(0.1); self.remove(wide)

        # defect 2: two texts stacked on each other
        a = Text("alpha label", font_size=36).move_to(ORIGIN)
        b = Text("beta label", font_size=36).move_to(ORIGIN + RIGHT * 0.3)
        self.add(a, b); self.wait(0.1); self.remove(a, b)

        # defect 3: label escapes the shape it should sit in
        box = Rectangle(width=2, height=1).move_to(ORIGIN)
        label = Text("much wider than its box", font_size=28).move_to(box)
        self.add(box, label); self.require_inside(label, box); self.wait(0.1)
