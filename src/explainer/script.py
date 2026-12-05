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
class Term:
    """One word a viewer should leave able to use, with what it means."""
    term: str
    meaning: str


def parse_glossary(raw) -> list[Term]:
    """Accept [{"term", "meaning"}] or {"term": "meaning"}; drop anything half-filled."""
    items = raw.items() if isinstance(raw, dict) else (
        (i.get("term", ""), i.get("meaning", "")) for i in (raw or []) if isinstance(i, dict))
    out, seen = [], set()
    for term, meaning in items:
        term, meaning = " ".join(str(term).split()), " ".join(str(meaning).split())
        if term and meaning and term.lower() not in seen:
            seen.add(term.lower())
            out.append(Term(term, meaning))
    return out[:16]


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
    kicker: str = ""
    thumbnail_texts: list[str] = field(default_factory=list)
    # Terms the episode teaches, in the order it introduces them. They go in
    # the description as a study list, so a viewer learning from the video
    # has the vocabulary written down with the spelling the narration used.
    glossary: list[Term] = field(default_factory=list)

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
        thumbs = [" ".join(str(t).split()) for t in (d.get("thumbnail_texts") or []) if str(t).strip()]
        return cls(
            title=" ".join(str(d.get("title", "Explainer")).split()),
            thesis=" ".join(str(d.get("thesis", "")).split()),
            hook=" ".join(str(intro.get("narration", "")).split()),
            intro_visual=str(intro.get("visual", "")).strip(),
            sections=sections,
            outro=channel.outro_narration(next_topics),
            next_topics=next_topics,
            dropped_citations=dropped,
            kicker=" ".join(str(d.get("kicker", "")).split())[:40],
            thumbnail_texts=thumbs[:4],
            glossary=parse_glossary(d.get("glossary")),
        )

    def headlines(self) -> list[str]:
        """Thumbnail candidates, with the title as a guaranteed fallback."""
        out = [h for h in self.thumbnail_texts if h]
        if self.title and self.title not in out:
            out.append(self.title)
        return out or ["Explained"]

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
        if self.glossary:
            lines.append("KEY TERMS (put each on screen, spelled exactly so, when the narration "
                         "first uses it):")
            lines += [f"  {t.term}: {t.meaning}" for t in self.glossary]
            lines.append("")
        lines += [
            f'CHAPTER {len(self.sections) + 2} — Outro (chapter label: "What next?")',
            f"  narration: {self.outro}",
            "  visual:    the channel call-to-action card (see the outro helper)",
            "",
        ]
        return "\n".join(lines)
