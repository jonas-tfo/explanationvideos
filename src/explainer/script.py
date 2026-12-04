"""The script data model: a structured episode, not a flat list of beats.

Shape is enforced in code rather than requested in a prompt, so every episode
has the same spine:

    intro  ->  sections (2..6, each a chapter)  ->  outro (channel CTA)

The model supplies the hook, the sections and suggested next topics. The outro
wording comes from the channel config so the sign-off is identical every episode.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

from .channel import Channel
from .research import Reference, Research, validate_citations


@dataclass
class Section:
    id: str
    heading: str
    narration: str
    visual: str
    cites: list[str] = field(default_factory=list)


@dataclass
class Script:
    title: str
    thesis: str
    hook: str                      # intro narration
    intro_visual: str
    sections: list[Section]
    outro: str                     # from the channel template
    next_topics: list[str] = field(default_factory=list)
    dropped_citations: list[str] = field(default_factory=list)

    # -- construction ------------------------------------------------------
    @classmethod
    def from_dict(cls, d: dict, channel: Channel, research: Research | None = None) -> "Script":
        known = research.by_id() if research else {}
        sections, dropped = [], []
        for i, s in enumerate(d.get("sections", []), 1):
            cites, bad = validate_citations(list(s.get("cites", []) or []), known)
            dropped.extend(bad)
            sections.append(Section(
                id=str(s.get("id") or f"section_{i}"),
                heading=" ".join(str(s.get("heading", "")).split())[:60],
                narration=" ".join(str(s.get("narration", "")).split()),
                visual=str(s.get("visual", "")).strip(),
                cites=cites,
            ))
        if not sections:
            raise ValueError("script contained no sections")

        intro = d.get("intro") or {}
        next_topics = [str(t) for t in (d.get("next_topics") or [])][:3]
        return cls(
            title=" ".join(str(d.get("title", "Explainer")).split()),
            thesis=" ".join(str(d.get("thesis", "")).split()),
            hook=" ".join(str(intro.get("narration", "")).split()),
            intro_visual=str(intro.get("visual", "")).strip(),
            sections=sections,
            outro=channel.outro_narration(next_topics),
            next_topics=next_topics,
            dropped_citations=dropped,
        )

    # -- views -------------------------------------------------------------
    @property
    def cited_ids(self) -> list[str]:
        out: list[str] = []
        for s in self.sections:
            for c in s.cites:
                if c not in out:
                    out.append(c)
        return out

    def references(self, research: Research | None) -> list[Reference]:
        """Cited references first, then the rest — all of them belong in the description."""
        if not research:
            return []
        known = research.by_id()
        cited = [known[c] for c in self.cited_ids if c in known]
        rest = [r for r in research.references if r.id not in self.cited_ids]
        return cited + rest

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)

    def as_brief(self, research: Research | None = None) -> str:
        """The build order handed to the codegen model."""
        known = research.by_id() if research else {}
        lines = [
            f"TITLE: {self.title}",
            f"THESIS: {self.thesis}",
            "",
            "CHAPTER 1 — Introduction (chapter label: \"Introduction\")",
            f"  narration: {self.hook}",
            f"  visual:    {self.intro_visual or 'title card with the episode title'}",
            "",
        ]
        for i, s in enumerate(self.sections, 2):
            lines.append(f'CHAPTER {i} — {s.heading} (chapter label: "{s.heading}")')
            lines.append(f"  narration: {s.narration}")
            lines.append(f"  visual:    {s.visual}")
            for c in s.cites:
                ref = known.get(c)
                if ref:
                    lines.append(f'  cite:      self.cite("{ref.short()}")')
            lines.append("")
        lines += [
            f'CHAPTER {len(self.sections) + 2} — Outro (chapter label: "What next?")',
            f"  narration: {self.outro}",
            "  visual:    the channel call-to-action card (see the outro helper)",
            "",
        ]
        return "\n".join(lines)
