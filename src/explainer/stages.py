"""The LLM-backed stages: script writing, code generation, repair, critique."""

from __future__ import annotations

from pathlib import Path

from . import llm
from .channel import Channel
from .config import Config
from .research import Research
from .script import Script
from .sources import Source, context_block

PROMPTS = Path(__file__).resolve().parents[2] / "prompts"


def _prompt(name: str) -> str:
    return (PROMPTS / name).read_text()


# --------------------------------------------------------------------------- research

QUERY_SYSTEM = """You turn a video topic into literature search queries for OpenAlex.
Return JSON: {"queries": ["...", "...", "..."]}
Exactly three queries, each 3-8 words of field terminology, no boolean operators,
no quotes, no year filters. Make them complementary:
  1. the core mechanism in the terms specialists use
  2. the historical origin of the idea (the discovery or first demonstration)
  3. a current application, review or clinical/practical angle
Use the vocabulary that would appear in a paper title or abstract, not plain speech."""


def propose_queries(cfg: Config, topic: str) -> list[str]:
    """Anchor query first, then up to two model-proposed angles."""
    from .research import anchor_query

    anchor = anchor_query(topic)
    try:
        out = llm.complete_json(cfg, cfg.script_model, f"Topic: {topic}", system=QUERY_SYSTEM)
        proposed = [" ".join(str(q).split()) for q in out.get("queries", []) if str(q).strip()]
    except Exception:
        proposed = []
    queries = [anchor] + [q for q in proposed if q.lower() != anchor.lower()]
    return queries[:3]


# --------------------------------------------------------------------------- script


def write_script(cfg: Config, topic: str, sources: list[Source], channel: Channel,
                 research: Research | None = None, notes: str = "") -> Script:
    parts = [f"Topic: {topic}"]
    if notes:
        parts.append(f"Extra direction from the user: {notes}")
    block = research.prompt_block() if research else ""
    if block:
        parts.append(block)
    ctx = context_block(sources)
    if ctx:
        parts.append(ctx)
    data = llm.complete_json(cfg, cfg.script_model, "\n\n".join(parts),
                             system=_prompt("scriptwriter.md"))
    return Script.from_dict(data, channel, research)


# --------------------------------------------------------------------------- code


def generate_code(cfg: Config, script: Script, research: Research | None = None) -> str:
    prompt = (
        "Write the Manim scene for this episode. Use each chapter's narration "
        "verbatim as the argument to `self.voiceover(...)`, and call "
        "`self.chapter(...)` with the exact labels given.\n\n" + script.as_brief(research)
    )
    raw = llm.complete(cfg, cfg.code_model, prompt, system=_prompt("codegen.md"))
    return llm.extract_python(raw)


def repair_code(cfg: Config, script: Script, code: str, problem: str,
                research: Research | None = None) -> str:
    prompt = (
        "This Manim scene has defects. Return the COMPLETE corrected file as one "
        "```python block — not a diff, not an explanation.\n\n"
        f"## Defects\n\n{problem}\n\n"
        f"## Script it must follow\n\n{script.as_brief(research)}\n\n"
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
