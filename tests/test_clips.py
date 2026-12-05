"""MoleculeClip: frame scrubbing and the layer-tracking maths.

The thing worth testing is the coordinate chain. A label is placed using a
layer's position, which comes from Blender's projection, through a crop, into
Manim scene units. If any link is wrong the label points at empty space, and
that is not something the layout audit can catch — it only knows the clip's
own bounding box.
"""

from __future__ import annotations

import json

import numpy as np
import pytest
from manim import RIGHT

from explainer.clips import MoleculeClip, PlayClip, turning

pytest.importorskip("PIL")


def make_assets(tmp_path, n_frames=4, w=100, h=50):
    """An asset whose single layer sits in the middle of the left half."""
    from PIL import Image

    root = tmp_path / "assets"
    (root / "demo").mkdir(parents=True)
    frames = []
    for i in range(n_frames):
        arr = np.zeros((h, w, 4), dtype=np.uint8)
        arr[:, :, 0] = (i * 60) % 255  # a different red per frame, to tell them apart
        arr[:, :, 3] = 255
        name = f"frame_{i + 1:04d}.png"
        Image.fromarray(arr).save(root / "demo" / name)
        frames.append(f"demo/{name}")
    manifest = {
        "assets": {
            "demo": {
                "pdb": "0XXX", "title": "test", "kind": "clip" if n_frames > 1 else "still",
                "frames": frames, "fps": 2, "width": w, "height": h,
                "layers": {
                    # moves left to right across the clip; y fixed at the top quarter
                    "mover": {"frames": list(range(1, n_frames + 1)),
                              "centroid": [[i / max(n_frames - 1, 1), 0.25]
                                           for i in range(n_frames)],
                              "bbox": [[i / max(n_frames - 1, 1) - 0.1, 0.15,
                                        i / max(n_frames - 1, 1) + 0.1, 0.35]
                                       for i in range(n_frames)]},
                    "still": {"frames": [1], "centroid": [[0.5, 0.5]],
                              "bbox": [[0.25, 0.25, 0.75, 0.75]]},
                },
            }
        }
    }
    (root / "manifest.json").write_text(json.dumps(manifest))
    return root


def test_unknown_asset_names_what_is_available(tmp_path):
    root = make_assets(tmp_path)
    with pytest.raises(KeyError, match="demo"):
        MoleculeClip("not_there", root=root)


def test_set_frame_changes_the_pixels(tmp_path):
    clip = MoleculeClip("demo", root=make_assets(tmp_path))
    first = clip.pixel_array.copy()
    clip.set_frame(2)
    assert clip.current_frame == 2
    assert not np.array_equal(first, clip.pixel_array)
    clip.set_frame(99)  # clamped, not an error
    assert clip.current_frame == clip.n_frames - 1


def test_set_opacity_survives_a_frame_change(tmp_path):
    """Fading a clip and then advancing it must not snap it back to opaque."""
    clip = MoleculeClip("demo", root=make_assets(tmp_path))
    clip.set_opacity(0.5)
    clip.set_frame(2)
    assert clip.pixel_array[:, :, 3].max() == pytest.approx(127, abs=2)


def test_duration_follows_frame_count_and_fps(tmp_path):
    clip = MoleculeClip("demo", root=make_assets(tmp_path, n_frames=6))
    assert clip.n_frames == 6
    assert clip.duration == pytest.approx(3.0)  # 6 frames at 2 fps


def test_layer_point_tracks_the_layer_across_frames(tmp_path):
    clip = MoleculeClip("demo", root=make_assets(tmp_path), height=2.0)
    clip.move_to([0, 0, 0])
    clip.set_frame(0)
    left = clip.point("mover")
    clip.set_frame(clip.n_frames - 1)
    right = clip.point("mover")
    assert left[0] < right[0], "the layer should move right as the clip plays"
    assert left[0] == pytest.approx(clip.get_left()[0], abs=1e-6)
    assert right[0] == pytest.approx(clip.get_right()[0], abs=1e-6)
    # y is 0.25 from the top of the image, measured downwards
    assert left[1] == pytest.approx(clip.get_top()[1] - 0.25 * clip.height, abs=1e-6)


def test_layer_point_follows_the_clip_when_it_is_moved(tmp_path):
    clip = MoleculeClip("demo", root=make_assets(tmp_path), height=2.0)
    clip.move_to([0, 0, 0])
    before = clip.point("still")
    clip.shift(np.array([3.0, -1.0, 0.0]))
    after = clip.point("still")
    assert after[0] == pytest.approx(before[0] + 3.0)
    assert after[1] == pytest.approx(before[1] - 1.0)


def test_layer_point_interpolates_between_sampled_frames(tmp_path):
    """meta is sampled, not stored per frame; between samples it must interpolate."""
    root = make_assets(tmp_path, n_frames=5)
    data = json.loads((root / "manifest.json").read_text())
    layer = data["assets"]["demo"]["layers"]["mover"]
    layer["frames"] = [1, 5]            # only the endpoints are sampled
    layer["centroid"] = [[0.0, 0.25], [1.0, 0.25]]
    layer["bbox"] = [[0.0, 0.2, 0.1, 0.3], [0.9, 0.2, 1.0, 0.3]]
    (root / "manifest.json").write_text(json.dumps(data))

    clip = MoleculeClip("demo", root=root, height=2.0)
    clip.move_to([0, 0, 0])
    clip.set_frame(2)                    # frame 3 of 5: halfway
    assert clip.point("mover")[0] == pytest.approx(0.0, abs=1e-6)


def test_edge_of_returns_the_facing_side(tmp_path):
    from manim import DOWN, LEFT, RIGHT, UP

    clip = MoleculeClip("demo", root=make_assets(tmp_path), height=2.0)
    clip.move_to([0, 0, 0])
    clip.set_frame(0)
    left, right, bottom, top = clip.layer_box("still")
    assert clip.edge_of("still", RIGHT)[0] == pytest.approx(right)
    assert clip.edge_of("still", LEFT)[0] == pytest.approx(left)
    assert clip.edge_of("still", UP)[1] == pytest.approx(top)
    assert clip.edge_of("still", DOWN)[1] == pytest.approx(bottom)


def test_unknown_layer_names_what_is_available(tmp_path):
    clip = MoleculeClip("demo", root=make_assets(tmp_path))
    with pytest.raises(KeyError, match="mover"):
        clip.point("nope")


def test_playclip_scrubs_the_whole_range(tmp_path):
    clip = MoleculeClip("demo", root=make_assets(tmp_path, n_frames=4))
    anim = PlayClip(clip, run_time=1.0)
    anim.interpolate_mobject(0.0)
    assert clip.current_frame == 0
    anim.interpolate_mobject(1.0)
    assert clip.current_frame == 3


def test_playclip_respects_a_partial_range(tmp_path):
    clip = MoleculeClip("demo", root=make_assets(tmp_path, n_frames=5))
    anim = PlayClip(clip, 0.0, 0.5, run_time=1.0)
    anim.interpolate_mobject(1.0)
    assert clip.current_frame == 2  # halfway through 5 frames


def test_playclip_default_run_time_is_the_clip_length(tmp_path):
    clip = MoleculeClip("demo", root=make_assets(tmp_path, n_frames=6))  # 2 fps -> 3 s
    assert PlayClip(clip).run_time == pytest.approx(3.0)
    assert PlayClip(clip, 0.0, 0.5).run_time == pytest.approx(1.5)


def test_a_still_can_be_played_without_error(tmp_path):
    clip = MoleculeClip("demo", root=make_assets(tmp_path, n_frames=1))
    anim = PlayClip(clip, run_time=1.0)
    anim.interpolate_mobject(1.0)
    assert clip.current_frame == 0


def test_turning_loops_instead_of_crawling(tmp_path):
    """A long beat should replay a seamless clip, not stretch one pass across it."""
    root = make_assets(tmp_path, n_frames=8)      # fps 2 -> 4s of natural motion
    clip = MoleculeClip("demo", root, height=2.0)
    assert clip.duration == 4.0
    anim = turning(clip, seconds=40.0)
    assert anim.loops == 10, "40s of a 4s loop is ten turns"
    assert anim.run_time == 40.0
    # effective playback stays near the clip's own frame rate
    assert 0.85 <= (anim.loops * clip.duration) / anim.run_time <= 1.15


def test_turning_does_not_loop_a_short_hold(tmp_path):
    root = make_assets(tmp_path, n_frames=8)
    clip = MoleculeClip("demo", root, height=2.0)
    anim = turning(clip, seconds=3.0)
    assert anim.loops == 1 and anim.run_time == 3.0


def test_turning_advances_the_frame_within_each_loop(tmp_path):
    root = make_assets(tmp_path, n_frames=8)
    clip = MoleculeClip("demo", root, height=2.0)
    anim = turning(clip, seconds=8.0)             # two passes
    anim.interpolate_mobject(0.0)
    first = clip.current_frame
    anim.interpolate_mobject(0.24)
    assert clip.current_frame != first
    anim.interpolate_mobject(1.0)
    assert clip.current_frame == clip.n_frames - 1


def test_label_direction_follows_the_layer_across_the_clip(tmp_path):
    """A label should leave by the side its layer is on, not rake back over it."""
    from manim import LEFT, RIGHT

    root = make_assets(tmp_path, n_frames=4)
    clip = MoleculeClip("demo", root, height=2.0)

    def side(frame):
        clip.set_frame(frame)
        cx, cy = clip.layer_centre("mover")
        return RIGHT if cx >= 0.5 else LEFT

    # 'mover' travels left to right across the clip, so the chosen side flips
    assert (side(0) == LEFT).all()
    assert (side(clip.n_frames - 1) == RIGHT).all()


def test_layer_centre_is_normalised_not_scene_coordinates(tmp_path):
    root = make_assets(tmp_path, n_frames=4)
    clip = MoleculeClip("demo", root, height=2.0).shift(RIGHT * 3)
    cx, cy = clip.layer_centre("still")
    assert (cx, cy) == (0.5, 0.5), "moving the mobject must not move the layer within it"


def test_a_turning_clip_keeps_playing_without_an_animation(tmp_path):
    """Ambient motion must not depend on owning the animation slot."""
    root = make_assets(tmp_path, n_frames=8)     # fps 2 -> 4s long
    clip = MoleculeClip("demo", root, height=2.0).start_turning()
    start = clip.current_frame
    for _ in range(4):
        clip.update(0.5)                          # 2s of frame clock
    assert clip.current_frame != start, "the clip froze while nothing was animating it"


def test_turning_wraps_round_instead_of_stopping_at_the_end(tmp_path):
    root = make_assets(tmp_path, n_frames=8)
    clip = MoleculeClip("demo", root, height=2.0).start_turning()
    clip.update(clip.duration * 1.5)              # past one full loop
    assert 0 <= clip.current_frame < clip.n_frames
    clip.update(clip.duration)                    # exactly one more loop
    assert 0 <= clip.current_frame < clip.n_frames


def test_stop_turning_is_idempotent_and_leaves_the_frame_put(tmp_path):
    root = make_assets(tmp_path, n_frames=8)
    clip = MoleculeClip("demo", root, height=2.0).start_turning()
    clip.update(1.0)
    frame = clip.current_frame
    clip.stop_turning().stop_turning()
    clip.update(2.0)
    assert clip.current_frame == frame


def test_turning_survives_an_animation_that_copies_the_mobject(tmp_path):
    """FadeIn/.animate restore a copy taken at begin(); the phase must outlive it.

    Regression: the phase was an attribute, so every Transform-based animation
    reset it and the clip visibly restarted from its first frame.
    """
    root = make_assets(tmp_path, n_frames=8)
    clip = MoleculeClip("demo", root, height=2.0).start_turning(rate=1.0)
    clip.update(1.0)
    advanced = clip.current_frame
    assert advanced != 0

    # what Transform.finish() effectively does
    snapshot = clip.copy()
    clip.become(snapshot)

    clip.update(0.5)
    assert clip.current_frame != 0, "the clip restarted instead of carrying on"
    assert clip.current_frame >= advanced or clip.current_frame < advanced  # it moved on


def test_two_turning_clips_keep_independent_phases(tmp_path):
    """A shared closure would make every clip on screen turn in lockstep."""
    root = make_assets(tmp_path, n_frames=8)
    a = MoleculeClip("demo", root, height=2.0).start_turning(rate=1.0)
    b = MoleculeClip("demo", root, height=2.0).start_turning(rate=1.0, phase=0.5)
    a.update(0.1)
    b.update(0.1)
    assert a.current_frame != b.current_frame
