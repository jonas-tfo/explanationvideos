"""Blender renders as Manim mobjects.

`MoleculeClip` is an ImageMobject whose pixels can be swapped for any frame of
a rendered sequence, and which knows where each *layer* of the molecule (Cas9,
guide RNA, target DNA, ...) sits on screen in every frame. That second part is
what makes real structures usable in an explainer: a label can point at the
guide RNA, and keep pointing at it while the complex turns.

    clip = self.molecule("cas9_reveal", height=5.5)        # from the run manifest
    self.play(FadeIn(clip))
    label = self.label_layer(clip, "rna", "guide RNA")      # follows the layer
    self.play(PlayClip(clip), run_time=beat.duration * 0.8)

Frames are decoded lazily and shared between copies, so a 300-frame clip does
not sit in memory as 300 decoded arrays.
"""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

import numpy as np
from manim import DOWN, LEFT, RIGHT, UP, Animation, ImageMobject, linear


@lru_cache(maxsize=48)
def _frame(path: str) -> np.ndarray:
    from PIL import Image
    return np.asarray(Image.open(path).convert("RGBA"), dtype=np.uint8)


def assets_root() -> Path:
    return Path(os.environ.get("EXPLAINER_ASSETS", "assets")).resolve()


def load_manifest(root: Path | None = None) -> dict:
    root = Path(root or assets_root())
    path = root / "manifest.json"
    if not path.exists():
        return {"assets": {}}
    return json.loads(path.read_text())


class MoleculeClip(ImageMobject):
    """A rendered molecule: one still, or a sequence that animations can scrub."""

    def __init__(self, name: str, root: Path | None = None, height: float | None = None,
                 width: float | None = None, frame: int = 0, **kwargs):
        root = Path(root or assets_root())
        manifest = load_manifest(root)
        if name not in manifest.get("assets", {}):
            have = ", ".join(sorted(manifest.get("assets", {}))) or "none"
            raise KeyError(f"no rendered molecule {name!r} in {root}/manifest.json (have: {have})")
        entry = manifest["assets"][name]
        self.asset_name = name
        self.entry = entry
        self.frame_paths = [str(root / f) for f in entry["frames"]]
        self.fps = float(entry.get("fps", 30))
        self.layers = entry.get("layers", {})
        self.current_frame = max(0, min(frame, len(self.frame_paths) - 1))
        self._opacity = 1.0
        super().__init__(_frame(self.frame_paths[self.current_frame]).copy(), **kwargs)
        if height:
            self.height = height
        elif width:
            self.width = width

    # ------------------------------------------------------------------ frames
    @property
    def n_frames(self) -> int:
        return len(self.frame_paths)

    @property
    def duration(self) -> float:
        """Natural playback length in seconds."""
        return self.n_frames / self.fps

    def set_frame(self, index: int) -> "MoleculeClip":
        index = int(max(0, min(index, self.n_frames - 1)))
        if index == self.current_frame:
            return self
        arr = _frame(self.frame_paths[index])
        if arr.shape != self.pixel_array.shape:  # never happens for our crops; be safe
            return self
        self.pixel_array = arr.copy()
        self.orig_alpha_pixel_array = arr[:, :, 3].copy()
        if self._opacity < 1:
            self.pixel_array[:, :, 3] = (self.orig_alpha_pixel_array * self._opacity).astype(np.uint8)
        self.current_frame = index
        return self

    def set_progress(self, t: float) -> "MoleculeClip":
        return self.set_frame(round(t * (self.n_frames - 1)))

    def start_turning(self, rate: float = 1.0, phase: float = 0.0) -> "MoleculeClip":
        """Keep the clip playing on its own, through whatever else is animating.

        A PlayClip owns an animation slot, so a molecule only moves while it is
        the thing being played — which is why a turntable stops dead the moment
        a label fades in beside it. An updater advances it from the frame clock
        instead, so it keeps turning for as long as it is on screen. Only for
        clips whose motion loops seamlessly.

        `rate` is a multiple of the clip's own frame rate, so the viewer sees
        `rate * fps` distinct frames a second. Below about 0.35 that steps
        visibly; the layout audit reports it as `clip_judder`. Slow a turn down
        by rendering more frames, not by dropping the rate.

        The phase lives in this closure, never on the mobject. Manim's
        Transform-based animations (FadeIn, FadeOut, .animate) finish by
        restoring a copy taken when the animation began, so a phase stored as
        an attribute is silently reset — the clip plays for a moment, then
        snaps back to its first frame and starts again.
        """
        self.stop_turning()
        state = {"t": (phase % 1.0) * self.duration}

        def tick(mob, dt):
            state["t"] = (state["t"] + dt * rate) % mob.duration
            mob.set_progress(state["t"] / mob.duration)

        self._turn_updater = tick
        self.add_updater(tick)
        return self

    def stop_turning(self) -> "MoleculeClip":
        updater = getattr(self, "_turn_updater", None)
        if updater is not None:
            self.remove_updater(updater)
            self._turn_updater = None
        return self

    def set_opacity(self, alpha: float):
        self._opacity = float(alpha)
        return super().set_opacity(alpha)

    # ------------------------------------------------------------------ geometry
    def _sample(self, layer: str, key: str, frame: int | None):
        if layer not in self.layers:
            raise KeyError(f"{self.asset_name} has no layer {layer!r} (has {', '.join(self.layers)})")
        data = self.layers[layer]
        f = (self.current_frame if frame is None else frame) + 1  # meta frames are 1-based
        frames = data["frames"]
        values = np.array(data[key], dtype=float)
        if len(frames) == 1:
            return values[0]
        return np.array([np.interp(f, frames, values[:, k]) for k in range(values.shape[1])])

    def _to_scene(self, u: float, v: float) -> np.ndarray:
        left, right = self.get_left()[0], self.get_right()[0]
        top, bottom = self.get_top()[1], self.get_bottom()[1]
        return np.array([left + u * (right - left), top - v * (top - bottom), 0.0])

    def point(self, layer: str, frame: int | None = None) -> np.ndarray:
        """Scene coordinates of a layer's centre (in the current frame by default)."""
        u, v = self._sample(layer, "centroid", frame)
        return self._to_scene(u, v)

    def layer_centre(self, layer: str, frame: int | None = None) -> tuple[float, float]:
        """A layer's centre in the clip's own normalised coordinates (y runs down).

        Scene coordinates say where a layer is on screen; these say where it
        sits *within the molecule*, which is what decides the side a label
        should leave from.
        """
        u, v = self._sample(layer, "centroid", frame)
        return float(u), float(v)

    def layer_box(self, layer: str, frame: int | None = None) -> tuple[float, float, float, float]:
        """(left, right, bottom, top) of a layer in scene coordinates."""
        u0, v0, u1, v1 = self._sample(layer, "bbox", frame)
        a, b = self._to_scene(u0, v0), self._to_scene(u1, v1)
        return a[0], b[0], b[1], a[1]

    def edge_of(self, layer: str, direction=RIGHT, frame: int | None = None) -> np.ndarray:
        """Point on a layer's bounding box facing `direction`: where an arrow should land."""
        left, right, bottom, top = self.layer_box(layer, frame)
        c = self.point(layer, frame)
        d = np.array(direction, dtype=float)
        x = right if d[0] > 0 else left if d[0] < 0 else c[0]
        y = top if d[1] > 0 else bottom if d[1] < 0 else c[1]
        return np.array([x, y, 0.0])


class PlayClip(Animation):
    """Scrub a MoleculeClip from `start` to `end` (fractions of the clip).

    run_time defaults to the clip's natural length; stretch it to fit narration.
    `loops` > 1 replays the range, for a turntable that should keep turning.
    """

    def __init__(self, clip: MoleculeClip, start: float = 0.0, end: float = 1.0,
                 loops: int = 1, run_time: float | None = None, rate_func=linear, **kwargs):
        self.clip_start, self.clip_end, self.loops = start, end, max(1, loops)
        if run_time is None:
            run_time = clip.duration * abs(end - start) * self.loops
        super().__init__(clip, run_time=max(run_time, 1e-3), rate_func=rate_func, **kwargs)

    def interpolate_mobject(self, alpha: float) -> None:
        a = self.rate_func(alpha) * self.loops
        frac = a - int(a) if a < self.loops else 1.0
        self.mobject.set_progress(self.clip_start + (self.clip_end - self.clip_start) * frac)


def turning(clip: MoleculeClip, seconds: float, start: float = 0.0, end: float = 1.0,
            rate_func=linear) -> PlayClip:
    """Play `clip` for `seconds` at close to its own frame rate, looping as needed.

    Stretching one pass of a clip across a long beat is the usual mistake: 168
    frames over forty seconds is four frames a second, which reads as a stutter
    rather than a turn. A clip whose motion returns to where it started can
    just go round again, so pick the number of loops that keeps playback
    nearest its natural speed. Only use this on a clip that loops seamlessly —
    a one-way reveal should be played once and followed by something else.
    """
    span = clip.duration * abs(end - start)
    loops = max(1, round(seconds / span)) if span > 1e-6 else 1
    return PlayClip(clip, start, end, loops=loops, run_time=seconds, rate_func=rate_func)


def follow_layer(mob, clip: MoleculeClip, layer: str, direction=UP, buff: float = 0.25):
    """Keep `mob` beside `layer` of `clip` as the clip plays (an updater)."""
    def place(m):
        m.next_to(clip.edge_of(layer, direction), direction, buff=buff)
    mob.add_updater(place)
    place(mob)
    return mob


__all__ = ["MoleculeClip", "PlayClip", "follow_layer", "load_manifest", "assets_root",
           "LEFT", "RIGHT", "UP", "DOWN"]
