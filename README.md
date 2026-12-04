# explainer

Topic (+ optional PDFs) → a researched, structured, narrated
[Manim](https://www.manim.community/) explainer video, ready to upload.

References are fetched from OpenAlex and verified, the script is written to a
fixed episode structure, narration is synthesized locally by
[Phonon](https://ollama.com) through Ollama, and the render is iterated against a
**mechanical layout audit** until it is clean. Each run also emits a YouTube
description with chapter timestamps and a citation list.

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
   ├─ research    OpenAlex → verified references (fetched, never generated)
   ├─ script      LLM → hook + sections + cites; outro from channel config
   ├─ codegen     LLM → Manim scene subclassing ExplainerScene    (wants a strong model)
   │
   ├─ render ─────────────────────────────┐
   │    ├─ Phonon TTS per beat (cached)   │  mechanical repair loop
   │    └─ layout audit during render     │  (no human, no vision model)
   │                                      │
   ├─ defects? → feed back to codegen ────┘  up to --attempts times
   │
   ├─ polish      optional vision-model critique of sampled frames
   └─ publish     -qh render, poster, srt, description.txt (chapters + references)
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

## Episode structure

Every episode has the same spine, enforced in code rather than requested in a
prompt:

```
Introduction (hook)  →  3-5 sections, one chapter each  →  "What next?" (CTA)
```

The model writes the hook and the sections. **The sign-off does not come from the
model** — it is a template in `channel.toml`, because a channel needs the same
closing every episode and an LLM rewrites it every time. The model only
contributes the suggested next topics that get slotted into it.

Each section becomes a YouTube chapter. Timestamps are taken from measured
narration length, so the description always matches the cut. YouTube silently
drops a chapter list unless the first stamp is `0:00`, there are at least three,
and each runs 10 s or more — `description.normalise()` enforces all three.

Customise the channel:

```toml
# channel.toml
name = "Your Channel"
cta = "If there is a topic you want explained, comment it. {topics} ..."
cta_card = "What should I explain next?"
accent = "#f28c28"
```

## References are fetched, never generated

A model asked for "the paper that introduced mRNA vaccines" will produce a
plausible author list and a DOI that resolves to nothing. For a science channel
that is the one unrecoverable error, so citations never originate from a model:

1. The topic is turned into three OpenAlex queries (mechanism, origin, application).
2. Each query runs in three passes — `origins` (pre-2016, citation-sorted),
   `landmark` (citation-sorted), `recent` (relevance) — because pure citation
   ranking buries the founding paper under modern mega-cited trials.
3. Results are filtered for relevance against the topic, deduped, capped at two
   per first author, and returned in chronological order.
4. The scriptwriter may cite **only** the returned ids. Anything else it invents
   is stripped by `validate_citations()` and logged as `DROPPED invented
   citation ids`.

The relevance gate checks OpenAlex topics and keywords, not just the title. That
is what keeps Brenner & Jacob 1961 — whose title never says "mRNA" but which is
tagged with it — while dropping an HPV screening paper that merely shared the
word "vaccine".

For *how mRNA vaccines work* this yields the 2008 first-in-human mRNA trial,
Şahin/Karikó 2014, Cullis on lipid nanoparticles 2017, and current reviews.
Cited papers are marked `•` in the description, the rest `◦` as further reading.

No contact details are sent to OpenAlex. Their "polite pool" invites an email in
the request; set `EXPLAINER_CONTACT` yourself if you want it — it is deliberately
never auto-filled from anything on this machine.

**Check the citations before you publish.** The pipeline guarantees that every
reference exists and is on topic. It cannot guarantee that the sentence it is
attached to is a fair summary of that paper.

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
explainer research "<topic>"                # just the verified reference list
explainer script "<topic>"                  # script only, prints JSON
explainer render scene.py                   # render + audit an existing scene
explainer voices                            # list Phonon voices
explainer say "text"                        # one-off synthesis
```

Useful flags: `--polish` (vision round), `--draft` (skip the final `-qh` render),
`--attempts N`, `--notes "keep it under 60 seconds"`, `--voice Delia`,
`--no-research`, `--refs 8`, `--channel path/to/channel.toml`.

Scene helpers available to generated code: `self.chapter("label")`,
`self.cite("Karikó & Weissman, 2008")`, `self.clear_citation()`,
`self.outro_card()`.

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
