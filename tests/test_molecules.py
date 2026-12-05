"""Structure handling: parsing, validation, caching and the crop/remap maths.

Nothing here touches the network or launches Blender. The rules being pinned
are the ones that protect the channel: a PDB id is never trusted on a model's
say-so, a layer cannot name a chain the structure does not have, and the
coordinates handed to Manim still point at the right part of the molecule
after frames are cropped.
"""

from __future__ import annotations

import json

import pytest

from explainer import molecules as mol

CIF_LOOP = """\
data_TEST
#
loop_
_entity.id
_entity.type
_entity.pdbx_description
1 polymer 'CRISPR-associated endonuclease Cas9/Csn1'
2 polymer 'RNA (97-MER)'
3 polymer "DNA (5'-D(*CP*CP*A)-3')"
4 water   water
#
loop_
_entity_poly.entity_id
_entity_poly.type
_entity_poly.pdbx_seq_one_letter_code_can
_entity_poly.pdbx_strand_id
1 'polypeptide(L)'     MDKKYSIGLD A,D
2 polyribonucleotide   GGAUCCGUUA B,E
3 'polydeoxyribonucleotide' CCAGCCAAGC C,F
#
"""

CIF_KEYVALUE = """\
data_TEST
#
_entity.id                1
_entity.type              polymer
_entity.pdbx_description  'CRISPR-ASSOCIATED ENDONUCLEASE CAS9/CSN1'
#
_entity_poly.entity_id    1
_entity_poly.type         'polypeptide(L)'
_entity_poly.pdbx_seq_one_letter_code_can
;GAASMDKKYSIGLDIGTNSVGWAVITDEYKVPSKKFKVLGNTDRHSIKKNLIGALLFDSG
ETAEATRLKRTARRRYTRRKNRICYLQEIFSNEMAKVDDSFFHRLEESFLVEEDKKHERH
;
_entity_poly.pdbx_strand_id  A,B
#
"""


def _write(tmp_path, text, name="TEST.cif"):
    p = tmp_path / name
    p.write_text(text)
    return p


def test_parse_chains_from_loop(tmp_path):
    chains = mol.parse_chains(_write(tmp_path, CIF_LOOP))
    by_id = {c.id: c for c in chains}
    assert set(by_id) == {"A", "D", "B", "E", "C", "F"}
    assert by_id["A"].kind == "protein"
    assert by_id["B"].kind == "rna"
    assert by_id["C"].kind == "dna"
    assert "Cas9" in by_id["A"].description
    assert by_id["A"].residues == 10


def test_parse_chains_from_key_value_block(tmp_path):
    """A single-entity structure writes key/value pairs, not a loop (e.g. 4CMP)."""
    chains = mol.parse_chains(_write(tmp_path, CIF_KEYVALUE))
    assert [c.id for c in chains] == ["A", "B"]
    assert chains[0].kind == "protein"
    assert chains[0].residues == 120  # the multi-line sequence is joined, not truncated


def test_verify_rejects_a_non_pdb_id():
    with pytest.raises(mol.StructureError):
        mol.verify("not-an-id")
    with pytest.raises(mol.StructureError):
        mol.verify("ABCD")  # a PDB id always starts with a digit


def test_asset_validation_catches_invented_chains(tmp_path):
    structure = mol.Structure(pdb_id="5F9R", title="t", path=_write(tmp_path, CIF_LOOP),
                              chains=mol.parse_chains(_write(tmp_path, CIF_LOOP)))
    good = mol.Asset(name="ok", pdb="5F9R", layers=[mol.Layer("protein", chains=["A"])])
    assert good.validate(structure) == []

    bad = mol.Asset(name="bad", pdb="5F9R", layers=[mol.Layer("protein", chains=["Z"])])
    problems = bad.validate(structure)
    assert problems and "Z" in problems[0]


def test_asset_validation_catches_bad_names_styles_and_budget():
    a = mol.Asset(name="Not Snake", pdb="xxxx",
                  layers=[mol.Layer("l", style="glitter")], frames=5000)
    problems = " ".join(a.validate(None))
    assert "snake_case" in problems
    assert "not a PDB id" in problems
    assert "glitter" in problems
    assert "frames" in problems


def test_asset_with_no_layers_is_rejected():
    assert "at least one layer" in " ".join(mol.Asset(name="x", pdb="5F9R", layers=[]).validate(None))


def test_auto_layers_splits_by_molecule_type(tmp_path):
    structure = mol.Structure(pdb_id="T", title="t", path=_write(tmp_path, CIF_LOOP),
                              chains=mol.parse_chains(_write(tmp_path, CIF_LOOP)))
    layers = mol.auto_layers(structure)
    names = [l.name for l in layers]
    assert "protein" in names and "rna" in names
    assert any(n.startswith("dna") for n in names)
    # the two DNA strands get different colours, so a duplex is readable
    dna = [l for l in layers if l.name.startswith("dna")]
    assert len({l.color for l in dna}) == len(dna)


def test_spec_hash_changes_with_the_renderer(monkeypatch, tmp_path):
    spec = {"structure": "x.cif", "layers": [{"name": "a"}]}
    before = mol._spec_hash(spec)
    other = tmp_path / "render_molecule.py"
    other.write_text("# a different renderer")
    monkeypatch.setattr(mol, "BLENDER_SCRIPT", other)
    assert mol._spec_hash(spec) != before, "a renderer change must invalidate cached frames"


def _renderer_edit(monkeypatch, tmp_path, mutate, which="render_molecule.py"):
    """Apply a real edit to a copy of the real renderer, and re-key three specs.

    Both renderer files are copied, because the cache key reads both: the
    Blender script, and the pure geometry the modelled shapes are built from.
    """
    specs = {"pdb": {"structure": "x.cif", "frames": 96, "layers": [{"name": "a"}]},
             "mito": {"shape": "mitochondrion", "frames": 1, "layers": [{"name": "outer"}]},
             "bact": {"shape": "bacterium", "frames": 96, "layers": [{"name": "body"}]}}
    before = {k: mol._spec_hash(dict(v)) for k, v in specs.items()}
    for name in ("render_molecule.py", "shapes_geom.py"):
        text = mol.BLENDER_SCRIPT.with_name(name).read_text()
        (tmp_path / name).write_text(mutate(text) if name == which else text)
    monkeypatch.setattr(mol, "BLENDER_SCRIPT", tmp_path / "render_molecule.py")
    after = {k: mol._spec_hash(dict(v)) for k, v in specs.items()}
    return {k for k in specs if before[k] != after[k]}


def test_a_new_shape_builder_does_not_invalidate_every_other_asset(monkeypatch, tmp_path):
    """Regression, and an expensive one: adding `_shape_mitochondrion` moved the
    key of every Cas9 render ever made, and 93 minutes of GPU went on
    re-rendering frames that were already correct."""
    moved = _renderer_edit(monkeypatch, tmp_path, lambda s: s.replace(
        "SHAPES = {",
        "def _shape_nucleus(part):\n    return _ellipsoid('n', 1, 1, 1)\n\n\nSHAPES = {"
    ).replace('"phage": _shape_phage', '"phage": _shape_phage, "nucleus": _shape_nucleus'))
    assert moved == set(), f"a new shape re-rendered {sorted(moved)}"


def test_a_comment_does_not_invalidate_anything(monkeypatch, tmp_path):
    moved = _renderer_edit(monkeypatch, tmp_path,
                           lambda s: s.replace("def main():", "# a note\ndef main():"))
    assert moved == set(), f"a comment re-rendered {sorted(moved)}"


def test_editing_a_shape_builder_invalidates_only_that_shape(monkeypatch, tmp_path):
    moved = _renderer_edit(monkeypatch, tmp_path,
                           lambda s: s.replace("def _shape_bacterium(part):",
                                               "def _shape_bacterium(part):\n    pass"))
    assert moved == {"bact"}, f"expected only the bacterium to move, got {sorted(moved)}"


def test_editing_the_shape_geometry_invalidates_shapes_but_not_structures(monkeypatch, tmp_path):
    """`shapes_geom` is folded in whole for a shape and not at all for a PDB
    asset: over-invalidating a shape costs seconds, re-rendering a structure
    costs twenty minutes."""
    moved = _renderer_edit(monkeypatch, tmp_path,
                           lambda s: s.replace("folds: int = 9", "folds: int = 11"),
                           which="shapes_geom.py")
    assert moved == {"mito", "bact"}, f"expected both shapes to move, got {sorted(moved)}"


def test_repointing_a_shape_at_another_builder_still_invalidates_it(monkeypatch, tmp_path):
    """The dispatch table is excluded from the digest, so the builder it
    resolves to has to be folded in by name instead."""
    moved = _renderer_edit(monkeypatch, tmp_path, lambda s: s.replace(
        '"mitochondrion": _shape_mitochondrion', '"mitochondrion": _shape_phage'))
    assert "mito" in moved, "a shape pointed at a different builder kept its key"


@pytest.mark.parametrize("edit", [
    ("helper", lambda s: s.replace("def _ellipsoid(name, rx, ry, rz, u=64, v=36)",
                                   "def _ellipsoid(name, rx, ry, rz, u=32, v=36)")),
    ("lights", lambda s: s.replace("def add_lights(center: Vector, radius: float, spec):",
                                   "def add_lights(center: Vector, radius: float, spec):\n"
                                   "    radius *= 1.1")),
], ids=lambda e: e[0])
def test_shared_renderer_code_still_invalidates_everything(monkeypatch, tmp_path, edit):
    """The narrowing must not go so far that a real change ships stale frames."""
    moved = _renderer_edit(monkeypatch, tmp_path, edit[1])
    assert moved == {"pdb", "mito", "bact"}, f"{edit[0]} only moved {sorted(moved)}"


def test_spec_hash_is_stable_and_order_independent():
    a = {"structure": "x.cif", "frames": 2, "layers": [{"name": "a"}]}
    b = {"frames": 2, "layers": [{"name": "a"}], "structure": "x.cif"}
    assert mol._spec_hash(a) == mol._spec_hash(b)
    assert mol._spec_hash({**a, "frames": 3}) != mol._spec_hash(a)


def test_crop_frames_trims_margin_and_remaps_coordinates(tmp_path):
    np = pytest.importorskip("numpy")
    from PIL import Image as PILImage

    # A 100x100 frame with content only in x[40,60), y[20,40).
    arr = np.zeros((100, 100, 4), dtype=np.uint8)
    arr[20:40, 40:60] = 255
    src = tmp_path / "frame_0001.png"
    PILImage.fromarray(arr).save(src)

    meta = {
        "width": 100, "height": 100, "fps": 24,
        "layers": {"blob": {"frames": [1], "centroid": [[0.5, 0.3]],
                            "bbox": [[0.4, 0.2, 0.6, 0.4]]}},
    }
    dest = tmp_path / "out"
    dest.mkdir()
    frames, out = mol.crop_frames([src], meta, dest, pad=0.0)

    assert len(frames) == 1
    assert out["width"] == 20 and out["height"] == 20
    assert out["crop"] == [40, 20, 60, 40]
    # the blob's centre was at (0.5, 0.3) of the full frame: dead centre of the crop
    cx, cy = out["layers"]["blob"]["centroid"][0]
    assert cx == pytest.approx(0.5, abs=1e-3)
    assert cy == pytest.approx(0.5, abs=1e-3)
    # and its bbox now fills the cropped frame
    assert out["layers"]["blob"]["bbox"][0] == pytest.approx([0.0, 0.0, 1.0, 1.0], abs=1e-3)
    assert json.dumps(out)  # still JSON-serialisable (no numpy scalars)


def test_crop_frames_survives_an_empty_frame(tmp_path):
    np = pytest.importorskip("numpy")
    from PIL import Image as PILImage

    src = tmp_path / "frame_0001.png"
    PILImage.fromarray(np.zeros((40, 60, 4), dtype=np.uint8)).save(src)
    dest = tmp_path / "out"
    dest.mkdir()
    frames, out = mol.crop_frames([src], {"width": 60, "height": 40, "layers": {}}, dest)
    assert len(frames) == 1 and out["crop"] == [0, 0, 60, 40]


def test_asset_round_trips_through_dict():
    a = mol.Asset(name="x", pdb="5F9R", frames=24,
                  layers=[mol.Layer("p", chains=["A"], alpha=[1.0, 0.2], fade=[0.1, 0.9])],
                  view={"rotation": [0, 0, 60]}, motion={"spin": [0, 70]})
    b = mol.Asset.from_dict(a.to_dict())
    assert b.to_dict() == a.to_dict()


def test_from_dict_ignores_unknown_keys():
    """A model will invent fields; they must not crash the stage."""
    a = mol.Asset.from_dict({"name": "x", "pdb": "5F9R", "vibe": "cinematic",
                             "layers": [{"name": "p", "chains": ["A"], "sparkle": True}]})
    assert a.name == "x" and a.layers[0].chains == ["A"]


def test_brief_mentions_every_asset_and_its_structure():
    manifest = {"assets": {"hero": {"pdb": "5F9R", "title": "Cas9 R-loop", "kind": "clip",
                                    "frames": ["a.png"] * 48, "fps": 24,
                                    "layers": {"protein": {}, "rna": {}},
                                    "caption": "the hero shot"}}}
    text = mol.brief(manifest)
    assert "hero" in text and "5F9R" in text and "protein" in text and "the hero shot" in text


def test_brief_is_empty_without_assets():
    assert mol.brief({"assets": {}}) == ""


def test_blender_script_is_valid_python():
    """It is never imported here (it needs bpy), so nothing else would catch a typo."""
    import ast
    ast.parse(mol.BLENDER_SCRIPT.read_text())


def test_find_blender_prefers_the_environment(monkeypatch, tmp_path):
    fake = tmp_path / "blender"
    fake.write_text("#!/bin/sh\n")
    monkeypatch.setenv("EXPLAINER_BLENDER", str(fake))
    assert mol.find_blender() == str(fake)


def test_render_asset_refuses_an_unverified_structure(monkeypatch, tmp_path):
    """Nothing reaches Blender before RCSB has confirmed the entry exists."""
    def boom(pdb, cache=None):
        raise mol.StructureError(f"PDB {pdb} does not exist on RCSB")

    monkeypatch.setattr(mol, "fetch", boom)
    monkeypatch.setattr(mol, "find_blender", lambda: "/nonexistent/blender")
    asset = mol.Asset(name="ghost", pdb="9ZZZ", layers=[mol.Layer("p", chains=["A"])])
    with pytest.raises(mol.StructureError, match="does not exist"):
        mol.render_asset(asset, cache=tmp_path)


def test_render_manifest_records_failures_without_losing_the_run(monkeypatch, tmp_path):
    def boom(asset, cache=None, timeout=3600, log=None):
        raise mol.StructureError("blender exploded")

    monkeypatch.setattr(mol, "render_asset", boom)
    manifest = mol.render_manifest(
        [mol.Asset(name="a", pdb="5F9R", layers=[mol.Layer("p")])], tmp_path / "assets")
    assert manifest["assets"] == {}
    assert "blender exploded" in manifest["errors"]["a"]
    assert (tmp_path / "assets" / "manifest.json").exists(), "the scene still needs a manifest"


def test_spec_hash_ignores_where_the_structure_file_lives(tmp_path, monkeypatch):
    """A render must not miss its cache because the cache root moved.

    Regression: the pipeline passed cfg.cache_dir (the *voiceover* cache) as the
    molecule cache root while everything else used .cache, and because the hash
    included the structure's absolute path the two roots produced different keys
    for identical work — 913 rendered frames were re-rendered from scratch.
    """
    script = tmp_path / "render.py"
    script.write_bytes(b"# renderer")
    monkeypatch.setattr(mol, "BLENDER_SCRIPT", script)

    cif = b"data_1ABC\n_entry.id 1ABC\n"
    here, there = tmp_path / "a" / "1ABC.cif", tmp_path / "b" / "1ABC.cif"
    for p in (here, there):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(cif)

    spec = {"name": "x", "pdb": "1ABC", "frames": 2, "layers": []}
    assert (mol._spec_hash({**spec, "structure": str(here)})
            == mol._spec_hash({**spec, "structure": str(there)}))

    # but different structure *contents* must still key differently
    there.write_bytes(cif + b"_extra.field 1\n")
    assert (mol._spec_hash({**spec, "structure": str(here)})
            != mol._spec_hash({**spec, "structure": str(there)}))


def test_asset_cache_is_not_the_voiceover_cache():
    """These two caches have different lifetimes and sizes; keep them apart."""
    from pathlib import Path

    from explainer.config import Config

    cfg = Config()
    assert Path(cfg.asset_cache_dir) != Path(cfg.cache_dir)
    assert Path(cfg.cache_dir) not in Path(cfg.asset_cache_dir).parents


def test_a_shape_asset_needs_no_pdb_and_names_real_parts():
    """Cells and virions are modelled, not fetched; the parts list is the contract."""
    good = mol.Asset.from_dict({
        "name": "cell", "shape": "bacterium", "frames": 96,
        "layers": [{"name": "body"}, {"name": "nucleoid"}, {"name": "flagella"}]})
    assert good.validate(None) == []
    assert good.pdb == ""

    wrong_part = mol.Asset.from_dict({
        "name": "cell", "shape": "bacterium", "layers": [{"name": "capsid"}]})
    assert "has no such part" in " ".join(wrong_part.validate(None))

    unknown = mol.Asset.from_dict({
        "name": "cell", "shape": "amoeba", "layers": [{"name": "body"}]})
    assert "unknown shape" in " ".join(unknown.validate(None))


def test_an_asset_is_a_structure_or_a_shape_but_not_both():
    both = mol.Asset.from_dict({
        "name": "mix", "pdb": "5F9R", "shape": "phage", "layers": [{"name": "head"}]})
    assert "not both" in " ".join(both.validate(None))


def test_a_structure_asset_still_demands_a_real_pdb_id():
    bad = mol.Asset.from_dict({"name": "x", "pdb": "nope", "layers": [{"name": "a"}]})
    assert "is not a PDB id" in " ".join(bad.validate(None))


def test_shape_parts_match_what_the_renderer_can_build():
    """The validator's part list and the Blender builders must not drift apart."""
    import re

    src = mol.BLENDER_SCRIPT.read_text()
    for shape, parts in mol.SHAPE_PARTS.items():
        body = src[src.index(f'def _shape_{shape}('):]
        body = body[:body.index('\n\ndef ')]
        built = set(re.findall(r'if part == "(\w+)"', body))
        assert built == set(parts), f"{shape}: validator says {sorted(parts)}, renderer builds {sorted(built)}"


def test_an_empty_optional_field_does_not_change_the_cache_key(tmp_path, monkeypatch):
    """Adding `shape` to Asset must not invalidate every structure ever rendered."""
    script = tmp_path / "render.py"
    script.write_bytes(b"# renderer")
    monkeypatch.setattr(mol, "BLENDER_SCRIPT", script)

    spec = {"name": "x", "pdb": "5F9R", "frames": 2, "layers": [], "structure": "s.cif"}
    assert mol._spec_hash(spec) == mol._spec_hash({**spec, "shape": ""})
    assert mol._spec_hash(spec) != mol._spec_hash({**spec, "shape": "phage"})


def test_rewording_a_caption_does_not_re_render(tmp_path, monkeypatch):
    """The caption is a note for a human; it cannot change a single pixel."""
    script = tmp_path / "render.py"
    script.write_bytes(b"# renderer")
    monkeypatch.setattr(mol, "BLENDER_SCRIPT", script)

    spec = {"name": "x", "pdb": "5F9R", "frames": 2, "layers": [], "structure": "s.cif",
            "caption": "a slow quarter turn"}
    assert mol._spec_hash(spec) == mol._spec_hash({**spec, "caption": "a full turntable"})
    assert mol._spec_hash(spec) != mol._spec_hash({**spec, "frames": 3})


def _rotor(**motion):
    return mol.Asset.from_dict({
        "name": "rotor", "pdb": "6ZPO", "frames": 96, "motion": motion,
        "layers": [{"name": "c_ring", "chains": ["K"], "turn": [0, 356.25]},
                   {"name": "head", "chains": ["A"]}]})


def test_a_turning_layer_needs_an_axis_through_two_real_layers():
    """A rotor turning inside a stator: the axis is named by layers, not guessed."""
    assert any("motion.axis" in p for p in _rotor().validate())
    assert any("not layers" in p for p in _rotor(axis=["c_ring", "stalk"]).validate())
    assert any("two" in p for p in _rotor(axis=["c_ring", "c_ring"]).validate())
    assert _rotor(axis=["c_ring", "head"]).validate() == []


def test_turning_everything_is_a_spin_not_a_rotor():
    a = mol.Asset.from_dict({
        "name": "all", "pdb": "6ZPO", "frames": 24, "motion": {"axis": ["x", "y"]},
        "layers": [{"name": "x", "chains": ["K"], "turn": [0, 90]},
                   {"name": "y", "chains": ["A"], "turn": [0, 90]}]})
    assert any("motion.spin" in p for p in a.validate())


def test_turn_survives_the_round_trip_and_absence_keeps_old_cache_keys():
    asset = _rotor(axis=["c_ring", "head"])
    assert mol.Asset.from_dict(asset.to_dict()).layers[0].turn == [0, 356.25]
    plain = mol.Asset.from_dict({"name": "p", "pdb": "1BNA",
                                 "layers": [{"name": "dna", "chains": ["A"]}]}).to_dict()
    with_none = dict(plain, layers=[dict(plain["layers"][0], turn=None)])
    assert mol._spec_hash(plain) == mol._spec_hash(with_none)


def test_view_align_takes_an_axis_through_two_layers():
    """A squat complex's long axis is not its rotor axis, so it can be named."""
    ok = _rotor(axis=["c_ring", "head"])
    ok.view = {"align": ["c_ring", "head"]}
    assert ok.validate() == []
    ok.view = {"align": ["c_ring", "membrane"]}
    assert any("view.align" in p for p in ok.validate())
    ok.view = {"align": "z"}
    assert any("view.align" in p for p in ok.validate())
