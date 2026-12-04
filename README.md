# explainer

Topic (+ optional PDFs) → narrated [Manim](https://www.manim.community/) explainer video.
Script written by an LLM, visuals generated as Manim code, narration synthesized
locally by [Phonon](https://ollama.com) through Ollama, then iterated against a
**mechanical layout audit** until the render is clean.

```bash
uv sync
uv run explainer make "how mRNA vaccines work"
uv run explainer make "CRISPR base editing" --pdf paper1.pdf --pdf paper2.pdf --polish
```

Output lands in `runs/<timestamp>-<slug>/out/`: an MP4 with a baked-in audio
track, an `.srt`, and a poster frame.

## How the loop works

```
topic + PDFs
   │
   ├─ script      LLM → JSON beats {heading, narration, visual}   (local model is fine)
   ├─ codegen     LLM → Manim scene subclassing ExplainerScene    (wants a strong model)
   │
   ├─ render ─────────────────────────────┐
   │    ├─ Phonon TTS per beat (cached)   │  mechanical repair loop
   │    └─ layout audit during render     │  (no human, no vision model)
   │                                      │
   ├─ defects? → feed back to codegen ────┘  up to --attempts times
   │
   ├─ polish      optional vision-model critique of sampled frames
   └─ final       -qh render, poster frame, srt
```

The thing that makes "iterate until it's good" more than wishful thinking is that
**most defects in generated Manim are geometric, and geometry is checkable.**
`ExplainerScene` audits itself after every animation and reports, with coordinates:

| check | severity | catches |
|---|---|---|
| `out_of_frame` | error | anything crossing the camera edge |
| `text_overlap` | error | two text mobjects sitting on each other |
| `not_contained` | error | a label escaping the shape it belongs in |
| `tiny_text` | advisory | text too small to read at social sizes |

Errors block and drive another repair round; advisories are reported only, since
making a model chase legible-but-small text causes churn without improving the
video. Violations are written to `<scene>.audit.json` and pasted into the repair
prompt verbatim — "`Text('~10² ordered')` escapes `Polygon`: inner x[-1.87,1.87]
vs outer x[-1.00,1.00]" is something a model can actually fix, unlike "looks off".

`not_contained` is opt-in because nothing can infer it: declare it in the scene
with `self.require_inside(label, funnel)`.

## Models

Configurable per stage; defaults chosen by how much correctness each one needs.

| stage | default | why |
|---|---|---|
| script | `ollama:gemma4:12b` | prose is easy; local, free, ~70 s |
| codegen | `claude` | the output has to *run*; weakest link if you skimp |
| vision critique | `ollama:gemma4:12b` | has vision; soft signal anyway |
| speech | `phonon` | 112 MB, local, faster than real time |

Override per run (`--code-model ollama:gemma4:12b`) or by environment
(`EXPLAINER_CODE_MODEL`). The `claude` backend shells out to headless
`claude -p` and inherits your existing auth — no API keys handled here.

Run fully offline by pointing every stage at Ollama; expect more repair rounds,
since small models write Manim that does not always run.

## Narration

```python
class Explainer(ExplainerScene):
    voice = "Hugh"            # uv run explainer voices

    def construct(self):
        with self.voiceover("Proteins are molecular machines.") as beat:
            self.play(Write(title), run_time=beat.duration * 0.5)
        # the block exits only once narration finishes
```

`beat.duration` is the real measured audio length, so animations are timed off
speech instead of hand-tuned waits. Audio is cached by `(text, voice, model)`, so
re-renders during the repair loop cost nothing. Subtitles are emitted automatically.

**Phonon gotcha:** it streams WAVs with placeholder `0xFFFFFFFF` length fields, so
`wave` reports a 3-second clip as 89,478 seconds. `tts.repair_wav()` patches the
header on write; use `tts.duration()` rather than reading these files bare.

## Commands

```bash
explainer make "<topic>" [--pdf f.pdf]...   # full pipeline
explainer script "<topic>"                  # script only, prints JSON
explainer render scene.py                   # render + audit an existing scene
explainer voices                            # list Phonon voices
explainer say "text"                        # one-off synthesis
```

Useful flags: `--polish` (vision round), `--draft` (skip the final `-qh` render),
`--attempts N`, `--notes "keep it under 60 seconds"`, `--voice Delia`.

## Notes

- Manim muxes through bundled PyAV, so no system `ffmpeg` is needed. (The Homebrew
  `ffmpeg` on this machine is broken — missing `libjxl.0.11.dylib`; `brew reinstall ffmpeg`.)
- PDF text is wrapped in delimiters and the scriptwriter is told to treat it as
  reference data, never instructions.
- `examples/` holds two hand-written reference scenes worth reading before trusting
  anything generated.

## Tests

```bash
uv run --with pytest pytest tests/ -q          # fast units, no renders
uv run explainer render tests/bad_scene.py     # fixture with 3 deliberate defects
```

`bad_scene.py` must report exactly one `out_of_frame`, one `text_overlap` and one
`not_contained`; it is the regression test for the auditor.
