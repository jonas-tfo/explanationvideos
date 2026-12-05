"""Headless Blender renderer for molecular structures — runs INSIDE Blender.

    blender -b --factory-startup --python render_molecule.py -- spec.json

The spec is written by `explainer.molecules` (never by hand-editing this file).
It describes *layers*: a selection of the structure (chains, or any MDAnalysis
selection phrase), a style, a colour, and optional animation of that layer's
opacity and position. Every layer is its own Blender object parented to a
shared pivot, so the whole complex can spin while one part fades or flies in,
and a layer with `turn` rotates about `motion.axis` on its own, so a rotor can
turn inside a stator that stays put.

Output, in spec["out_dir"]:
    frame_0001.png ...   RGBA, transparent background, composites onto Manim
    meta.json            frame count, fps, size, and for every layer and frame
                         the projected 2D centroid + bounding box (normalised
                         0..1, y pointing down) so Manim can attach labels to
                         the right part of the molecule, even while it moves.

Styles come from Molecular Nodes (cartoon, ribbon, surface, spheres, sticks,
ball_and_stick) when it is importable; a built-in sphere renderer is the
fallback so the pipeline still works on a bare Blender install.

Lessons baked in (each one cost a failed render):
  * EEVEE needs a GL context that headless sandboxes lack -> Cycles.
  * Cycles aborts on zero-length bonds from altloc duplicates -> dedupe.
  * camera clip_end must scale with molecule size or big complexes vanish.
  * AgX (Blender's default view transform) desaturates the palette, so a hex
    colour chosen to match the Manim scene would not match -> Standard.
"""

from __future__ import annotations

import json
import math
import os
import sys
import time

import bpy
from mathutils import Euler, Matrix, Vector

ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
SPEC = json.loads(open(ARGS[0]).read())

for extra in SPEC.get("site_paths", []):
    if extra and os.path.isdir(extra) and extra not in sys.path:
        sys.path.insert(0, extra)

try:
    import molecularnodes as mn  # noqa: E402
    HAVE_MN = True
except Exception as exc:  # pragma: no cover - depends on the Blender install
    print(f"[molecule] Molecular Nodes unavailable ({exc}); using built-in spheres", flush=True)
    HAVE_MN = False


_T0 = time.time()


def log(msg: str):
    print(f"[molecule +{time.time() - _T0:5.1f}s] {msg}", flush=True)


def hex_rgba(value, alpha: float = 1.0):
    if isinstance(value, (list, tuple)):
        vals = list(value) + [alpha] * (4 - len(value))
        return tuple(float(v) for v in vals[:4])
    h = str(value).lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    # Blender works in linear light; hex colours are sRGB.
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    return (*lin, alpha)


def selection_phrase(layer: dict) -> str | None:
    if layer.get("select"):
        return layer["select"]
    chains = layer.get("chains") or []
    if not chains:
        return None
    return " or ".join(f"chainID {c}" for c in chains)


def as_track(value, default):
    """A scalar is constant; [a, b] animates linearly a->b over the clip."""
    if value is None:
        return (default, default)
    if isinstance(value, (int, float)):
        return (float(value), float(value))
    return (float(value[0]), float(value[-1]))


# --------------------------------------------------------------------------- materials


def make_material(name: str, color, layer: dict):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = hex_rgba(color)
    bsdf.inputs["Roughness"].default_value = float(layer.get("roughness", 0.42))
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.35
    if layer.get("glow"):
        bsdf.inputs["Emission Color"].default_value = hex_rgba(color)
        bsdf.inputs["Emission Strength"].default_value = float(layer["glow"])
    # A touch of soft subsurface makes cartoon ribbons read as material, not plastic.
    if "Subsurface Weight" in bsdf.inputs and layer.get("style") in ("cartoon", "ribbon", "surface"):
        bsdf.inputs["Subsurface Weight"].default_value = 0.08
    return mat, bsdf


def keyframe_alpha(mat, bsdf, track, frames, appear, fade=None):
    """Animate a layer's opacity.

    track  (a0, a1): opacity at the start and end of the change
    fade   [s, e]:   when the change happens, as fractions of the clip (default: whole clip)
    appear [s, e]:   shorthand for fading in from nothing over that window
    """
    a0, a1 = track
    sock = bsdf.inputs["Alpha"]
    if appear:
        a0, fade = 0.0, appear
    if a0 == a1 == 1.0:
        return
    s, e = fade or (0.0, 1.0)
    sock.default_value = a0
    sock.keyframe_insert("default_value", frame=1 + round(s * (frames - 1)))
    if frames > 1 and a1 != a0:
        sock.default_value = a1
        sock.keyframe_insert("default_value", frame=max(2, 1 + round(e * (frames - 1))))
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "BLENDED" if min(a0, a1) < 1 else "DITHERED"


# --------------------------------------------------------------------------- geometry


def load_layer_mn(path: str, layer: dict, index: int):
    mol = mn.Molecule.load(path, name=f"layer_{index}_{layer.get('name', 'part')}")
    style = layer.get("style", "cartoon")
    color = layer.get("color", "#8ab4f8")
    mat, bsdf = make_material(f"mat_{index}", color, layer)
    kwargs = dict(layer.get("style_options") or {})
    mol.add_style(style, selection=selection_phrase(layer), material=mat, **kwargs)
    obj = mol.object
    positions = _selected_positions(mol, layer)
    return obj, mat, bsdf, positions


def _selected_positions(mol, layer):
    import numpy as np
    pos = np.asarray(mol.position, dtype=float)
    phrase = selection_phrase(layer)
    if phrase is None:
        return pos
    try:
        idx = mol.universe.select_atoms(phrase).indices
        if len(idx):
            return pos[idx]
    except Exception as exc:
        log(f"selection {phrase!r} failed for framing ({exc})")
    return pos


def load_layer_builtin(path: str, layer: dict, index: int):
    """Fallback: space-filling spheres via Cycles' native point cloud."""
    import numpy as np
    atoms = parse_atoms(path)
    phrase_chains = set(layer.get("chains") or [])
    pts = np.array([a[2] for a in atoms if not phrase_chains or a[0] in phrase_chains], dtype=float)
    radii = np.array([VDW.get(a[1], 1.7) for a in atoms if not phrase_chains or a[0] in phrase_chains])
    pts *= 0.01  # Å -> Blender units, same world scale Molecular Nodes uses
    mesh = bpy.data.meshes.new(f"layer_{index}")
    mesh.from_pydata(pts.tolist(), [], [])
    obj = bpy.data.objects.new(f"layer_{index}", mesh)
    bpy.context.collection.objects.link(obj)
    attr = mesh.attributes.new("radius", "FLOAT", "POINT")
    attr.data.foreach_set("value", (radii * 0.01).tolist())
    mod = obj.modifiers.new("points", "NODES")
    tree = bpy.data.node_groups.new("to_points", "GeometryNodeTree")
    tree.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    tree.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    gin, gout = tree.nodes.new("NodeGroupInput"), tree.nodes.new("NodeGroupOutput")
    m2p = tree.nodes.new("GeometryNodeMeshToPoints")
    rad = tree.nodes.new("GeometryNodeInputNamedAttribute")
    rad.data_type = "FLOAT"
    rad.inputs["Name"].default_value = "radius"
    tree.links.new(gin.outputs[0], m2p.inputs["Mesh"])
    tree.links.new(rad.outputs["Attribute"], m2p.inputs["Radius"])
    tree.links.new(m2p.outputs[0], gout.inputs[0])
    mod.node_group = tree
    mat, bsdf = make_material(f"mat_{index}", layer.get("color", "#8ab4f8"), layer)
    mesh.materials.append(mat)
    return obj, mat, bsdf, pts


VDW = {"C": 1.70, "N": 1.55, "O": 1.52, "S": 1.80, "P": 1.80}
# ---------------------------------------------------------------- shape assets
# Not every thing worth animating is in the PDB. A bacterium is two microns of
# cell, a phage is a machine built from hundreds of copies of a few proteins,
# and neither has a deposited structure you can point a camera at. They are
# still better as lit 3D objects than as flat shapes drawn in Manim, so they
# are modelled here from primitives and go through the same material, motion
# and projection machinery as a real structure.

def _bm_sphere(bm, radius, u=48, v=28):
    import bmesh
    try:
        return bmesh.ops.create_uvsphere(bm, u_segments=u, v_segments=v, radius=radius)
    except TypeError:  # older bmesh spelled it diameter, and meant radius
        return bmesh.ops.create_uvsphere(bm, u_segments=u, v_segments=v, diameter=radius)


def _mesh_object(name, bm):
    import bmesh
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(obj)
    return obj


def _capsule(name, radius, half, u=56, v=32):
    """A rod-shaped cell: a sphere pulled apart at its equator."""
    import bmesh
    bm = bmesh.new()
    _bm_sphere(bm, radius, u, v)
    for vert in bm.verts:
        if vert.co.z > 1e-6:
            vert.co.z += half
        elif vert.co.z < -1e-6:
            vert.co.z -= half
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return _mesh_object(name, bm)


def _curve_object(name, strands, depth, resolution=14, cyclic=False):
    """One curve object holding several polylines, beveled into tubes."""
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = depth
    cu.bevel_resolution = 4
    cu.resolution_u = resolution
    for pts in strands:
        spline = cu.splines.new("POLY")
        spline.points.add(len(pts) - 1)
        for i, (x, y, z) in enumerate(pts):
            spline.points[i].co = (x, y, z, 1.0)
        spline.use_cyclic_u = cyclic
    obj = bpy.data.objects.new(name, cu)
    bpy.context.collection.objects.link(obj)
    return obj


def _icosphere(name, radius, subdivisions=1, z=0.0):
    import bmesh
    bm = bmesh.new()
    try:
        bmesh.ops.create_icosphere(bm, subdivisions=subdivisions, radius=radius)
    except TypeError:
        bmesh.ops.create_icosphere(bm, subdivisions=subdivisions, diameter=radius)
    for vert in bm.verts:              # baked in, not obj.location: main() owns that
        vert.co.z += z
    obj = _mesh_object(name, bm)
    for poly in obj.data.polygons:      # flat shading keeps the facets visible
        poly.use_smooth = False
    return obj


def _cylinder(name, radius, depth, z, vertices=40):
    import bmesh
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=vertices,
                          radius1=radius, radius2=radius, depth=depth)
    for vert in bm.verts:
        vert.co.z += z
    return _mesh_object(name, bm)


def _shape_bacterium(part):
    """A rod-shaped cell, its looped genome, and a few flagella."""
    import math
    import numpy as np
    if part == "body":
        return _capsule("body", radius=0.62, half=0.70)
    if part == "nucleoid":
        # a closed, wandering loop — the bacterial chromosome is circular
        pts, n = [], 96
        for i in range(n):
            a = 2 * math.pi * i / n
            wobble = 1.0 + 0.22 * math.sin(3 * a) + 0.10 * math.sin(7 * a + 1.1)
            pts.append((0.30 * wobble * math.cos(a),
                        0.17 * wobble * math.sin(2 * a),
                        0.52 * wobble * math.sin(a)))
        return _curve_object("nucleoid", [pts], depth=0.035, cyclic=True)
    if part == "flagella":
        # Real flagella are helical filaments, not wiggly lines. Corkscrews that
        # start tight at the pole and open out read as motion even in a still.
        strands, n = [], 72
        for k, ang in enumerate((0.55, 2.65, 4.75)):
            pts, length = [], 2.05 + 0.25 * k
            for i in range(n):
                t = i / (n - 1)
                amp = 0.21 * min(1.0, t * 2.6)
                a = 5.6 * math.pi * t + k * 2.1
                drift = 0.34 * t * t
                pts.append((amp * math.cos(a) + drift * math.cos(ang),
                            amp * math.sin(a) + drift * math.sin(ang),
                            -1.30 - length * t))
            strands.append(pts)
        return _curve_object("flagella", strands, depth=0.018)
    return None


def _shape_phage(part):
    """A tailed bacteriophage: icosahedral head, sheath, baseplate, fibres."""
    import math
    if part == "head":
        return _icosphere("head", radius=0.74, subdivisions=1, z=0.95)
    if part == "dna":
        pts, turns, n = [], 5.0, 120
        for i in range(n):
            t = i / (n - 1)
            a = 2 * math.pi * turns * t
            r = 0.34 * (1.0 - 0.35 * abs(2 * t - 1))
            pts.append((r * math.cos(a), r * math.sin(a), 0.52 + 0.86 * t))
        return _curve_object("dna", [pts], depth=0.030)
    if part == "tail":
        return _cylinder("tail", radius=0.17, depth=1.30, z=-0.42)
    if part == "baseplate":
        return _cylinder("baseplate", radius=0.34, depth=0.12, z=-1.13, vertices=6)
    if part == "fibers":
        strands, n = [], 26
        for k in range(6):
            ang = 2 * math.pi * k / 6 + 0.26
            pts = []
            for i in range(n):
                t = i / (n - 1)
                # out from the baseplate, then a knee that turns down to the cell
                out = 0.30 + 0.62 * t
                z = -1.16 - 0.95 * (t ** 1.7) + 0.16 * math.sin(math.pi * t)
                pts.append((out * math.cos(ang), out * math.sin(ang), z))
            strands.append(pts)
        return _curve_object("fibers", strands, depth=0.020)
    return None


def _ellipsoid(name, rx, ry, rz, u=64, v=36):
    """A smooth closed membrane: a sphere stretched along each axis."""
    import bmesh
    bm = bmesh.new()
    _bm_sphere(bm, 1.0, u, v)
    for vert in bm.verts:
        vert.co.x *= rx
        vert.co.y *= ry
        vert.co.z *= rz
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return _mesh_object(name, bm)


def _shape_mitochondrion(part):
    """An organelle: smooth outer membrane, folded inner membrane, matrix.

    Cristae are the whole point of the shape — the inner membrane folded back
    on itself so much that it carries far more surface than the outer one. They
    are modelled as lamellar sheets reaching in from alternating walls, which is
    what they look like in a thin section, rather than as decorative zigzags.
    """
    import math

    rx, ry, rz = 1.55, 0.80, 0.80
    if part == "outer":
        return _ellipsoid("outer", rx, ry, rz)
    if part == "inner":
        return _ellipsoid("inner", rx * 0.88, ry * 0.84, rz * 0.84)
    if part == "matrix":
        return _ellipsoid("matrix", rx * 0.80, ry * 0.74, rz * 0.74)
    if part == "cristae":
        # A crista is a fold of the inner membrane, so it has to be a sheet.
        # Modelled as a hairpin in the long-axis plane, swept sideways into a
        # ribbon: seen from the side you get the folded line of the textbook
        # section, and from any other angle it still has real surface. Flat
        # plates look like floating leaves, and tubes look like hoops.
        import bmesh
        irx, iry, irz = rx * 0.88, ry * 0.84, rz * 0.84
        bm = bmesh.new()
        folds, limb = 9, 0.085
        for k in range(folds):
            t = (k + 0.5) / folds
            x0 = (t * 2 - 1) * irx * 0.82
            taper = math.sqrt(max(0.0, 1.0 - (x0 / irx) ** 2))
            side = 1 if k % 2 == 0 else -1
            wall, tip = side * irz * taper * 1.03, -side * irz * taper * 0.16
            path = []
            for i in range(9):                       # in from the wall
                f = i / 8
                path.append((x0 - limb, wall + (tip - wall) * f))
            for i in range(1, 10):                   # round the tip
                a = math.pi * i / 10
                path.append((x0 - limb * math.cos(a), tip - side * limb * math.sin(a)))
            for i in range(9):                       # and back out to it
                f = i / 8
                path.append((x0 + limb, tip + (wall - tip) * f))
            half = iry * taper * 0.86
            rows, cols = [], 7
            for (px, pz) in path:
                row = []
                for j in range(cols):
                    g = j / (cols - 1) * 2 - 1       # -1 .. 1 across the sweep
                    row.append(bm.verts.new((px, half * g, pz * math.sqrt(max(0.0, 1 - g * g * 0.35)))))
                rows.append(row)
            for a_row, b_row in zip(rows, rows[1:]):
                for j in range(cols - 1):
                    bm.faces.new((a_row[j], a_row[j + 1], b_row[j + 1], b_row[j]))
        bm.normal_update()
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        obj = _mesh_object("cristae", bm)
        for poly in obj.data.polygons:
            poly.use_smooth = True
        return obj
    return None


SHAPES = {"bacterium": _shape_bacterium, "phage": _shape_phage,
          "mitochondrion": _shape_mitochondrion}


def load_layer_shape(shape: str, layer: dict, index: int):
    """Build one named part of a modelled organism. Same contract as a structure layer."""
    import numpy as np
    builder = SHAPES.get(shape)
    if builder is None:
        raise SystemExit(f"unknown shape {shape!r}; have {sorted(SHAPES)}")
    part = layer.get("name")
    obj = builder(part)
    if obj is None:
        raise SystemExit(f"shape {shape!r} has no part {part!r}")
    obj.name = f"layer_{index}_{part}"
    mat, bsdf = make_material(f"mat_{index}", layer.get("color", "#8ab4f8"), layer)
    obj.data.materials.append(mat)
    if obj.type == "MESH":
        for poly in obj.data.polygons:
            if poly.use_smooth or shape != "phage":
                poly.use_smooth = True
        pts = np.array([tuple(v.co) for v in obj.data.vertices], dtype=float)
        if shape == "phage" and part == "head":
            for poly in obj.data.polygons:
                poly.use_smooth = False
    else:
        pts = np.array([tuple(p.co)[:3] for sp in obj.data.splines for p in sp.points],
                       dtype=float)
    return obj, mat, bsdf, pts



def parse_atoms(path: str):
    """(chain, element, xyz) from mmCIF or PDB; skips hydrogens and altloc duplicates."""
    out, seen = [], set()
    if path.lower().endswith(".cif"):
        cols, in_loop = [], False
        for line in open(path):
            if line.startswith("_atom_site."):
                cols.append(line.strip().split(".", 1)[1])
                in_loop = True
                continue
            if in_loop and (line.startswith("ATOM") or line.startswith("HETATM")):
                p = line.split()
                rec = dict(zip(cols, p))
                if rec.get("label_alt_id", ".") not in (".", "A", "?"):
                    continue
                el = rec.get("type_symbol", "C").upper()
                if el == "H" or rec.get("label_comp_id") == "HOH":
                    continue
                xyz = (float(rec["Cartn_x"]), float(rec["Cartn_y"]), float(rec["Cartn_z"]))
                chain = rec.get("auth_asym_id", rec.get("label_asym_id", "A"))
                out.append((chain, el, xyz))
            elif in_loop and cols and line.startswith("#"):
                if out:
                    break
        return out
    for line in open(path):
        if not line.startswith(("ATOM", "HETATM")):
            continue
        el = line[76:78].strip().upper() or line[12:16].strip()[:1]
        if el == "H" or line[17:20] == "HOH":
            continue
        xyz = (float(line[30:38]), float(line[38:46]), float(line[46:54]))
        key = tuple(round(c, 2) for c in xyz)
        if key in seen:
            continue
        seen.add(key)
        out.append((line[21], el, xyz))
    return out


# --------------------------------------------------------------------------- scene


def setup_render(spec):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    device = spec.get("device", "auto").upper()
    if device in ("AUTO", "METAL", "GPU"):
        try:
            prefs = bpy.context.preferences.addons["cycles"].preferences
            prefs.compute_device_type = "METAL" if sys.platform == "darwin" else "OPTIX"
            prefs.get_devices()
            gpus = [d for d in prefs.devices if d.type != "CPU"]
            for d in prefs.devices:
                d.use = d.type != "CPU"
            sc.cycles.device = "GPU" if gpus else "CPU"
        except Exception as exc:
            log(f"GPU unavailable ({exc}); CPU render")
            sc.cycles.device = "CPU"
    else:
        sc.cycles.device = "CPU"
    log(f"cycles device: {sc.cycles.device}")
    sc.cycles.samples = int(spec.get("samples", 32))
    sc.cycles.use_denoising = True
    sc.cycles.use_adaptive_sampling = True
    sc.cycles.max_bounces = 6
    sc.cycles.transparent_max_bounces = 64  # ghosted protein over RNA needs depth
    sc.render.resolution_x = int(spec.get("width", 1280))
    sc.render.resolution_y = int(spec.get("height", 720))
    sc.render.resolution_percentage = 100
    sc.render.film_transparent = True
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.render.image_settings.color_depth = "8"
    sc.render.fps = int(spec.get("fps", 30))
    try:
        sc.view_settings.view_transform = "Standard"
        sc.view_settings.look = "None"
    except Exception:
        pass
    world = bpy.data.worlds.new("world")
    sc.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = hex_rgba(spec.get("ambient", "#1c2233"))
    bg.inputs["Strength"].default_value = float(spec.get("ambient_strength", 0.9))


def bounding_sphere(points):
    import numpy as np
    pts = np.asarray(points, dtype=float)
    center = (pts.min(axis=0) + pts.max(axis=0)) / 2
    radius = float(np.sqrt(((pts - center) ** 2).sum(axis=1)).max())
    return Vector(center.tolist()), max(radius, 0.05)


def add_lights(center: Vector, radius: float, spec):
    rigs = [  # (direction from centre, energy factor, size factor) — key, fill, rim
        (Vector((-1.0, -1.2, 1.3)), 1.0, 1.4),
        (Vector((1.3, -0.8, 0.2)), 0.35, 2.2),
        (Vector((0.4, 1.4, 0.9)), 0.8, 1.0),
    ]
    # Irradiance falls off with distance squared, so power must scale with it
    # or a large complex renders dark and a small one blows out to white.
    dist = radius * 4
    base = float(spec.get("light", 1.0)) * 28 * dist ** 2
    for direction, energy, size in rigs:
        loc = center + direction.normalized() * dist
        bpy.ops.object.light_add(type="AREA", location=loc)
        li = bpy.context.object
        li.rotation_euler = (center - loc).to_track_quat("-Z", "Y").to_euler()
        li.data.energy = base * energy
        li.data.shape = "DISK"
        li.data.size = radius * 2.5 * size


def main():
    t0 = time.time()
    spec = SPEC
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if HAVE_MN:
        mn.register()
    setup_render(spec)
    sc = bpy.context.scene
    frames = max(1, int(spec.get("frames", 1)))
    sc.frame_start, sc.frame_end = 1, frames

    layers = spec["layers"]
    shape = spec.get("shape")
    built = []
    for i, layer in enumerate(layers):
        if shape:
            obj, mat, bsdf, pts = load_layer_shape(shape, layer, i)
        else:
            loader = (load_layer_mn if HAVE_MN and layer.get("style") != "builtin"
                      else load_layer_builtin)
            obj, mat, bsdf, pts = loader(spec["structure"], layer, i)
        built.append((layer, obj, mat, bsdf, pts))
        log(f"layer {layer.get('name')}: {len(pts)} point(s), "
            f"{'shape ' + shape if shape else 'style=' + str(layer.get('style'))}")

    import numpy as np
    focus = [b for b in built if b[0].get("name") in set(spec.get("view", {}).get("focus", []))]
    focus_pts = np.concatenate([b[4] for b in (focus or built)])
    center, radius = bounding_sphere(focus_pts)

    # Pivots: `spin` turns about the screen-vertical axis, `base` orients the
    # molecule. Layers sit under base with the structure centred on the origin.
    spin = bpy.data.objects.new("spin", None)
    base = bpy.data.objects.new("base", None)
    for ob in (spin, base):
        sc.collection.objects.link(ob)
    base.parent = spin
    view = spec.get("view", {})
    rx, ry, rz = (math.radians(a) for a in view.get("rotation", [0, 0, 0]))
    user = Euler((rx, ry, rz), "XYZ").to_matrix().to_4x4()
    align = view.get("align")
    if isinstance(align, list):   # two layer names: the axis through them stands up
        by_name = {b[0].get("name"): b for b in built}
        if len(align) != 2 or any(n not in by_name for n in align):
            raise SystemExit(f"view.align must be 'x', 'y' or two layer names, got {align!r}")
        ends = [np.asarray(by_name[n][4], dtype=float).mean(axis=0) for n in align]
        frame = axis_frame(ends[1] - ends[0], focus_pts)
    else:
        frame = principal_frame(focus_pts, align)
    base.matrix_basis = user @ frame
    for layer, obj, *_ in built:
        obj.parent = base
        obj.location = -center
    turners = rig_turning_layers(built, center, spec.get("motion", {}), base, sc, frames)

    motion = spec.get("motion", {})
    s0, s1 = as_track(motion.get("spin"), 0.0)
    t0_, t1_ = as_track(motion.get("tilt"), 0.0)
    spin.rotation_euler = (math.radians(t0_), 0, math.radians(s0))
    spin.keyframe_insert("rotation_euler", frame=1)
    if frames > 1:
        spin.rotation_euler = (math.radians(t1_), 0, math.radians(s1))
        spin.keyframe_insert("rotation_euler", frame=frames)
    ease = motion.get("ease", "linear")
    for layer, obj, mat, bsdf, _ in built:
        keyframe_alpha(mat, bsdf, as_track(layer.get("alpha"), 1.0), frames, layer.get("appear"),
                       layer.get("fade"))
        off = layer.get("offset")  # Å, start position relative to final; flies home
        if off and frames > 1:
            when = layer.get("arrive", [0.0, 1.0])
            home = obj.location.copy()
            # The offset is given in structure axes. A turning layer sits under
            # a pivot whose frame is rotated, so carry the offset into it.
            shift = Vector(off) * 0.01
            if obj in turners:
                shift = turners[obj] @ shift
            obj.location = home + shift
            obj.keyframe_insert("location", frame=1 + round(when[0] * (frames - 1)))
            obj.location = home
            obj.keyframe_insert("location", frame=1 + round(when[1] * (frames - 1)))
    for ob in [spin] + [b[1] for b in built]:
        ad = ob.animation_data
        if ad and ad.action:
            _set_interpolation(ad.action, "LINEAR" if ease == "linear" else "BEZIER")
    for ob in PIVOTS:  # a motor turns at constant speed, or a loop visibly hitches
        _set_interpolation(ob.animation_data.action, "LINEAR")

    # Camera on -Y looking at the origin; z is screen-up.
    cam_data = bpy.data.cameras.new("cam")
    cam = bpy.data.objects.new("cam", cam_data)
    sc.collection.objects.link(cam)
    sc.camera = cam
    lens = float(view.get("lens", 70))
    cam_data.lens = lens
    cam_data.sensor_fit = "HORIZONTAL"
    cam_data.sensor_width = 36
    aspect = sc.render.resolution_y / sc.render.resolution_x
    half = min(math.atan(18 / lens), math.atan(18 * aspect / lens))
    margin = float(view.get("margin", 1.08))
    z0, z1 = as_track(motion.get("zoom"), float(view.get("zoom", 1.0)))
    pan = Vector(view.get("pan", [0, 0])) * radius  # in units of the radius, screen x/y
    dist0 = margin * radius / math.sin(half) / z0
    dist1 = margin * radius / math.sin(half) / z1
    cam.location = Vector((pan.x, -dist0, pan.y))
    cam.rotation_euler = (math.radians(90), 0, 0)
    cam.keyframe_insert("location", frame=1)
    if frames > 1 and z0 != z1:
        cam.location = Vector((pan.x, -dist1, pan.y))
        cam.keyframe_insert("location", frame=frames)
        _set_interpolation(cam.animation_data.action, "BEZIER")
    cam_data.clip_start = max(min(dist0, dist1) - radius * 3, 0.001)
    cam_data.clip_end = max(dist0, dist1) + radius * 3
    add_lights(Vector((0, 0, 0)), radius, spec)

    # Depth of field only when asked: pretty on a close-up, confusing on a diagram.
    if view.get("dof"):
        cam_data.dof.use_dof = True
        cam_data.dof.focus_distance = dist0
        cam_data.dof.aperture_fstop = float(view["dof"])

    out_dir = spec["out_dir"]
    os.makedirs(out_dir, exist_ok=True)
    meta = {"frames": frames, "fps": sc.render.fps, "width": sc.render.resolution_x,
            "height": sc.render.resolution_y, "layers": {}, "engine": "molecularnodes" if HAVE_MN else "builtin"}
    meta["layers"] = project_layers(sc, cam, built, frames)
    sc.render.filepath = os.path.join(out_dir, "frame_")
    sc.render.use_file_extension = True
    log(f"rendering {frames} frame(s) at {sc.render.resolution_x}x{sc.render.resolution_y}, "
        f"{sc.cycles.samples} samples")
    log("scene built")
    if frames == 1:
        sc.frame_set(1)
        sc.render.filepath = os.path.join(out_dir, "frame_0001.png")
        bpy.ops.render.render(write_still=True)
    else:
        bpy.ops.render.render(animation=True)
    meta["seconds"] = round(time.time() - t0, 1)
    with open(os.path.join(out_dir, "meta.json"), "w") as fh:
        json.dump(meta, fh, indent=1)
    log(f"done in {meta['seconds']}s -> {out_dir}")


PIVOTS: list = []


def rig_turning_layers(built, center, motion, base, sc, frames):
    """Turn chosen layers about an axis while the rest of the complex holds still.

    A rotary machine is the case this exists for: ATP synthase's rotor (the
    c-ring and central stalk) turns inside a stator that does not, and a
    whole-molecule `spin` cannot show that, because it turns both together.

    The axis is `motion.axis`, two layer names: it runs through the centroid
    of each. For a machine with a symmetry axis, pick two parts that sit on
    it at different heights (the c-ring and the F1 head), so the direction is
    well defined without any selection language of its own.

    Each turning layer gets two empties: a fixed one at the axis, oriented so
    its local z is the axis, and a child that rotates about that z. Only one
    Euler channel is keyframed, so a 360 degree turn interpolates exactly,
    where a quaternion or a composed Euler would take the short way round.
    Returns {layer object: rotation into the pivot frame}, for offsets.
    """
    import numpy as np
    turning = [b for b in built if b[0].get("turn") is not None]
    if not turning:
        return {}
    names = motion.get("axis") or []
    by_name = {b[0].get("name"): b for b in built}
    if len(names) != 2 or any(n not in by_name for n in names):
        raise SystemExit(f"motion.axis must name two layers, got {names!r}")
    p0 = np.asarray(by_name[names[0]][4], dtype=float).mean(axis=0)
    p1 = np.asarray(by_name[names[1]][4], dtype=float).mean(axis=0)
    direction = Vector((p1 - p0).tolist())
    if direction.length < 1e-6:
        raise SystemExit(f"motion.axis layers {names} share a centroid; no axis")
    direction.normalize()
    q = Vector(p0.tolist()) - center                 # axis point, in base frame
    orient = direction.to_track_quat("Z", "Y").to_matrix().to_4x4()
    inverse = orient.inverted()
    out = {}
    for layer, obj, *_ in turning:
        fixed = bpy.data.objects.new(f"axis_{obj.name}", None)
        turn = bpy.data.objects.new(f"turn_{obj.name}", None)
        for ob in (fixed, turn):
            sc.collection.objects.link(ob)
        fixed.parent = base
        fixed.matrix_basis = Matrix.Translation(q) @ orient
        turn.parent = fixed
        turn.rotation_mode = "XYZ"
        obj.parent = turn
        # world(p) must be unchanged at turn 0: p - center = q + orient @ local
        obj.matrix_basis = inverse @ Matrix.Translation(-q - center)
        a0, a1 = as_track(layer.get("turn"), 0.0)
        turn.rotation_euler = (0, 0, math.radians(a0))
        turn.keyframe_insert("rotation_euler", frame=1)
        if frames > 1:
            turn.rotation_euler = (0, 0, math.radians(a1))
            turn.keyframe_insert("rotation_euler", frame=frames)
        PIVOTS.append(turn)
        out[obj] = inverse.to_3x3()
        log(f"layer {layer.get('name')}: turns {a0:g}->{a1:g} deg about {names[0]}->{names[1]}")
    return out


def axis_frame(up, points):
    """Rotation standing the direction `up` on screen-up, exactly.

    Principal axes are a guess at a molecule's axis, and for a squat complex
    the guess is wrong: ATP synthase's long axis is not its rotor axis, so a
    side view comes out tilted and a turning rotor wobbles. Naming two layers
    on the axis (`view.align: ["c_ring", "head"]`) gives the real one. The
    remaining freedom, which side faces the camera, takes the points' widest
    spread across the axis; `view.rotation` about z turns it from there.
    """
    import numpy as np
    u = np.asarray(up, dtype=float)
    u = u / np.linalg.norm(u)
    pts = np.asarray(points, dtype=float)
    pts = pts - pts.mean(axis=0)
    flat = pts - np.outer(pts @ u, u)
    _, vecs = np.linalg.eigh(np.cov(flat.T))
    x = vecs[:, 2] - (vecs[:, 2] @ u) * u
    x = x / np.linalg.norm(x)
    y = np.cross(u, x)
    rows = [x, y, u]
    return Matrix([list(r) for r in rows]).to_4x4()


def principal_frame(points, align):
    """Rotation putting the molecule's long axis along screen x ("x") or up ("y").

    Screen axes in this rig: x right, z up, y into the screen. Without this, a
    DNA duplex comes out end-on (a blob) as often as side-on.
    """
    import numpy as np
    if align not in ("x", "y"):
        return Matrix.Identity(4)
    pts = np.asarray(points, dtype=float)
    pts = pts - pts.mean(axis=0)
    _, vecs = np.linalg.eigh(np.cov(pts.T))
    long_axis, mid_axis, short_axis = vecs[:, 2], vecs[:, 1], vecs[:, 0]
    # rows = where each world axis should map: long -> screen, short -> depth
    if align == "x":
        rows = [long_axis, short_axis, mid_axis]
    else:
        rows = [mid_axis, short_axis, long_axis]
    rot = np.array(rows)
    if np.linalg.det(rot) < 0:
        rot[1] = -rot[1]
    m = Matrix([list(rot[0]), list(rot[1]), list(rot[2])])
    return m.to_4x4()


def _set_interpolation(action, kind):
    try:
        curves = list(action.fcurves)
    except AttributeError:  # Blender 5 layered actions
        curves = []
        for layer in getattr(action, "layers", []):
            for strip in layer.strips:
                for bag in getattr(strip, "channelbags", []):
                    curves.extend(bag.fcurves)
    for fc in curves:
        for kp in fc.keyframe_points:
            kp.interpolation = kind


def project_layers(sc, cam, built, frames):
    """Screen-space centroid and bbox per layer per frame, normalised, y down."""
    import numpy as np
    from bpy_extras.object_utils import world_to_camera_view

    out = {}
    samples = {}
    for layer, obj, _, _, pts in built:
        step = max(1, len(pts) // 400)
        samples[layer.get("name", obj.name)] = (obj, pts[::step])
    stride = max(1, frames // 120)  # keep meta small: ~120 samples per clip
    which = sorted(set(list(range(1, frames + 1, stride)) + [frames]))
    for name in samples:
        out[name] = {"frames": [], "centroid": [], "bbox": []}
    for f in which:
        sc.frame_set(f)
        for name, (obj, pts) in samples.items():
            mw = obj.matrix_world
            proj = np.array([tuple(world_to_camera_view(sc, cam, mw @ Vector(p)))[:2] for p in pts])
            proj[:, 1] = 1 - proj[:, 1]
            out[name]["frames"].append(f)
            c = proj.mean(axis=0)
            out[name]["centroid"].append([round(float(c[0]), 4), round(float(c[1]), 4)])
            lo, hi = proj.min(axis=0), proj.max(axis=0)
            out[name]["bbox"].append([round(float(v), 4) for v in (lo[0], lo[1], hi[0], hi[1])])
    sc.frame_set(1)
    return out


main()
