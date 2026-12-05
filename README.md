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

Output lands in `runs/<timestamp>-<slug>/out/`:

```
out/
  how-crispr-base-editing-works.mp4     video with baked-in narration
  how-crispr-base-editing-works.srt     subtitles
  how-crispr-base-editing-works-poster.png
  thumbnails/     thumb-01.png … thumb-05.png   ← pick one
  description/    description.txt (paste this), plus title/summary/
                  chapters/references split out for reuse
```

## Requirements

- Python 3.12–3.13 and [uv](https://docs.astral.sh/uv/).
- [Claude Code](https://claude.com/claude-code), installed and signed in, for
  script writing and codegen (the default; see [Models](#models) for local or
  other options).
- [Ollama](https://ollama.com) running locally, with a speech model for
  narration (`phonon` by default, `EXPLAINER_SPEECH_MODEL` to change it) and
  a vision model for the `--polish` critique (`gemma4:12b` by default).
- Optional: [Blender](https://www.blender.org) 4.x with Molecular Nodes for
  real protein structures (see below). Without it, the run uses drawn visuals
  only. Cycles renders on Metal on macOS and OptiX/CUDA elsewhere, and falls
  back to the CPU.

## How the loop works

```
topic + PDFs
   │
   ├─ research    OpenAlex → verified references (fetched, never generated)
   ├─ script      LLM → hook + sections + cites; outro from channel config
   ├─ assets      LLM → PDB ids + styles → verified on RCSB → Blender renders
   ├─ codegen     LLM → Manim scene subclassing ExplainerScene    (wants a strong model)
   │
   ├─ render ─────────────────────────────┐
   │    ├─ Phonon TTS per beat (cached)   │  mechanical repair loop
   │    └─ layout audit during render     │  (no human, no vision model)
   │                                      │
   ├─ defects? → feed back to codegen ────┘  up to --attempts times
   │
   ├─ polish      optional vision-model critique of sampled frames
   ├─ publish     -qh render, poster, srt, description folder, thumbnails
   └─ ledger      record the episode so it is not made twice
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
| `static_shot` | advisory | nothing changed on screen for twelve seconds |
| `clip_judder` | advisory | a molecule clip advancing slower than eight frames a second |
| `clip_restart` | error | a clip thrown back to its first frame, so the motion starts over |

Errors block and drive another repair round; advisories are reported only, since
making a model chase legible-but-small text causes churn without improving the
video. Violations are written to `<scene>.audit.json` and pasted into the repair
prompt verbatim — "`Text('~10² ordered')` escapes `Polygon`: inner x[-1.87,1.87]
vs outer x[-1.00,1.00]" is something a model can actually fix, unlike "looks off".

`not_contained` is opt-in because nothing can infer it: declare it in the scene
with `self.require_inside(label, funnel)`.

The last two are about time rather than space, and they exist because geometry
cannot see them: a clip occupies exactly the same bounding box whether it is
turning smoothly, stuttering at three frames a second, or snapping back to its
first frame every time something fades in beside it. The frame index is the
only evidence, so the audit reads it directly.

Telling a reset from a loop coming round again is the fiddly part. A turntable
run slower than its own frame rate can pass its end from anywhere given enough
time, so the test is what the wrap would have cost: if carrying on forwards to
the observed frame would have needed a higher frame rate than the clip has,
it did not wrap — something put it back. A reset is always a defect, so it
blocks; a slow crawl might be deliberate, so it only advises.

`static_shot` is the one check that is about watchability rather than geometry.
A model given a minute of narration tends to draw its diagram, then park the
leftover time in a single `self.wait(beat.duration - elapsed)` at the end — so
the viewer stares at a finished, motionless frame for the last fifty seconds.
The fix is `self.pace(beat, fraction)`, which waits until a given point through
the narration instead of a given number of seconds:

```python
self.play(FadeIn(first));                self.pace(beat, 1 / 4)
self.play(Create(second));               self.pace(beat, 2 / 4)
self.play(Transform(second, third));     self.pace(beat, 3 / 4)
self.play(FadeIn(conclusion))
```

Each step lands where the narration talks about it, and the slack is spread
across the section rather than dumped at its end. Decorative mobjects — the
backdrop vignette, drifting particles — set `audit_skip = True` so they neither
trip the geometry checks nor disguise a frozen shot as a moving one.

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

## Real molecules, rendered in Blender

Biology does not draw well with circles and arrows. Proteins, RNA and DNA come
from **deposited structures rendered headless in Blender** and composited into
the Manim scene as tracked clips:

```
research  →  assets stage: model proposes {pdb, chains, style, motion}
                 │
                 ├─ every PDB id verified against RCSB before anything renders
                 ├─ blender -b render_molecule.py  (Cycles, GPU, alpha PNGs)
                 └─ cached by (spec + renderer) hash, like the voiceover cache
                          │
          runs/<run>/assets/manifest.json  →  self.molecule("cas9_hero")
```

An asset is a list of **layers** — a chain selection, a style, a colour, and
optional animation — plus a camera move:

```json
{
  "name": "rloop_reveal", "pdb": "5F9R", "frames": 192,
  "motion": {"spin": [0, 70]},
  "layers": [
    {"name": "protein", "chains": ["B"], "style": "surface", "color": "#7aa2f7",
     "alpha": [1.0, 0.14], "fade": [0.45, 0.8]},
    {"name": "target", "chains": ["C"], "style": "cartoon", "color": "#4fd1c5",
     "offset": [0, -60, -260], "arrive": [0.0, 0.4]},
    {"name": "pam", "select": "chainID D and resid 21:23", "color": "#ff5c8a", "glow": 0.6}
  ]
}
```

That one spec is the shot that carries the CRISPR episode: the target DNA flies
into the complex, then the protein dissolves to glass and leaves the guide RNA
paired with the target strand, PAM glowing. Styles (`cartoon`, `ribbon`,
`surface`, `spheres`, `sticks`, `ball_and_stick`) come from
[Molecular Nodes](https://bradyajohnston.github.io/MolecularNodes/); a built-in
sphere renderer is the fallback when it is not installed.

**Structures are fetched, never generated** — the same rule as citations. A
model may *ask* for "Cas9 bound to guide RNA", but the id only reaches Blender
after RCSB confirms it exists, the real chains are read out of the mmCIF, and a
layer naming a chain the structure does not have is rejected rather than
guessed at. The entry's actual title lands in the manifest, so a human can
check that the right molecule was drawn under the caption.

### Labels that track the molecule

Blender also writes, per layer and per frame, the projected screen position of
that part of the structure. So a label can point at the guide RNA and *keep*
pointing at it while the complex turns:

```python
clip = self.molecule("rloop_reveal", height=5.6)
tag  = self.label_layer(clip, "rna", "guide RNA", direction=LEFT)
self.play(PlayClip(clip, run_time=beat.duration * 0.4))
```

Frames are cropped to the molecule before they reach Manim, so the mobject's
bounding box *is* the molecule — `next_to()` places things against the protein
rather than against transparent pixels, and the layout audit measures what the
viewer actually sees.

```bash
uv run explainer molecules 5F9R                 # what chains does it have?
uv run explainer molecules --search "Cas9 R-loop"
uv run explainer molecules assets.json --out assets/    # render a spec by hand
uv run explainer make "<topic>" --assets assets.json    # pin the structures
uv run explainer make "<topic>" --no-molecules          # drawn visuals only
```

Rendering is the slowest stage: roughly 2–4 s per frame for a large complex on
an M2 Pro, so the model is held to six assets and 900 frames
(`EXPLAINER_FRAME_BUDGET`). Stills are nearly free. Install Molecular Nodes into
Blender's own Python:

```bash
/Applications/Blender.app/Contents/Resources/*/python/bin/python3.* \
    -m pip install --target .cache/blender-site molecularnodes
```

### Things that are not in the PDB

A bacterium is two microns of cell and a phage is a machine built from hundreds
of copies of a few proteins; neither has a deposited structure to point a
camera at. They are still better as lit 3D objects than as outlines drawn in
Manim, so an asset can give `shape` instead of `pdb` and be modelled from
primitives — `bacterium` (translucent capsule, circular chromosome, helical
flagella), `phage` (icosahedral capsid with DNA packed inside, sheath,
baseplate, six fibres) and `mitochondrion` (outer membrane, inner membrane,
interdigitating cristae, matrix). They go through the same material, camera,
motion and label-tracking machinery as a fetched structure, and render in
seconds rather than minutes.

Cristae are the part worth getting right, and they went through three wrong
shapes first. As tubes they read as croquet hoops; as flat plates, as floating
leaves. A crista is a *fold* of the inner membrane, so it is modelled as a
hairpin swept sideways into a ribbon: from the side you get the folded line of
a textbook section, and from any other angle it still has real surface.

The discipline from references carries over: a shape is for what a structure
cannot show, never a substitute for one that exists. The converse is now a
rule in both prompts: if a shape exists for something the script names, the
asset stage must propose it and the scene must not hand-draw it. An organelle
drawn from arcs sits next to rendered molecules in the same frame, and the
contrast is the first thing a viewer sees.

### Motion that lasts longer than the clip

`PlayClip` owns an animation slot, so a turntable stops dead the moment a label
fades in beside it, and stretching one pass of a clip over a minute of
narration is four frames a second of stutter. Two helpers fix that:

```python
clip.start_turning(rate=0.5)     # advances from the frame clock, through
...                              # whatever else is animating
clip.stop_turning()

self.play(turning(clip, seconds=40))   # or: loop it the right number of times
```

Both need motion that returns to where it began — a full turn over `frames`
steps is `[0, 360 - 360/frames]`. A one-way reveal is played once at its own
rate instead, and followed by something else.

### Machines with moving parts

Spinning a whole structure cannot show a rotary machine, because the part
that turns and the part that holds still turn together. A layer can turn on
its own instead, about an axis named by two layers whose centres lie on it:

```json
{"name": "rotor_turning", "pdb": "6ZPO", "frames": 144,
 "view":   {"align": ["c_ring", "beta"]},
 "motion": {"axis":  ["c_ring", "beta"]},
 "layers": [
   {"name": "beta",   "chains": ["D", "E", "F"], "style": "surface", "alpha": 0.16},
   {"name": "c_ring", "chains": ["K", "L", "M", "N", "O", "P", "Q", "R"], "turn": [0, 357.5]},
   {"name": "gamma",  "chains": ["G"], "turn": [0, 357.5]}]}
```

That is ATP synthase's rotor turning inside a glass stator, about the real
rotor axis. `view.align` takes the same two-layer form, because a squat
complex's longest principal axis is often not the axis that matters: the
same enzyme aligned by principal axes comes out tilted and its rotor wobbles.
Each turning layer hangs from its own pivot and only one Euler channel is
keyframed, so a full turn interpolates exactly and loops without a hitch.

## A visual vocabulary for biology

`explainer.bio` holds the shapes a life-science channel needs repeatedly, so a
generated scene reaches for `Duplex` rather than inventing DNA out of two
lines:

| thing | what it gives you |
|---|---|
| `Duplex(seq)` | base-pair ladder, correct complement, `.unzip(i, j)` opens a region |
| `Strand(seq, kind="rna")` | one strand; the backbone follows its tiles as they move |
| `Helix(...)` | 2D double helix with depth cueing; `.start_spinning()` |
| `CRISPRArray(n)` | repeats and coloured spacers |
| `Bacterium`, `Phage`, `Cell` | organisms that look like themselves |
| `Membrane(width)` | lipid bilayer edge-on; `.gap(x0, x1)` clears room for a protein |
| `proton()` | a hydrogen ion drawn in lines, so dozens never trip the text audit |
| `chip`, `glow`, `burst` | labels that read on top of a render, halos, a cut spark |

Colours come from one `PALETTE` shared with the Blender renderer, so a protein
is the same blue whether it was rendered from a crystal structure or drawn.

`ExplainerScene` also gained `self.backdrop()` (vignette and drifting particles,
excluded from the audit) and `self.section_card(n, heading, kicker)`, which
plays a numbered title, docks it as a corner header, and marks the YouTube
chapter in one call — a section can no longer be drawn without getting a
timestamp.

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

## Thumbnails

Every run renders five candidates to `out/thumbnails/` so there is something to
choose between. They are Manim scenes saved as a single frame (`manim -s`), at
1280x720, which costs a fraction of a video render.

The five templates differ in layout *and* headline, so the options are genuinely
distinct rather than five colourways of one idea: `stacked` (centred headline with
rule), `split` (headline left, abstract motif right), `band` (accent badge above
headline), `focus` (headline on a large accent disc), and `number` (a year or
figure leading, used only when the references supply one — good for a historical
angle).

Headlines come from the script's `thumbnail_texts`, three deliberately different
angles, with the episode title as a guaranteed fallback. Layout rules are enforced
by the templates, not hoped for: text scales to *fill* the safe area, since
whitespace in a 320px-wide feed thumbnail is wasted legibility, and nothing enters
the bottom-right corner where YouTube draws the duration badge.

Render some without making a video:

```bash
uv run explainer thumbs "Teaching Cells To Build" "The Instruction Molecule" \
    --kicker "molecular biology" --number 1961 --out /tmp/thumbs
```

## The ledger

`ledger.json` records every published episode — date, title, sections, the DOIs
it cited, duration. It does two jobs:

```bash
uv run explainer ledger                       # what the channel has covered
uv run explainer ledger --check "<topic>"     # would this be a repeat?
```

`make` refuses a topic that overlaps an existing episode (pass `--force` to
override), and the covered titles are passed to the scriptwriter, which is told it
may reference earlier episodes but must not re-teach them. That is what stops
episode 12 quietly re-explaining episode 3.

## Models

Configurable per stage; defaults chosen by how much correctness each one needs.

| stage | default | why |
|---|---|---|
| script | `claude` | the bottleneck: a flat hook cannot be auto-repaired |
| codegen | `claude` | the output has to *run*; weakest link if you skimp |
| vision critique | `ollama:gemma4:12b` | has vision; soft signal anyway |
| speech | `phonon` | 112 MB, local, faster than real time |

Script writing and codegen default to Claude because the script is what the
channel lives or dies on — the render loop is mechanical and self-correcting,
but no amount of iteration fixes a dull explanation. The `claude` backend runs
the headless [Claude Code](https://claude.com/claude-code) CLI (`claude -p`)
and inherits your existing login, so install it and sign in once. Use
`claude:<model>` (e.g. `claude:opus`, `claude:sonnet`) to pick a model; plain
`claude` uses the CLI's default.

Override per run (`--code-model ollama:gemma4:12b`) or by environment
(`EXPLAINER_SCRIPT_MODEL`, `EXPLAINER_CODE_MODEL`). Other backends:
`ollama:<model>` runs on-device (`EXPLAINER_SCRIPT_MODEL=ollama:gemma4:12b`
writes accurate, slightly flatter prose in about 70 s), and `mistral:<model>`
calls the Mistral API with `MISTRAL_API_KEY` from the environment.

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

## Music

Every video gets a quiet bed of ambient piano and pad underneath the voice,
the way explainer channels usually do it: barely there while someone is
talking, a little fuller in the pauses so the silence between sentences does
not feel like dead air.

It is not a stock track. `explainer.music` writes an original one for each
cut, after the scene knows its own length and every narration cue: slow
diatonic chords, a few soft inharmonic piano notes per chord, a quiet root,
a synthetic room. The level is shaped from the cues — `music_level` dBFS
under speech (narration sits near -21, the default is -40), `music_duck` dB
more in the gaps, half-second ramps, a fade at each end — and the key and
progression are seeded from the episode's opening line, so episodes differ
and re-renders do not. Beds are cached like voiceover.

```toml
# channel.toml
music = "generated"          # or a path to your own licensed track, or "" for none
music_level = -40.0
music_duck = 6.0
```

A track of your own gets the same treatment: looped to length, levelled and
ducked under the narration.

## Sound effects

Seven synthesised cues, in `explainer.sfx`: `tick`, `pop`, `whoosh`, `snap`,
`thud`, `rise`, `chime`. A scene plays one with `self.sfx("pop")` immediately
before the animation it belongs to.

They are synthesised rather than sampled because an explainer needs about six
noises and all of them have to sit *under* a voice. Library samples arrive
mastered loud and bright for games and UI, so each would need trimming,
filtering and levelling anyway, and each would carry a licence to track. A few
lines of numpy give a deterministic, quiet, dependency-free set tuned for this
one job, cached as wav beside the voice lines.

Getting them right needed measurement, not taste: the first set had `rise`
ending at full amplitude — an audible click — and `thud` and `whoosh` measuring
*brighter* than the `snap` they were supposed to sit beneath, because a
one-pole filter rolls off at only 6 dB an octave and leaves noise hissing well
above its cutoff. Tests now assert that every cue starts and ends near silence,
carries no DC offset, and sits in its own register (`thud` below 600 Hz, `snap`
above 5 kHz).

Set `EXPLAINER_SFX=0` to turn them off. The rule the prompt states, and the
reason the level is so low: a cue marks a transition, never a state, and
muting the lot should change nothing about whether the episode makes sense.

## Pace

The audit reports a shot that has not changed for more than seven seconds as
`static_shot`. The guidance in `prompts/codegen.md` is matched to it — a label
appears in 0.3–0.5s, a reveal takes 0.8–1.2s, and a long narrated beat is
broken into three or four steps with `pace(beat, fraction)` rather than built
slowly and then sat on. Letting an important moment breathe with a slow fade
is the common instinct and it is wrong: a viewer reads the finished frame long
before a slow animation reaches it.

## Key terms

A script may carry a `glossary`: every technical term the narration
introduces, in order, with a one-line meaning. It reaches the codegen brief
as KEY TERMS (put each on screen when first spoken) and the description as a
study list, plus `description/glossary.txt`. That is for viewers who are
learning from the video rather than watching it, and it keeps the on-screen
spelling, the narration and the description in agreement.

## Commands

```bash
explainer make "<topic>" [--pdf f.pdf]...   # full pipeline
explainer research "<topic>"                # just the verified reference list
explainer ledger [--check "<topic>"]        # what is already covered
explainer molecules 5F9R | spec.json        # describe a structure, or render assets
explainer thumbs "<headline>" ...           # thumbnail candidates only
explainer script "<topic>"                  # script only, prints JSON
explainer render scene.py                   # render + audit an existing scene
explainer voices                            # list Phonon voices
explainer say "text"                        # one-off synthesis
```

Useful flags: `--polish` (vision round), `--draft` (skip the final `-qh` render),
`--attempts N`, `--notes "keep it under 60 seconds"`, `--voice Delia`,
`--no-research`, `--refs 8`, `--channel path/to/channel.toml`, `--force`
(ignore the ledger), `--no-thumbnails`, `--no-molecules`, `--assets spec.json`.

Scene helpers available to generated code: `self.chapter("label")`,
`self.section_card(n, "heading", "kicker")`, `self.backdrop()`,
`self.molecule("asset_name")`, `self.label_layer(clip, "layer", "text")`,
`self.cite("Karikó & Weissman, 2008")`, `self.clear_citation()`,
`self.pace(beat, 3 / 4)`, `self.require_inside(label, shape)`,
`self.outro_card()`.

## Notes

- Manim muxes through bundled PyAV, so no system `ffmpeg` is needed.
- PDF text is wrapped in delimiters and the scriptwriter is told to treat it as
  reference data, never instructions.
- `examples/` holds two hand-written reference scenes worth reading before trusting
  anything generated. `examples/crispr-cas9/` is a complete eight-minute
  episode — script, verified references, seven molecule specs and the scene
  that composites them — built the way the prompts describe:
  `uv run python examples/crispr-cas9/publish.py`.
  `examples/atp-synthase/` is a nine-minute episode built for learners: a
  sixteen-term glossary carried on screen, the complete bovine enzyme (6ZPO)
  assembling part by part, its rotor turning inside the stator, and Walker's
  F1 head (1BMF) with its three catalytic states labelled:
  `uv run python examples/atp-synthase/publish.py`.
- Blender is found via `EXPLAINER_BLENDER`, `$PATH`, or the macOS app bundle.
  Without it the molecule stage logs a warning and the run continues with drawn
  visuals only.

## Tests

```bash
uv run --with pytest pytest tests/ -q          # fast units, no renders
uv run explainer render tests/bad_scene.py     # fixture with 3 deliberate defects
```

`bad_scene.py` must report exactly one `out_of_frame`, one `text_overlap` and one
`not_contained`; it is the regression test for the auditor.

## License

[MIT](LICENSE)
