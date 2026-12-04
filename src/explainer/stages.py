"""The LLM-backed stages: script writing, code generation, repair, critique."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from . import llm
from .config import Config
from .sources import Source, context_block

PROMPTS = Path(__file__).resolve().parents[2] / "prompts"


def _prompt(name: str) -> str:
    return (PROMPTS / name).read_text()


# --------------------------------------------------------------------------- script


@dataclass
class Beat:
    id: str
    heading: str
    narration: str
    visual: str


@dataclass
class Script:
    title: str
    thesis: str
    beats: list[Beat]

    @classmethod
    def from_dict(cls, d: dict) -> "Script":
        beats = [
            Beat(
                id=str(b.get("id") or f"beat_{i}"),
                heading=str(b.get("heading", "")).strip(),
                narration=" ".join(str(b.get("narration", "")).split()),
                visual=str(b.get("visual", "")).strip(),
            )
            for i, b in enumerate(d.get("beats", []))
        ]
        if not beats:
            raise llm.LLMError("script contained no beats")
        return cls(title=str(d.get("title", "Explainer")).strip(),
                   thesis=str(d.get("thesis", "")).strip(), beats=beats)

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2)

    def as_brief(self) -> str:
        lines = [f"TITLE: {self.title}", f"THESIS: {self.thesis}", ""]
        for i, b in enumerate(self.beats, 1):
            lines += [
                f"BEAT {i} ({b.id})",
                f"  heading:   {b.heading}",
                f"  narration: {b.narration}",
                f"  visual:    {b.visual}",
                "",
            ]
        return "\n".join(lines)


def write_script(cfg: Config, topic: str, sources: list[Source], notes: str = "") -> Script:
    parts = [f"Topic: {topic}"]
    if notes:
        parts.append(f"Extra direction from the user: {notes}")
    ctx = context_block(sources)
    if ctx:
        parts.append(ctx)
    data = llm.complete_json(cfg, cfg.script_model, "\n\n".join(parts), system=_prompt("scriptwriter.md"))
    return Script.from_dict(data)


# --------------------------------------------------------------------------- code


def generate_code(cfg: Config, script: Script) -> str:
    prompt = (
        "Write the Manim scene for this script. Use each beat's narration verbatim "
        "as the argument to `self.voiceover(...)`.\n\n" + script.as_brief()
    )
    raw = llm.complete(cfg, cfg.code_model, prompt, system=_prompt("codegen.md"))
    return llm.extract_python(raw)


def repair_code(cfg: Config, script: Script, code: str, problem: str) -> str:
    prompt = (
        "This Manim scene has defects. Return the COMPLETE corrected file as one "
        "```python block — not a diff, not an explanation.\n\n"
        f"## Defects\n\n{problem}\n\n"
        f"## Script it must follow\n\n{script.as_brief()}\n\n"
        f"## Current code\n\n```python\n{code}\n```"
    )
    raw = llm.complete(cfg, cfg.code_model, prompt, system=_prompt("codegen.md"))
    return llm.extract_python(raw)


# --------------------------------------------------------------------------- critique


CRITIQUE_SYSTEM = """You review frames from a technical explainer video.
Judge only what you can see. Report composition defects: cramped or unbalanced
layout, poor contrast, confusing or unlabelled visuals, empty dead space,
elements that look cut off or misaligned.
Ignore anything about audio, pacing or transitions; you are seeing stills.
Return JSON: {"verdict": "ship" | "revise", "issues": ["concrete, actionable fix", ...]}
Return "ship" with an empty issue list if the frames look clean. Be strict but do
not invent problems."""


def critique_frames(cfg: Config, frames: list[Path]) -> dict:
    if not frames:
        return {"verdict": "ship", "issues": []}
    prompt = (
        f"These are {len(frames)} frames sampled across the video, in order. "
        "Review the composition."
    )
    try:
        out = llm.complete_json(cfg, cfg.vision_model, prompt, system=CRITIQUE_SYSTEM, images=frames)
    except llm.LLMError as exc:
        return {"verdict": "ship", "issues": [], "error": str(exc)}
    issues = [str(i) for i in out.get("issues", [])][:8]
    verdict = "revise" if (out.get("verdict") == "revise" and issues) else "ship"
    return {"verdict": verdict, "issues": issues}
