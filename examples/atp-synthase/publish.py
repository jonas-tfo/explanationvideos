"""Publish the ATP synthase episode through the normal pipeline.

A nine-minute episode built for viewers who want to learn the parts by name:
a hand-written script with a glossary, five Blender renders of two deposited
structures (the complete bovine enzyme, 6ZPO, and Walker's F1 head, 1BMF),
and a Manim scene that composites them with drawn diagrams. The rotor shots
use the renderer's per-layer `turn`, so the c-ring and central stalk turn
about the real rotor axis inside a stator that holds still.

As with the CRISPR example, the script, scene and molecule specs are written
out rather than generated, so the three LLM stages are replaced by "return
what is already here". Everything after that is the real pipeline: citation
checks, Blender assets, the render/audit loop, the -qh render with the music
bed, poster, SRT, description with chapters and key terms, thumbnails and the
ledger entry.

    uv run python examples/atp-synthase/publish.py
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from explainer import pipeline, research as research_mod, stages
from explainer.channel import Channel
from explainer.config import Config
from explainer.research import Reference, Research
from explainer.script import Script, Section, parse_glossary

HERE = Path(__file__).resolve().parent
TOPIC = "how ATP synthase works"

channel = Channel.load()

raw = json.loads((HERE / "script.json").read_text())
refs = json.loads((HERE / "references.json").read_text())
research = Research(queries=refs.get("queries", []),
                    references=[Reference(**r) for r in refs["references"]])

script = Script(
    title=raw["title"],
    thesis=raw["thesis"],
    hook=raw["hook"],
    intro_visual=raw["intro_visual"],
    sections=[Section(**s) for s in raw["sections"]],
    outro=channel.outro_narration(raw.get("next_topics", [])),
    next_topics=raw.get("next_topics", []),
    kicker=raw.get("kicker", ""),
    thumbnail_texts=raw.get("thumbnail_texts", []),
    glossary=parse_glossary(raw.get("glossary")),
)

# Citations are checked against the fetched references, exactly as they would
# be if a model had written them.
known = research.by_id()
for section in script.sections:
    unknown = [c for c in section.cites if c not in known]
    if unknown:
        raise SystemExit(f"section {section.id} cites unverified {unknown}")

stages.write_script = lambda *a, **k: script
stages.generate_code = lambda *a, **k: (HERE / "scene.py").read_text()
research_mod.gather = lambda *a, **k: research

cfg = Config()
cfg.max_fix_attempts = 1          # the scene is hand-tuned; no repair model configured
cfg.quality = "l"                 # draft pass, then the real render at -qh

start = time.time()
result = pipeline.run(
    cfg, TOPIC,
    polish=False,
    final_quality="h",
    do_research=True,             # gather() is pinned above, so this just loads the refs
    channel=channel,
    force=True,                   # nothing in the ledger overlaps, but be explicit
    thumbnails=True,
    molecules=True,
    assets_file=HERE / "assets.json",
)
print(f"\n{'OK' if result.ok else 'FAILED'} in {time.time() - start:.0f}s")
print(f"  video:       {result.video}")
print(f"  description: {result.description}")
print(f"  thumbnails:  {len(result.thumbnails)}")
print(f"  violations:  {len(result.violations)}")
if result.error:
    print(f"  error: {result.error}")
