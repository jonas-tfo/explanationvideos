# How CRISPR Actually Finds One Site in a Genome

A complete eight-minute episode, hand-written, used as the reference for what
the generated pipeline is aiming at.

```bash
uv run python examples/crispr-cas9/publish.py
```

| file | what it is |
|---|---|
| `script.json` | the episode: hook, six sections, citation ids per section |
| `references.json` | ten references, each fetched from OpenAlex by DOI and verified |
| `assets.json` | seven molecule specs — real PDB entries, styles, camera moves |
| `scene.py` | the Manim scene that composites the renders with drawn diagrams |
| `publish.py` | pins the three LLM stages, then runs the normal pipeline |

## The structures

All verified against RCSB before rendering; the titles below are the entries'
own, not captions written for them.

| asset | PDB | what it shows |
|---|---|---|
| `cas9_hero` | 5F9R | Cas9 holding its guide RNA, clamped onto target DNA |
| `dna_spin` | 1BNA | the Drew–Dickerson B-DNA dodecamer, turning about its axis |
| `cas9_guide_reveal` | 4ZT0 | the protein dissolving to glass, leaving the guide RNA |
| `cas9_lobes` | 4ZT0 | recognition lobe and nuclease lobe, coloured apart |
| `rloop_reveal` | 5F9R | target DNA flies in, protein ghosts, R-loop and PAM revealed |
| `nuclease_sites` | 5F9R | HNH and RuvC, each against the strand it cuts |
| `cas9_icon` | 4ZT0 | a small still, for the schematic search sequence |

Roughly 913 frames, about an hour of Cycles on an M2 Pro GPU. They are cached
by spec hash in `.cache/blender`, so re-running `publish.py` reuses them and
only re-renders what changed.

## Why it is written out rather than generated

No scriptwriter model was configured on the machine this was built on, so the
script, the asset specs and the scene are hand-written and `publish.py`
replaces the three LLM stages with "return what is already here". Everything
after that is the real pipeline: Blender assets, the render/audit loop, the
final `-qh` pass, poster, SRT, description with chapter timestamps, thumbnails
and the ledger entry.

That makes it a useful regression target. If a change to `explainer.bio`,
`explainer.clips` or the scene helpers breaks something, this episode stops
rendering clean, and the layout audit says where.
