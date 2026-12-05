"""Build the YouTube description: chapters, verified references, CTA.

YouTube only renders chapters if all three rules hold:
  * the first timestamp is exactly 0:00
  * there are at least three chapters
  * every chapter runs at least 10 seconds
Violate one and the whole list silently degrades to plain text, so the rules are
enforced here rather than hoped for.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .channel import Channel
from .research import Reference
from .script import Script

MIN_CHAPTER_SECONDS = 10.0
MIN_CHAPTERS = 3


@dataclass
class Chapter:
    start: float
    label: str


def timestamp(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def load_chapters(path: Path) -> list[Chapter]:
    if not Path(path).exists():
        return []
    return [Chapter(start=float(c["start"]), label=str(c["label"]))
            for c in json.loads(Path(path).read_text())]


def normalise(chapters: list[Chapter], duration: float) -> list[Chapter]:
    """Make a raw marker list satisfy YouTube's rules, or return [] if impossible."""
    if not chapters:
        return []
    out = sorted(chapters, key=lambda c: c.start)
    out[0] = Chapter(0.0, out[0].label)  # first must be 0:00

    merged: list[Chapter] = []
    for ch in out:
        if merged and ch.start - merged[-1].start < MIN_CHAPTER_SECONDS:
            continue  # too close to the previous one; drop rather than break the list
        if duration and duration - ch.start < MIN_CHAPTER_SECONDS:
            continue  # trailing stub
        merged.append(ch)

    return merged if len(merged) >= MIN_CHAPTERS else []


def build(script: Script, references: list[Reference], channel: Channel,
          chapters: list[Chapter], duration: float) -> str:
    chapters = normalise(chapters, duration)
    parts: list[str] = []

    summary = script.thesis or script.hook
    if summary:
        parts.append(summary.strip())

    if chapters:
        parts.append("Chapters\n" + "\n".join(f"{timestamp(c.start)} {c.label}" for c in chapters))

    if script.glossary:
        parts.append(glossary_block(script))

    if references:
        cited = set(script.cited_ids)
        lines = []
        for ref in references:
            mark = "• " if ref.id in cited else "◦ "
            lines.append(f"{mark}{ref.full()}")
        note = (f"{channel.sources_note}\n"
                "(• referenced on screen, ◦ further reading)")
        parts.append(f"{note}\n" + "\n".join(lines))

    cta = channel.cta_card
    suggestions = ""
    if script.next_topics:
        suggestions = " Topics already suggested: " + ", ".join(script.next_topics) + "."
    parts.append(f"{cta}{suggestions}")

    if channel.description_footer:
        parts.append(channel.description_footer.strip())

    return "\n\n".join(parts).strip() + "\n"


def glossary_block(script: Script) -> str:
    """The terms the episode teaches, as a study list."""
    return "Key terms\n" + "\n".join(f"{t.term}: {t.meaning}" for t in script.glossary)


def chapters_from_cues(cues_path: Path, labels: list[str]) -> list[Chapter]:
    """Fallback when the scene forgot `self.chapter(...)`: use narration starts.

    Cue order matches beat order, so the nth label begins at the nth cue.
    """
    if not Path(cues_path).exists():
        return []
    cues = json.loads(Path(cues_path).read_text())
    out = []
    for label, cue in zip(labels, cues):
        out.append(Chapter(start=float(cue["start"]), label=label))
    return out


def write_parts(out_dir: Path, script: Script, references: list[Reference],
                channel: Channel, chapters: list[Chapter], duration: float) -> dict:
    """Write the description folder: the full text plus each part on its own.

    The full file is what gets pasted into YouTube. The parts exist because the
    pieces get reused separately — the summary in a post, the chapters in a
    pinned comment, the references in a blog version.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    chapters = normalise(chapters, duration)

    summary = (script.thesis or script.hook).strip()
    written = {}

    full = build(script, references, channel, chapters, duration)
    (out_dir / "description.txt").write_text(full)
    written["description"] = out_dir / "description.txt"

    (out_dir / "summary.txt").write_text(summary + "\n")
    written["summary"] = out_dir / "summary.txt"

    if chapters:
        body = "\n".join(f"{timestamp(c.start)} {c.label}" for c in chapters)
        (out_dir / "chapters.txt").write_text(body + "\n")
        written["chapters"] = out_dir / "chapters.txt"

    if references:
        cited = set(script.cited_ids)
        lines = []
        for ref in references:
            lines.append(("• " if ref.id in cited else "◦ ") + ref.full())
        (out_dir / "references.txt").write_text("\n".join(lines) + "\n")
        written["references"] = out_dir / "references.txt"

    if script.glossary:
        (out_dir / "glossary.txt").write_text(glossary_block(script) + "\n")
        written["glossary"] = out_dir / "glossary.txt"

    (out_dir / "title.txt").write_text(script.title.strip() + "\n")
    written["title"] = out_dir / "title.txt"
    return written
