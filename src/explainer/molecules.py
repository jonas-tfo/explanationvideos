"""Real molecular structures, rendered in Blender, composited into Manim.

The rule is the same one the citations follow: **structures are fetched, never
generated.** A model may *ask* for "Cas9 bound to guide RNA and DNA", but a PDB
id only reaches Blender after RCSB has confirmed it exists, and its title is
recorded in the manifest so a human can check the right thing was drawn.

    asset spec (JSON)  ──►  fetch + verify on RCSB  ──►  blender -b render_molecule.py
                                                              │
         runs/<run>/assets/manifest.json  ◄── frames + meta ──┘   (cached by spec hash)
                    │
                    └──►  ExplainerScene.molecule("cas9")  → MoleculeClip mobject

An asset is a list of *layers* (a chain selection + style + colour, each
optionally fading or flying in) plus a camera move. That is a deliberately
small vocabulary: a spec is something a scriptwriter model can produce reliably
and a human can read, and the Blender side stays deterministic and cacheable.
"""

from __future__ import annotations

import ast
import functools
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tokenize
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path

RCSB_FILES = "https://files.rcsb.org/download"
RCSB_ENTRY = "https://data.rcsb.org/rest/v1/core/entry"
RCSB_SEARCH = "https://search.rcsb.org/rcsbsearch/v2/query"
USER_AGENT = "explainer-molecules/0.1"
PDB_ID = re.compile(r"^[0-9][A-Za-z0-9]{3}$")

ROOT = Path(__file__).resolve().parents[2]
BLENDER_SCRIPT = Path(__file__).resolve().parent / "blender" / "render_molecule.py"
STYLES = ("cartoon", "ribbon", "surface", "spheres", "sticks", "ball_and_stick", "builtin")

# Palette shared with explainer.bio so a protein is the same colour in a
# Blender render and in a hand-drawn Manim diagram.
# Parts of the modelled organisms the Blender renderer can build. These are not
# fetched from anywhere: a cell and a virion have no deposited structure, and a
# lit 3D model reads better than the same thing drawn flat in Manim.
SHAPE_PARTS = {
    "bacterium": ("body", "nucleoid", "flagella"),
    "phage": ("head", "dna", "tail", "baseplate", "fibers"),
    "mitochondrion": ("outer", "inner", "cristae", "matrix"),
}

PALETTE = {
    "protein": "#7aa2f7",
    "rna": "#f7a541",
    "dna": "#4fd1c5",
    "dna2": "#9ae6b4",
    "highlight": "#ff5c8a",
    "ligand": "#e0e0e0",
}


class StructureError(RuntimeError):
    pass


def _default_cache() -> Path:
    return Path(os.environ.get("EXPLAINER_STRUCTURE_CACHE", ROOT / ".cache"))


def _get(url: str, timeout: float = 60, data: bytes | None = None) -> bytes:
    headers = {"User-Agent": USER_AGENT}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.URLError as exc:
        # RCSB serves a chain that some bundled OpenSSL builds cannot complete,
        # while the system curl (which uses the OS trust store) verifies it
        # fine. Fall back to curl rather than ever disabling verification.
        if "CERTIFICATE_VERIFY_FAILED" not in str(exc) or not shutil.which("curl"):
            raise
        return _curl(url, headers, data, timeout)


def _curl(url: str, headers: dict, data: bytes | None, timeout: float) -> bytes:
    cmd = ["curl", "-sS", "--fail", "--max-time", str(int(timeout)), url]
    for k, v in headers.items():
        cmd += ["-H", f"{k}: {v}"]
    if data is not None:
        cmd += ["--data-binary", "@-"]
    proc = subprocess.run(cmd, input=data, capture_output=True, timeout=timeout + 5)
    if proc.returncode != 0:
        err = proc.stderr.decode(errors="replace")
        if "404" in err:
            raise urllib.error.HTTPError(url, 404, "Not Found", None, None)  # type: ignore[arg-type]
        raise urllib.error.URLError(f"curl failed: {err.strip()[:200]}")
    return proc.stdout


# --------------------------------------------------------------------------- RCSB


@dataclass
class Chain:
    id: str            # author chain id, what selections use
    kind: str          # protein | rna | dna | other
    description: str
    residues: int = 0


@dataclass
class Structure:
    pdb_id: str
    title: str
    path: Path
    chains: list[Chain] = field(default_factory=list)
    year: int | None = None
    doi: str | None = None

    def chain_ids(self, kind: str) -> list[str]:
        return [c.id for c in self.chains if c.kind == kind]

    def summary(self) -> str:
        parts = ", ".join(f"{c.id}={c.kind}:{c.description[:40]}" for c in self.chains)
        return f"{self.pdb_id} — {self.title} [{parts}]"


def verify(pdb_id: str) -> dict:
    """Ask RCSB whether the entry exists. Raises StructureError if it does not."""
    pid = pdb_id.strip().upper()
    if not PDB_ID.match(pid):
        raise StructureError(f"{pdb_id!r} is not a PDB id")
    try:
        return json.loads(_get(f"{RCSB_ENTRY}/{pid}"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise StructureError(f"PDB {pid} does not exist on RCSB") from exc
        raise StructureError(f"RCSB lookup for {pid} failed: HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise StructureError(f"RCSB unreachable: {exc}") from exc


def fetch(pdb_id: str, cache: Path | None = None) -> Structure:
    """Download (once) and describe a structure. Verified before anything is cached."""
    pid = pdb_id.strip().upper()
    cache = Path(cache or _default_cache()) / "pdb"
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / f"{pid}.cif"
    info_path = cache / f"{pid}.entry.json"
    if info_path.exists() and path.exists():
        entry = json.loads(info_path.read_text())
    else:
        entry = verify(pid)
        if not path.exists():
            try:
                data = _get(f"{RCSB_FILES}/{pid}.cif")
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                raise StructureError(f"could not download {pid}: {exc}") from exc
            tmp = path.with_suffix(".part")
            tmp.write_bytes(data)
            tmp.replace(path)
        info_path.write_text(json.dumps(entry))
    title = (entry.get("struct") or {}).get("title", "")
    cit = (entry.get("rcsb_primary_citation") or {})
    return Structure(pdb_id=pid, title=title, path=path, chains=parse_chains(path),
                     year=cit.get("year"), doi=cit.get("pdbx_database_id_doi"))


def search(text: str, rows: int = 5) -> list[tuple[str, str]]:
    """Full-text RCSB search -> [(pdb_id, title)], every id verified by the query itself."""
    query = {
        "query": {"type": "terminal", "service": "full_text", "parameters": {"value": text}},
        "return_type": "entry",
        "request_options": {"paginate": {"start": 0, "rows": rows},
                            "results_content_type": ["experimental"]},
    }
    try:
        body = json.loads(_get(RCSB_SEARCH, data=json.dumps(query).encode()))
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        return []
    out = []
    for hit in body.get("result_set", []):
        pid = hit.get("identifier", "")
        try:
            title = (verify(pid).get("struct") or {}).get("title", "")
        except StructureError:
            continue
        out.append((pid, title))
    return out


def _cif_loops(text: str, prefix: str) -> list[dict]:
    """Minimal mmCIF loop reader for one category (enough for entity/chain tables)."""
    lines = text.splitlines()
    rows: list[dict] = []
    i = 0
    while i < len(lines):
        if lines[i].startswith("loop_") and i + 1 < len(lines) and lines[i + 1].startswith(prefix + "."):
            cols = []
            i += 1
            while i < len(lines) and lines[i].startswith(prefix + "."):
                cols.append(lines[i].strip().split(".", 1)[1])
                i += 1
            buf: list[str] = []
            while i < len(lines) and not lines[i].startswith(("#", "loop_", "_")):
                line = lines[i]
                if line.startswith(";"):  # multi-line string
                    chunk = [line[1:]]
                    i += 1
                    while i < len(lines) and not lines[i].startswith(";"):
                        chunk.append(lines[i])
                        i += 1
                    buf.append(" ".join(chunk).strip())
                else:
                    buf.extend(_tokens(line))
                i += 1
                while len(buf) >= len(cols):
                    rows.append(dict(zip(cols, buf[:len(cols)])))
                    buf = buf[len(cols):]
            return rows
        if lines[i].startswith(prefix + "."):  # single-row category, key value pairs
            row = {}
            while i < len(lines) and lines[i].startswith(prefix + "."):
                toks = _tokens(lines[i])
                key = toks[0].split(".", 1)[1]
                i += 1
                if len(toks) > 1:
                    row[key] = toks[1]
                elif i < len(lines) and lines[i].startswith(";"):  # multi-line value
                    chunk = [lines[i][1:]]
                    i += 1
                    while i < len(lines) and not lines[i].startswith(";"):
                        chunk.append(lines[i])
                        i += 1
                    i += 1
                    row[key] = "".join(chunk).strip()
                elif i < len(lines):  # value on the following line
                    row[key] = (_tokens(lines[i]) or [""])[0]
                    i += 1
            return [row]
        i += 1
    return rows


def _tokens(line: str) -> list[str]:
    return [a or b or c for a, b, c in re.findall(r"'([^']*)'|\"([^\"]*)\"|(\S+)", line)]


def parse_chains(path: Path) -> list[Chain]:
    text = Path(path).read_text(errors="replace")
    entities = {r.get("id"): r for r in _cif_loops(text, "_entity")}
    poly = {r.get("entity_id"): r for r in _cif_loops(text, "_entity_poly")}
    chains: list[Chain] = []
    for eid, row in poly.items():
        ptype = row.get("type", "").lower()
        kind = ("protein" if "peptide" in ptype else "rna" if "ribonucleotide" in ptype
                and "deoxy" not in ptype else "dna" if "deoxy" in ptype else "other")
        seq = re.sub(r"\s|\(.*?\)", "", row.get("pdbx_seq_one_letter_code_can", ""))
        desc = entities.get(eid, {}).get("pdbx_description", "").strip("'\"")
        for cid in row.get("pdbx_strand_id", "").split(","):
            if cid.strip():
                chains.append(Chain(cid.strip(), kind, desc, len(seq)))
    return chains


# --------------------------------------------------------------------------- assets


@dataclass
class Layer:
    name: str
    chains: list[str] = field(default_factory=list)
    select: str = ""                 # MDAnalysis phrase; overrides chains
    style: str = "cartoon"
    color: str = ""
    alpha: float | list[float] = 1.0  # constant, or [from, to] across the clip
    fade: list[float] | None = None    # [start, end] fractions when alpha changes
    appear: list[float] | None = None  # [start, end] fractions: fade in from 0
    offset: list[float] | None = None  # Å start offset; layer flies into place
    arrive: list[float] | None = None  # [start, end] fractions for the fly-in
    glow: float = 0.0
    turn: list[float] | None = None    # [from, to] degrees about motion.axis (a rotor)
    style_options: dict = field(default_factory=dict)


@dataclass
class Asset:
    """One rendered shot: a still (frames=1) or a clip."""
    name: str
    layers: list[Layer]
    pdb: str = ""                               # a PDB id, or "" for a modelled shape
    shape: str = ""                             # "bacterium" or "phage": modelled, not fetched
    frames: int = 1
    fps: int = 30
    width: int = 1280
    height: int = 720
    samples: int = 32
    view: dict = field(default_factory=dict)    # rotation [deg x,y,z], zoom, margin, focus, pan, lens
    motion: dict = field(default_factory=dict)  # spin [a,b], tilt [a,b], zoom [a,b], ease,
                                                # axis [layer, layer] for layers that turn
    caption: str = ""                           # human note: what this shot shows

    @classmethod
    def from_dict(cls, d: dict) -> "Asset":
        d = dict(d)
        layers = [Layer(**{k: v for k, v in l.items() if k in Layer.__dataclass_fields__})
                  for l in d.pop("layers", [])]
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        return cls(layers=layers, **known)

    def to_dict(self) -> dict:
        return asdict(self)

    def validate(self, structure: Structure | None = None) -> list[str]:
        problems = []
        if not re.match(r"^[a-z][a-z0-9_]*$", self.name):
            problems.append(f"asset name {self.name!r} must be snake_case")
        if self.shape:
            if self.pdb:
                problems.append(f"{self.name}: give either pdb or shape, not both")
            if self.shape not in SHAPE_PARTS:
                problems.append(f"unknown shape {self.shape!r} (use {', '.join(SHAPE_PARTS)})")
            else:
                parts = SHAPE_PARTS[self.shape]
                for layer in self.layers:
                    if layer.name not in parts:
                        problems.append(f"layer {layer.name!r}: {self.shape} has no such part "
                                        f"(has {', '.join(parts)})")
        elif not PDB_ID.match(self.pdb.upper()):
            problems.append(f"{self.pdb!r} is not a PDB id")
        if not self.layers:
            problems.append("an asset needs at least one layer")
        known = {c.id for c in structure.chains} if structure else None
        for layer in self.layers:
            if not self.shape and layer.style not in STYLES:
                problems.append(f"layer {layer.name}: unknown style {layer.style!r} (use {', '.join(STYLES)})")
            if known is not None:
                missing = [c for c in layer.chains if c not in known]
                if missing:
                    problems.append(f"layer {layer.name}: chains {missing} not in {self.pdb} "
                                    f"(has {sorted(known)})")
        turning = [layer.name for layer in self.layers if layer.turn is not None]
        if turning:
            axis = self.motion.get("axis") or []
            names = {layer.name for layer in self.layers}
            if len(axis) != 2 or len(set(axis)) != 2:
                problems.append(f"layers {turning} turn, so motion.axis must name two "
                                f"different layers it runs through")
            else:
                missing = [a for a in axis if a not in names]
                if missing:
                    problems.append(f"motion.axis names {missing}, which are not layers "
                                    f"(has {sorted(names)})")
            if len(turning) == len(self.layers):
                problems.append("every layer turns: use motion.spin to turn the whole thing")
        align = self.view.get("align")
        if isinstance(align, list):
            names = {layer.name for layer in self.layers}
            if len(align) != 2 or len(set(align)) != 2 or not set(align) <= names:
                problems.append(f"view.align {align!r} must name two different layers "
                                f"(has {sorted(names)})")
        elif align not in (None, "", "x", "y"):
            problems.append(f"view.align {align!r}: use 'x', 'y' or two layer names")
        if not 1 <= self.frames <= 900:
            problems.append("frames must be between 1 and 900")
        return problems


def auto_layers(structure: Structure) -> list[Layer]:
    """Sensible default: one layer per molecule type, coloured by the shared palette."""
    layers = []
    first_dna = True
    for kind in ("protein", "rna", "dna"):
        ids = structure.chain_ids(kind)
        if not ids:
            continue
        if kind == "dna" and len(ids) > 1:
            for cid in ids:
                layers.append(Layer(name=f"dna_{cid.lower()}", chains=[cid], style="cartoon",
                                    color=PALETTE["dna" if first_dna else "dna2"]))
                first_dna = False
            continue
        layers.append(Layer(name=kind, chains=ids, style="cartoon", color=PALETTE[kind]))
    return layers


def site_paths() -> list[str]:
    """Where Molecular Nodes may live for Blender's bundled Python."""
    paths = [os.environ.get("EXPLAINER_BLENDER_SITE", ""), str(ROOT / ".cache" / "blender-site")]
    return [p for p in paths if p and Path(p).is_dir()]


def find_blender() -> str | None:
    for cand in (os.environ.get("EXPLAINER_BLENDER"), shutil.which("blender"),
                 "/Applications/Blender.app/Contents/MacOS/Blender"):
        if cand and Path(cand).exists():
            return cand
    return None


def renderer_fingerprint(shape: str | None) -> str:
    """Digest the renderer code that can change this asset's pixels, and no more.

    Hashing the whole renderer file was the obvious thing, and it was wrong:
    adding a builder for a *mitochondrion* moved the key of every Cas9 render
    ever made, and an hour and a half of GPU went on re-rendering frames that
    were already correct. Editing a comment did it too.

    So the digest drops the shape builders this asset never calls, and drops
    the dispatch table in favour of the single builder name the asset resolves
    to — re-point a shape at a different builder and the key still moves.
    Comments are blanked, because a note to a human cannot change a pixel.
    Everything else stays verbatim: shared helpers, materials, lights, camera.
    """
    st = BLENDER_SCRIPT.stat()
    geom = BLENDER_SCRIPT.with_name("shapes_geom.py")
    gst = geom.stat() if geom.exists() else None
    # The paths and both files' stamps are in the memo key: two renderers can
    # share a size and a stamp, and editing the geometry alone must still be
    # noticed within a single process.
    return _renderer_fingerprint(str(BLENDER_SCRIPT), shape, st.st_mtime_ns, st.st_size,
                                 (gst.st_mtime_ns, gst.st_size) if gst else None)


@functools.lru_cache(maxsize=None)
def _renderer_fingerprint(path: str, shape: str | None, _mtime: int, _size: int,
                          _geom: tuple | None) -> str:
    src = Path(path).read_text()
    lines = src.splitlines(keepends=True)
    tree = ast.parse(src)

    # which builder this shape dispatches to, read straight off the table
    builder = None
    for node in tree.body:
        if not (isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "SHAPES" for t in node.targets)):
            continue
        if isinstance(node.value, ast.Dict):
            for k, v in zip(node.value.keys, node.value.values):
                if isinstance(k, ast.Constant) and k.value == shape and isinstance(v, ast.Name):
                    builder = v.id

    drop: set[int] = set()
    for node in tree.body:
        irrelevant_shape = (isinstance(node, ast.FunctionDef)
                            and node.name.startswith("_shape_")
                            and node.name != builder)
        is_table = isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "SHAPES" for t in node.targets)
        if irrelevant_shape or is_table:
            start = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])
            drop.update(range(start, node.end_lineno + 1))

    # Blank the comments, then drop the lines that carry no code at all. A
    # blanked comment leaves an empty line behind, and an empty line still
    # changes the digest — which is how a one-line note kept invalidating
    # every asset. Only rows the tokenizer ended with NL are safe to drop:
    # that marks a blank or comment-only line, never a blank line inside a
    # multi-line string, where whitespace may be load-bearing.
    body, codeless = list(lines), set()
    try:
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type == tokenize.COMMENT:
                row, line = tok.start[0] - 1, body[tok.start[0] - 1]
                body[row] = line[:tok.start[1]] + line[tok.end[1]:]
            elif tok.type == tokenize.NL:
                codeless.add(tok.start[0])
    except (tokenize.TokenError, IndentationError):
        body, codeless = list(lines), set()   # unreadable: hash it all, verbatim

    kept = "".join(l for i, l in enumerate(body, 1)
                   if i not in drop and not (i in codeless and not l.strip()))
    h = hashlib.sha1(kept.encode())
    h.update(f"\nshape={shape}->{builder}".encode())
    if shape:
        # The modelled shapes get their vertex maths from a second file. It is
        # folded in whole rather than picked apart: a shape costs seconds to
        # render, so over-invalidating one is cheap, where re-rendering a PDB
        # structure is twenty minutes. PDB assets never read it at all.
        geom = BLENDER_SCRIPT.with_name("shapes_geom.py")
        h.update(geom.read_bytes() if geom.exists() else b"")
    return h.hexdigest()[:16]


def _spec_hash(spec: dict) -> str:
    """Key a render by what it depends on, and nothing else.

    `structure` is replaced by a digest of the structure file's contents rather
    than its path: an absolute path in the key makes an identical render miss
    when the cache moves, which is how 913 already-rendered frames once went
    unused because two callers disagreed about the cache root.
    """
    def drop_empty(d: dict) -> dict:
        # Absent and empty mean the same thing to the renderer, so they must
        # mean the same thing to the cache. Otherwise adding one optional
        # field to the dataclass re-renders every asset ever made. `0` and
        # `False` are real values and are kept.
        out = {}
        for k, v in d.items():
            if v is None or v == "" or v == [] or v == {}:
                continue
            out[k] = [drop_empty(i) if isinstance(i, dict) else i for i in v] \
                if isinstance(v, list) else (drop_empty(v) if isinstance(v, dict) else v)
        return out

    keyed = drop_empty(spec)
    keyed.pop("caption", None)   # a note for a human to read; the renderer never sees it
    path = keyed.pop("structure", None)
    if path:
        try:
            keyed["structure"] = hashlib.sha1(Path(path).read_bytes()).hexdigest()[:16]
        except OSError:
            keyed["structure"] = str(path)  # not fetched yet; key on the name
    h = hashlib.sha1()
    h.update(json.dumps(keyed, sort_keys=True).encode())
    h.update(renderer_fingerprint(keyed.get("shape")).encode())
    return h.hexdigest()[:16]


@dataclass
class RenderedAsset:
    name: str
    frames: list[Path]
    meta: dict
    structure: Structure
    cached: bool
    seconds: float = 0.0

    def manifest_entry(self, root: Path) -> dict:
        return {
            "pdb": self.structure.pdb_id,
            "title": self.structure.title,
            "kind": "clip" if len(self.frames) > 1 else "still",
            "frames": [os.path.relpath(f, root) for f in self.frames],
            "fps": self.meta.get("fps", 30),
            "width": self.meta.get("width"),
            "height": self.meta.get("height"),
            "layers": self.meta.get("layers", {}),
        }


def asset_spec(asset: "Asset", structure: "Structure") -> dict:
    """The exact dict Blender is handed — and the thing the cache key is taken of.

    Separate from `render_asset` so that re-keying the cache after a change to
    the hash can ask for the real spec rather than reconstruct one that is
    nearly right.
    """
    spec = asset.to_dict()
    for layer in spec["layers"]:
        layer["color"] = layer["color"] or PALETTE["protein"]
        for opt in ("appear", "fade"):
            if not layer[opt]:
                layer.pop(opt)
        if not layer["offset"]:
            layer.pop("offset")
        if not layer["arrive"]:
            layer.pop("arrive")
        if layer["turn"] is None:
            layer.pop("turn")
    # An optional field left empty must not change the key, or adding one to
    # the dataclass silently invalidates every cached render ever made.
    if asset.shape:
        spec["shape"] = asset.shape
    else:
        spec.pop("shape", None)
        spec["structure"] = str(structure.path)
    return spec


def render_asset(asset: Asset, cache: Path | None = None, timeout: float = 3600,
                 log=lambda m: None) -> RenderedAsset:
    """Render (or reuse) one asset. Frames live in the shared cache, keyed by spec hash."""
    cache = Path(cache or _default_cache())
    structure = (Structure(pdb_id=asset.shape, title=f"modelled {asset.shape}", path=Path())
                 if asset.shape else fetch(asset.pdb, cache))
    problems = asset.validate(None if asset.shape else structure)
    if problems:
        raise StructureError("; ".join(problems))

    spec = asset_spec(asset, structure)
    key = _spec_hash(spec)
    out_dir = cache / "blender" / f"{asset.name}-{key}"
    meta_path = out_dir / "meta.json"
    if meta_path.exists():
        frames = sorted(out_dir.glob("frame_*.png"))
        if len(frames) == asset.frames:
            return RenderedAsset(asset.name, frames, json.loads(meta_path.read_text()),
                                 structure, cached=True)

    blender = find_blender()
    if not blender:
        raise StructureError("Blender not found; install it or set EXPLAINER_BLENDER")
    tmp_dir = out_dir.with_name(out_dir.name + ".part")
    shutil.rmtree(tmp_dir, ignore_errors=True)
    tmp_dir.mkdir(parents=True)
    spec["out_dir"] = str(tmp_dir)
    spec["site_paths"] = site_paths()
    spec_path = tmp_dir / "spec.json"
    spec_path.write_text(json.dumps(spec, indent=1))
    log(f"blender: {asset.name} ({structure.pdb_id}, {asset.frames} frame(s))")
    cmd = [blender, "-b", "--factory-startup", "--python-exit-code", "1",
           "--python", str(BLENDER_SCRIPT), "--", str(spec_path)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise StructureError(f"blender timed out after {timeout}s on {asset.name}") from exc
    (tmp_dir / "blender.log").write_text(proc.stdout + proc.stderr)
    frames = sorted(tmp_dir.glob("frame_*.png"))
    if proc.returncode != 0 or len(frames) != asset.frames or not (tmp_dir / "meta.json").exists():
        tail = "\n".join((proc.stdout + proc.stderr).splitlines()[-30:])
        raise StructureError(f"blender failed on {asset.name} (exit {proc.returncode}, "
                             f"{len(frames)}/{asset.frames} frames):\n{tail}")
    shutil.rmtree(out_dir, ignore_errors=True)
    tmp_dir.replace(out_dir)
    frames = sorted(out_dir.glob("frame_*.png"))
    meta = json.loads(meta_path.read_text())
    return RenderedAsset(asset.name, frames, meta, structure, cached=False,
                         seconds=float(meta.get("seconds", 0)))


def render_manifest(assets: list[Asset], assets_dir: Path, cache: Path | None = None,
                    log=lambda m: None, keep_going: bool = True) -> dict:
    """Render every asset and write `assets_dir/manifest.json` for the scene to read.

    Frames are cropped to the molecule on their way from the shared cache into
    the run directory, so a run is self-contained and the mobject's bounding
    box in Manim is the molecule rather than a sheet of transparent pixels.

    A failed asset is recorded in `errors` and the run continues: losing one
    structure should cost that shot, not the episode.
    """
    assets_dir = Path(assets_dir)
    assets_dir.mkdir(parents=True, exist_ok=True)
    manifest: dict = {"assets": {}, "errors": {}}
    for asset in assets:
        try:
            r = render_asset(asset, cache, log=log)
        except StructureError as exc:
            manifest["errors"][asset.name] = str(exc)
            log(f"asset {asset.name} failed: {str(exc).splitlines()[0]}")
            if not keep_going:
                raise
            continue
        log(f"asset {asset.name}: {len(r.frames)} frame(s) "
            f"{'(cached)' if r.cached else f'in {r.seconds:.0f}s'} — {r.structure.title[:60]}")
        dest = assets_dir / asset.name
        shutil.rmtree(dest, ignore_errors=True)
        dest.mkdir()
        r.frames, r.meta = crop_frames(r.frames, r.meta, dest)
        entry = r.manifest_entry(assets_dir)
        entry["caption"] = asset.caption
        manifest["assets"][asset.name] = entry
    (assets_dir / "manifest.json").write_text(json.dumps(manifest, indent=1))
    return manifest


def crop_frames(frames: list[Path], meta: dict, dest: Path, pad: float = 0.03) -> tuple[list[Path], dict]:
    """Crop every frame to the union of visible pixels across the clip.

    The camera frames a conservative bounding sphere, so raw renders carry a
    wide transparent margin. Cropped, the Manim mobject's bounding box *is* the
    molecule: `.next_to()` places labels against the protein rather than
    against empty pixels, and the layout audit measures what the viewer sees.
    Layer coordinates in the meta are remapped into the cropped frame.
    """
    import numpy as np
    from PIL import Image

    W, H = int(meta.get("width") or 0), int(meta.get("height") or 0)
    box = None
    step = max(1, len(frames) // 60)
    for f in frames[::step] + frames[-1:]:
        alpha = np.asarray(Image.open(f).getchannel("A"))
        ys, xs = np.nonzero(alpha > 8)
        if not len(xs):
            continue
        b = (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)
        box = b if box is None else (min(box[0], b[0]), min(box[1], b[1]),
                                     max(box[2], b[2]), max(box[3], b[3]))
        W, H = alpha.shape[1], alpha.shape[0]
    if box is None:  # nothing visible: keep frames as they are
        box = (0, 0, W, H)
    box = tuple(int(v) for v in box)
    px, py = int((box[2] - box[0]) * pad), int((box[3] - box[1]) * pad)
    x0, y0 = max(0, box[0] - px), max(0, box[1] - py)
    x1, y1 = min(W, box[2] + px), min(H, box[3] + py)
    cw, ch = x1 - x0, y1 - y0
    out = []
    for f in frames:
        target = dest / f.name
        Image.open(f).crop((x0, y0, x1, y1)).save(target, optimize=False, compress_level=1)
        out.append(target)

    def fx(v):
        return round((v * W - x0) / cw, 4)

    def fy(v):
        return round((v * H - y0) / ch, 4)

    meta = json.loads(json.dumps(meta))
    for layer in meta.get("layers", {}).values():
        layer["centroid"] = [[fx(x), fy(y)] for x, y in layer["centroid"]]
        layer["bbox"] = [[fx(a), fy(b), fx(c), fy(d)] for a, b, c, d in layer["bbox"]]
    meta["width"], meta["height"] = cw, ch
    meta["crop"] = [int(x0), int(y0), int(x1), int(y1)]
    return out, meta


def load_assets_file(path: Path) -> list[Asset]:
    data = json.loads(Path(path).read_text())
    items = data.get("assets", data) if isinstance(data, dict) else data
    return [Asset.from_dict(a) for a in items]


def brief(manifest: dict) -> str:
    """What the codegen model is told about the rendered molecules."""
    if not manifest.get("assets"):
        return ""
    lines = ["RENDERED MOLECULES (real PDB structures; use self.molecule(name)):"]
    for name, a in manifest["assets"].items():
        kind = (f"clip, {len(a['frames'])} frames ≈ {len(a['frames']) / a['fps']:.1f}s"
                if a["kind"] == "clip" else "still image")
        layers = ", ".join(a.get("layers", {}).keys())
        lines.append(f"  - {name}: {kind}; PDB {a['pdb']} ({a['title'][:70]}); "
                     f"layers: {layers}. {a.get('caption', '')}".rstrip())
    return "\n".join(lines)


if __name__ == "__main__":  # quick manual check: python -m explainer.molecules 4OO8
    s = fetch(sys.argv[1])
    print(s.summary())
