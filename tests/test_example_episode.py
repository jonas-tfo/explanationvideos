"""The hand-written CRISPR episode is a regression target, so pin its invariants.

It is the reference for what a generated episode should look like, and it is
the only place where the whole chain — verified references, verified
structures, bio primitives, Blender clips, chapter markers — is exercised
together. None of this renders anything; it checks that the four files agree
with each other.
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest

EPISODE = Path(__file__).resolve().parents[1] / "examples" / "crispr-cas9"
pytestmark = pytest.mark.skipif(not EPISODE.exists(), reason="example episode not present")


@pytest.fixture(scope="module")
def script():
    return json.loads((EPISODE / "script.json").read_text())


@pytest.fixture(scope="module")
def scene_src():
    return (EPISODE / "scene.py").read_text()


@pytest.fixture(scope="module")
def references():
    return json.loads((EPISODE / "references.json").read_text())["references"]


@pytest.fixture(scope="module")
def assets():
    return json.loads((EPISODE / "assets.json").read_text())["assets"]


def test_scene_parses(scene_src):
    ast.parse(scene_src)


def test_narration_is_verbatim(script, scene_src):
    """The voice must say exactly what the script says, or the SRT lies."""
    spoken = [script["hook"]] + [s["narration"] for s in script["sections"]]
    for text in spoken:
        assert json.dumps(text) in scene_src, f"narration drifted: {text[:60]}..."


def test_every_section_becomes_a_chapter(script, scene_src):
    for section in script["sections"]:
        assert json.dumps(section["heading"]) in scene_src, section["heading"]
    # the first and last chapters are the fixed ones
    assert '"Introduction"' in scene_src and '"What next?"' in scene_src


def test_citations_only_name_verified_references(script, scene_src, references):
    known = {r["id"] for r in references}
    for section in script["sections"]:
        unknown = [c for c in section["cites"] if c not in known]
        assert not unknown, f"{section['id']} cites {unknown}, which were never fetched"

    # and what appears on screen must match a real reference's short form
    def short(r):
        last = [a.split()[-1] for a in r["authors"] if "�" not in a]
        who = (last[0] if len(last) == 1 else f"{last[0]} & {last[1]}" if len(last) == 2
               else f"{last[0]} et al.")
        if len(r["authors"]) != len(last) and len(last) < 3:
            who = f"{last[0]} et al."
        return f"{who}, {r['year']}"

    on_screen = set(re.findall(r'self\.cite\("([^"]+)"\)', scene_src))
    assert on_screen, "the episode shows no sources at all"
    assert on_screen <= {short(r) for r in references}, (
        f"on-screen credit with no verified source: "
        f"{on_screen - {short(r) for r in references}}")


def test_every_reference_resolves_to_a_doi(references):
    for r in references:
        assert r["doi"], f"{r['id']} ({r['title'][:40]}) has no DOI"
        assert r["doi"].startswith("https://doi.org/")


def test_asset_specs_are_valid(assets):
    from explainer.molecules import Asset

    names = set()
    for raw in assets:
        asset = Asset.from_dict(raw)
        # validate() without a Structure still checks names, styles, ids, budget
        assert asset.validate(None) == [], f"{asset.name}: {asset.validate(None)}"
        assert asset.name not in names, f"duplicate asset {asset.name}"
        names.add(asset.name)
        assert raw.get("caption"), f"{asset.name} has no caption for a human to check"


def test_scene_only_uses_assets_that_exist(scene_src, assets):
    declared = {a["name"] for a in assets}
    used = set(re.findall(r'self\.molecule\("([^"]+)"', scene_src))
    assert used, "the episode uses no rendered structures"
    assert used <= declared, f"scene asks for unrendered assets: {used - declared}"
    assert declared == used, f"rendered but never shown: {declared - used}"


def test_scene_only_labels_layers_that_exist(scene_src, assets):
    """Every label_layer must name a layer its clip actually has.

    Resolved per function scope with ast, because the same local name (`clip`)
    is reused in different chapter methods for different assets.
    """
    layers = {a["name"]: {l["name"] for l in a["layers"]} for a in assets}
    tree = ast.parse(scene_src)

    def call_name(node):
        f = node.func
        return f.attr if isinstance(f, ast.Attribute) else None

    def const_str(node):
        return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None

    checked = 0
    for func in (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)):
        bindings = {}
        for node in ast.walk(func):
            if not (isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)):
                continue
            # the clip is often built as self.molecule(...).shift(...), so look
            # for the molecule call anywhere inside the assigned expression
            for inner in ast.walk(node.value):
                if (isinstance(inner, ast.Call) and call_name(inner) == "molecule"
                        and inner.args):
                    bindings[node.targets[0].id] = const_str(inner.args[0])
                    break
        for node in ast.walk(func):
            if (isinstance(node, ast.Call) and call_name(node) == "label_layer"
                    and len(node.args) >= 2 and isinstance(node.args[0], ast.Name)):
                var, layer_name = node.args[0].id, const_str(node.args[1])
                asset = bindings.get(var)
                assert asset, f"{func.name}: label_layer on unknown clip {var!r}"
                assert layer_name in layers[asset], (
                    f"{func.name}: {asset} has no layer {layer_name!r} "
                    f"(has {sorted(layers[asset])})")
                checked += 1
    assert checked >= 5, "expected the episode to label several molecule layers"


def test_frame_budget_is_respected(assets):
    """Molecules are the expensive part; modelled shapes are nearly free.

    A PDB frame is minutes of Cycles on a big surface mesh, a bacterium is a
    capsule and three curves, so they are budgeted apart.
    """
    structures = sum(a.get("frames", 1) for a in assets if not a.get("shape"))
    shapes = sum(a.get("frames", 1) for a in assets if a.get("shape"))
    assert structures <= 950, f"{structures} structure frames is over an hour of rendering"
    assert shapes <= 400, f"{shapes} shape frames"


def test_narration_is_long_enough_for_the_runtime(script):
    """Hugh reads at about 2.9 words a second; the episode is meant to be ~8 minutes."""
    words = len(script["hook"].split()) + sum(len(s["narration"].split())
                                              for s in script["sections"])
    minutes = words / 2.9 / 60
    assert 6.5 <= minutes <= 9.5, f"{words} words is {minutes:.1f} minutes of narration"


def test_narration_is_written_for_the_ear(script):
    """TTS reads punctuation and notation badly; the scriptwriter prompt forbids both."""
    spoken = [script["hook"]] + [s["narration"] for s in script["sections"]]
    for text in spoken:
        for bad in ("(", ")", "*", "#", "- ", "e.g.", "i.e.", "%"):
            assert bad not in text, f"{bad!r} in narration: {text[:60]}..."
        assert not re.search(r"\bR\d+\b", text), "a citation id is spoken aloud"


def test_the_shape_table_in_the_prompt_matches_what_can_be_built():
    """A shape advertised to the model that the renderer cannot build is a
    guaranteed failed asset; one the renderer has but the prompt hides is never
    proposed, and the model hand-draws the thing instead."""
    from explainer.molecules import SHAPE_PARTS

    prompt = (EPISODE.parents[1] / "prompts" / "assets.md").read_text()
    table = set(re.findall(r"^\| `([a-z_]+)` \| ", prompt, re.M))
    assert table == set(SHAPE_PARTS), (
        f"prompt advertises {sorted(table)}, renderer builds {sorted(SHAPE_PARTS)}")

    for shape, parts in SHAPE_PARTS.items():
        row = next(l for l in prompt.splitlines() if l.startswith(f"| `{shape}` |"))
        for part in parts:
            assert f"`{part}`" in row, f"{shape} row does not mention part {part!r}"


def test_the_codegen_prompt_does_not_offer_a_hand_drawn_organelle():
    """Regression: `Mitochondrion()` was advertised as a drawing primitive, so
    an episode drew one in Manim beside Blender-rendered molecules."""
    prompt = (EPISODE.parents[1] / "prompts" / "codegen.md").read_text()
    assert "Mitochondrion(" not in prompt
    assert "Never hand-draw" in prompt

    import explainer.bio as bio
    assert "Mitochondrion" not in bio.__all__, "still exported as a default"
