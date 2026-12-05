# ATP Synthase: The Rotary Motor That Powers Your Cells

A nine-minute episode written for people who want to come away knowing the
parts by name, not just the gist.

```bash
uv run python examples/atp-synthase/publish.py
```

| file | what it is |
|---|---|
| `script.json` | hook, six sections, citation ids per section, and a sixteen-term glossary |
| `references.json` | twelve references, each fetched from OpenAlex by DOI and verified |
| `assets.json` | five molecule specs from two real PDB entries |
| `scene.py` | the Manim scene; reads its narration from `script.json`, so it is verbatim |
| `publish.py` | pins the three LLM stages, then runs the normal pipeline |

## Teaching the vocabulary

Every term in the glossary gets a card in the lower left the first time the
narration says it, spelled exactly as the description's "Key terms" list
spells it. The narration always says a part's name and then its job ("subunit
a, which does not turn"), so each word is attached to a picture.

The render colours are a key that holds for the whole episode: rotor parts
are greens and teals (c-ring, γ, δ and ε), stator parts blues and violets
(subunit a, peripheral stalk, OSCP), and the head is Walker's red α and gold β.
The drawn diagrams use the same colours.

## The structures

| asset | PDB | what it shows |
|---|---|---|
| `synthase_hero` | 6ZPO | the whole bovine enzyme, every subunit coloured by part, turntable |
| `synthase_assembly` | 6ZPO | the parts flying in, in the order the narration names them |
| `rotor_turning` | 6ZPO | the stator as glass, holding still, while the rotor turns inside it |
| `fo_closeup` | 6ZPO | the c-ring turning past subunit a; Glu58 on each c subunit, aArg159 |
| `f1_bottom` | 1BMF | Walker's 1994 head from the membrane side: βTP, βDP, βE round γ |

Checked against the files rather than taken on trust: in 1BMF, chain D holds
ADP (βDP), chain F holds AMP-PNP (βTP) and chain E is empty (βE); in 6ZPO,
residue 58 of all eight c subunits is glutamate and subunit a has Arg159.
Chain J of 6ZPO, the bound inhibitor protein IF1, is deliberately left out.

The rotor shots depend on the renderer's per-layer `turn` and two-layer
`view.align`: the axis runs through the centres of the c-ring and the β
subunits, both of which sit on the real rotor axis. Fly-in offsets in
`synthase_assembly` are along that axis, which in the deposited coordinates
is almost exactly z.

577 frames, roughly an hour and a half of Cycles on an M2 Pro GPU, cached by
spec hash in `.cache/blender`.

## Music

The episode is the first with the generated music bed: an original ambient
piano and pad, fitted to the cut, at -40 dBFS under the voice and 6 dB fuller
in the pauses. See "Music" in the top-level README.
