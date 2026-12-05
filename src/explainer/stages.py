"""The LLM-backed stages: script writing, code generation, repair, critique."""

from __future__ import annotations

import json
import os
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
                 research: Research | None = None, notes: str = "",
                 covered: str = "") -> Script:
    parts = [f"Topic: {topic}"]
    if notes:
        parts.append(f"Extra direction from the user: {notes}")
    if covered:
        parts.append(covered)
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


def generate_code(cfg: Config, script: Script, research: Research | None = None,
                  asset_brief: str = "") -> str:
    prompt = (
        "Write the Manim scene for this episode. Use each chapter's narration "
        "verbatim as the argument to `self.voiceover(...)`, and call "
        "`self.chapter(...)` with the exact labels given.\n\n" + script.as_brief(research)
    )
    if asset_brief:
        prompt += "\n\n" + asset_brief
    raw = llm.complete(cfg, cfg.code_model, prompt, system=_prompt("codegen.md"))
    return llm.extract_python(raw)


def repair_code(cfg: Config, script: Script, code: str, problem: str,
                research: Research | None = None, asset_brief: str = "") -> str:
    prompt = (
        "This Manim scene has defects. Return the COMPLETE corrected file as one "
        "```python block — not a diff, not an explanation.\n\n"
        f"## Defects\n\n{problem}\n\n"
        f"## Script it must follow\n\n{script.as_brief(research)}\n\n"
        + (f"## {asset_brief}\n\n" if asset_brief else "")
        + f"## Current code\n\n```python\n{code}\n```"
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


# --------------------------------------------------------------------------- molecular assets


def _structure_context(assets, cache=None) -> tuple[str, dict]:
    """Fetch every proposed structure and describe its real chains.

    This is the verification step: an id that does not exist on RCSB never
    reaches Blender, and the model's next attempt is told what the structures
    it guessed actually contain.
    """
    from . import molecules as mol

    lines, known, errors = [], {}, {}
    for pdb in dict.fromkeys(a.pdb.upper() for a in assets):
        try:
            s = mol.fetch(pdb, cache)
        except mol.StructureError as exc:
            errors[pdb] = str(exc)
            continue
        known[pdb] = s
        chains = "; ".join(f"{c.id} ({c.kind}, {c.residues} res) {c.description[:48]}"
                           for c in s.chains)
        lines.append(f"  {s.pdb_id}: {s.title[:90]}\n    chains: {chains or 'none parsed'}")
    report = ""
    if lines:
        report = "VERIFIED STRUCTURES (real chains, from RCSB):\n" + "\n".join(lines)
    if errors:
        report += "\n\nTHESE IDS FAILED VERIFICATION, replace them:\n" + "\n".join(
            f"  {k}: {v}" for k, v in errors.items())
    return report, known


def propose_assets(cfg: Config, script: Script, research: Research | None = None,
                   cache=None, max_assets: int = 6, log=lambda m: None) -> list:
    """Ask the model for molecule specs, then verify and repair them.

    Returns only assets whose structure exists and whose chains and selections
    are real. An asset the model could not get right is dropped, not guessed at.
    """
    from . import molecules as mol

    prompt = (
        "Choose the molecular structures to render for this episode, and how "
        "each should look and move.\n\n" + script.as_brief(research)
    )
    try:
        data = llm.complete_json(cfg, cfg.script_model, prompt, system=_prompt("assets.md"))
    except Exception as exc:
        log(f"asset proposal failed ({exc}); continuing without molecules")
        return []
    assets = [mol.Asset.from_dict(a) for a in (data.get("assets") or [])][:max_assets]
    if not assets:
        return []

    report, known = _structure_context(assets, cache)
    problems = {}
    for a in assets:
        bad = a.validate(known.get(a.pdb.upper()))
        if a.pdb.upper() not in known:
            bad.append(f"PDB {a.pdb} could not be verified on RCSB")
        if bad:
            problems[a.name] = bad
    if problems:
        log(f"{len(problems)} asset(s) need repair: "
            + "; ".join(f"{k}: {v[0]}" for k, v in problems.items()))
        detail = "\n".join(f"  {k}: {'; '.join(v)}" for k, v in problems.items())
        repair = (
            "Your asset list has errors. Return the COMPLETE corrected JSON, same shape.\n\n"
            f"## Errors\n{detail}\n\n## {report}\n\n"
            f"## Your previous answer\n```json\n{json.dumps({'assets': [a.to_dict() for a in assets]}, indent=1)}\n```"
        )
        try:
            data = llm.complete_json(cfg, cfg.script_model, repair, system=_prompt("assets.md"))
            assets = [mol.Asset.from_dict(a) for a in (data.get("assets") or [])][:max_assets]
            report, known = _structure_context(assets, cache)
        except Exception as exc:
            log(f"asset repair failed ({exc}); keeping what validates")

    good = []
    for a in assets:
        s = known.get(a.pdb.upper())
        bad = a.validate(s) if s else [f"PDB {a.pdb} unverified"]
        if bad:
            log(f"dropping asset {a.name}: {bad[0]}")
            continue
        good.append(a)
    budget = int(os.environ.get("EXPLAINER_FRAME_BUDGET", "900"))
    total = 0
    kept = []
    for a in good:
        if total + a.frames > budget:
            log(f"frame budget reached; {a.name} rendered as a still")
            a.frames = 1
        total += a.frames
        kept.append(a)
    return kept
