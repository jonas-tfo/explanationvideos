"""`ExplainerScene`: the base class generated scenes inherit from.

Combines narration (local TTS, timing driven by real audio length) with the
layout audit. A generated scene only has to do this:

    from explainer.scene import ExplainerScene

    class MyExplainer(ExplainerScene):
        voice = "Hugh"

        def construct(self):
            with self.voiceover("Here is the idea.") as beat:
                self.play(Write(title), run_time=beat.duration * 0.5)
"""

from __future__ import annotations

import contextlib
import os
import sys
import urllib.error
from dataclasses import dataclass
from pathlib import Path

from manim import Scene, config

from . import tts
from .audit import LayoutAuditMixin

WORDS_PER_SECOND = 2.6  # fallback pacing when TTS is unavailable


@dataclass
class Beat:
    text: str
    duration: float
    start: float
    audio: Path | None = None


@dataclass
class _Cue:
    start: float
    end: float
    text: str


@dataclass
class _Chapter:
    start: float
    label: str


class ExplainerScene(LayoutAuditMixin, Scene):
    voice: str = os.environ.get("EXPLAINER_VOICE", "Hugh")
    speech_model: str = os.environ.get("EXPLAINER_SPEECH_MODEL", "phonon")
    ollama_host: str = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
    cache_dir: Path = Path(os.environ.get("EXPLAINER_CACHE", ".cache/voiceover"))
    gap_after: float = 0.25  # breathing room after each narrated line
    font: str = os.environ.get("EXPLAINER_FONT", "Avenir Next")
    # "generated", a path to a track, or "" for none; see explainer.music
    music: str = os.environ.get("EXPLAINER_MUSIC", "generated")
    music_level: float = float(os.environ.get("EXPLAINER_MUSIC_LEVEL", "-40"))
    music_duck: float = float(os.environ.get("EXPLAINER_MUSIC_DUCK", "6"))
    # Sound effects: 1.0 is the tuned level, 0 turns them off entirely.
    sfx_gain: float = float(os.environ.get("EXPLAINER_SFX", "1"))
    accent: str = "#f28c28"

    def setup(self):
        super().setup()
        from manim import Text
        try:  # a clean sans reads far better than Pango's default serif
            import manimpango
            if self.font in manimpango.list_fonts():
                Text.set_default(font=self.font)
        except Exception:
            pass
        self._cues: list[_Cue] = []
        self._chapters: list[_Chapter] = []
        self._citation: object | None = None
        self._tts_ok = True
        if not self.ollama_host.startswith("http"):
            self.ollama_host = f"http://{self.ollama_host}"

    @property
    def now(self) -> float:
        return float(self.renderer.time)

    def _audio_for(self, text: str) -> Path | None:
        if not self._tts_ok:
            return None
        path = tts.cache_path(text, self.voice, self.speech_model, self.cache_dir)
        if path.exists():
            return path
        try:
            return tts.synthesize(text, path, voice=self.voice, model=self.speech_model,
                                  host=self.ollama_host)
        except (urllib.error.URLError, RuntimeError, TimeoutError, OSError) as exc:
            print(f"[explainer] TTS unavailable ({exc}); rendering silent with estimated timing",
                  file=sys.stderr)
            self._tts_ok = False
            return None

    @contextlib.contextmanager
    def voiceover(self, text: str, spoken: str | None = None):
        """Narrate `text` for the duration of the block.

        `spoken` overrides what is read aloud (phonetic spellings such as
        "R F diffusion") while subtitles keep the written form.
        """
        audio = self._audio_for(spoken or text)
        duration = tts.duration(audio) if audio else len(text.split()) / WORDS_PER_SECOND
        start = self.now
        if audio:
            self.add_sound(str(audio))
        yield Beat(text=text, duration=duration, start=start, audio=audio)
        remaining = start + duration + self.gap_after - self.now
        if remaining > 1 / config.frame_rate:
            self.wait(remaining)
        self._cues.append(_Cue(start, start + duration, text))

    def sfx(self, name: str, gain: float = 1.0):
        """Mark the next visual event with a short sound.

        Call it immediately before the `play` it belongs to — the sound starts
        at the current time, so it lands with the animation rather than after
        it. One cue per event: a sound marks a transition, never a state, and
        two overlapping cues read as a mistake.

        Effects: tick (a label appears), pop (something lands), whoosh (travel
        across frame), snap (a bond breaks), thud (an impact), rise (a build),
        chime (a reveal — two or three an episode at most).

        Never fails a render: a bad name or an unwritable cache costs the cue,
        not the video.
        """
        if self.sfx_gain <= 0:
            return
        try:
            from . import sfx as sfx_mod
            self.add_sound(str(sfx_mod.path_for(name, self.cache_dir,
                                                gain=gain * self.sfx_gain)))
        except Exception as exc:
            print(f"[explainer] sound effect {name!r} skipped ({exc})", file=sys.stderr)

    def pace(self, beat, fraction: float):
        """Wait until `fraction` of the way through the narrated beat.

        The failure mode this exists to prevent: a long beat builds its visual
        in fifteen seconds and then sits frozen for forty-five while the
        narration finishes. Call it between the steps of a beat
        (`self.pace(beat, 1/4)`, `self.pace(beat, 2/4)`, ...) and the slack is
        spread through the section instead of parked at the end. The layout
        audit reports a `static_shot` advisory when it is not.
        """
        target = beat.start + beat.duration * float(fraction)
        remaining = target - self.now
        if remaining > 1 / config.frame_rate:
            self.wait(remaining)
        return max(0.0, remaining)

    # ------------------------------------------------------------------ chapters
    def chapter(self, label: str):
        """Mark the start of a YouTube chapter at the current timestamp.

        Call at the top of each section. Timestamps come from real narration
        length, so the description's chapter list is always in sync with the cut.
        """
        self._chapters.append(_Chapter(start=self.now, label=label.strip()))

    def cite(self, short: str, duration: float | None = None):
        """Show a small source credit in the bottom-right corner.

        `short` must be a real reference ('Karikó & Weissman, 2008'); the pipeline
        only ever passes ids that were fetched and verified.
        """
        from manim import DOWN, RIGHT, FadeIn, Text

        self.clear_citation()
        label = Text(short, font_size=18, color="#9aa0aa")
        label.to_corner(RIGHT + DOWN, buff=0.35)
        self._citation = label
        self.add(label)
        self.play(FadeIn(label, run_time=0.3))
        if duration:
            self.wait(duration)
            self.clear_citation()

    def clear_citation(self):
        if self._citation is not None:
            self.remove(self._citation)
            self._citation = None

    def outro_card(self, headline: str = "What should I explain next?",
                   sub: str = "Leave a comment", accent: str = "#f28c28"):
        """The channel's fixed sign-off card. Same shape every episode."""
        from manim import DOWN, UP, FadeIn, Text, VGroup, Write

        head = Text(headline, font_size=44, weight="BOLD", color="#ffffff")
        subtitle = Text(sub, font_size=28, color=accent)
        group = VGroup(head, subtitle).arrange(DOWN, buff=0.45)
        group.scale_to_fit_width(min(group.width, 11.5))
        self.play(Write(head, run_time=1.0))
        self.play(FadeIn(subtitle, shift=UP * 0.2, run_time=0.6))
        return group

    # ------------------------------------------------------------------ look & feel
    def backdrop(self, color: str = "#1a2030", particles: int = 26, seed: int = 4):
        """Radial vignette plus slowly drifting particles behind everything.

        A flat background makes every pause feel frozen; faint ambient motion
        keeps the frame alive while the narration carries the content. Both
        layers opt out of the layout audit.
        """
        import random

        import numpy as np
        from manim import Dot, ImageMobject, VGroup, config

        from manim import RESAMPLING_ALGORITHMS
        w, h = 960, 540
        yy, xx = np.mgrid[0:h, 0:w]
        r = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2)
        base = np.array([int(config.background_color.to_hex()[i:i + 2], 16) for i in (1, 3, 5)]
                        if hasattr(config.background_color, "to_hex") else [15, 17, 23])
        glow = np.array([int(color[i:i + 2], 16) for i in (1, 3, 5)])
        t = np.clip(1 - r / 1.25, 0, 1)[..., None] ** 1.6
        # Dither before quantising, or an 8-bit gradient this subtle shows rings.
        noise = np.random.default_rng(seed).uniform(-0.5, 0.5, (h, w, 1))
        rgb = np.clip(base * (1 - t) + glow * t + noise, 0, 255).astype(np.uint8)
        img = np.dstack([rgb, np.full((h, w), 255, np.uint8)])
        bg = ImageMobject(img, resampling_algorithm=RESAMPLING_ALGORITHMS["bilinear"])
        bg.stretch_to_fit_width(config.frame_width)
        bg.stretch_to_fit_height(config.frame_height)
        bg.audit_skip = True
        rng = random.Random(seed)
        dots = VGroup()
        for _ in range(particles):
            d = Dot(radius=rng.uniform(0.012, 0.035), color="#9fb3d9",
                    fill_opacity=rng.uniform(0.12, 0.35))
            d.move_to([rng.uniform(-6.8, 6.8), rng.uniform(-3.8, 3.8), 0])
            d.velocity = np.array([rng.uniform(-0.06, 0.06), rng.uniform(0.02, 0.1), 0])
            dots.add(d)

        def drift(group, dt):
            for d in group:
                d.shift(d.velocity * dt)
                if d.get_y() > 3.9:
                    d.set_y(-3.9)
                if abs(d.get_x()) > 6.9:
                    d.set_x(-np.sign(d.get_x()) * 6.8)
        dots.add_updater(drift)
        dots.audit_skip = True
        self.add(bg, dots)
        self._backdrop = (bg, dots)
        return bg, dots

    def section_card(self, number: int, heading: str, kicker: str = ""):
        """Chapter transition: big numbered title, then it docks as a corner header.

        Marks the YouTube chapter itself, so a section cannot be drawn without
        getting a timestamp. Returns the docked header, to fade out with the
        section.
        """
        self.chapter(heading)
        from manim import (DOWN, LEFT, ORIGIN, RIGHT, UL, UP, FadeIn, FadeOut,
                           GrowFromEdge, Line, Text, VGroup, Write)

        num = Text(f"{number:02d}", font_size=120, weight="BOLD", color=self.accent)
        num.set_opacity(0.9)
        title = Text(heading, font_size=56, weight="BOLD", color="#ffffff")
        title.scale_to_fit_width(min(title.width, 11.5))
        rule = Line(LEFT * 1.1, RIGHT * 1.1, stroke_width=5, color=self.accent)
        parts = [num, title, rule]
        if kicker:
            parts.append(Text(kicker, font_size=26, color="#8a93a6"))
        VGroup(*parts).arrange(DOWN, buff=0.35, aligned_edge=LEFT).move_to(ORIGIN)
        # A chapter break is the one transition every episode has, so it cues
        # itself here rather than relying on each scene to remember.
        self.sfx("whoosh")
        self.play(FadeIn(num, shift=UP * 0.3), run_time=0.5)
        self.play(Write(title), GrowFromEdge(rule, LEFT), run_time=0.9)
        if kicker:
            self.play(FadeIn(parts[3]), run_time=0.4)
        self.wait(0.6)
        header = VGroup(
            Text(f"{number:02d}", font_size=24, weight="BOLD", color=self.accent),
            Text(heading, font_size=24, weight="BOLD", color="#c9cfdb"),
        ).arrange(RIGHT, buff=0.2).to_corner(UL, buff=0.4)
        self.sfx("tick", gain=0.7)
        self.play(FadeOut(VGroup(*parts[2:])), num.animate.become(header[0]),
                  title.animate.become(header[1]), run_time=0.8)
        self.remove(num, title)
        self.add(header)
        return header

    # ------------------------------------------------------------------ molecules
    def molecule(self, name: str, height: float | None = None, width: float | None = None,
                 frame: int = 0):
        """A Blender-rendered PDB structure from this run's asset manifest.

        Stills and clips are both `MoleculeClip`s; animate a clip with
        `PlayClip(clip, run_time=...)` and attach labels with `label_layer`.
        """
        from .clips import MoleculeClip
        return MoleculeClip(name, height=height, width=width, frame=frame)

    def label_layer(self, clip, layer: str, text: str, direction=None, color: str | None = None,
                    buff: float = 0.45, follow: bool = True, font_size: int = 24):
        """A chip + leader line pointing at one layer of a rendered molecule.

        `direction` defaults to "auto": the label goes out the side the layer
        is already nearest, so the leader line leaves the structure instead of
        raking back across it. A label pulled to the far side of a molecule
        draws its line straight over whatever sits in between, which is how
        the RuvC tag ended up crossing the guide RNA.
        """
        import numpy as np
        from manim import DOWN, LEFT, RIGHT, UP, Line, VGroup

        from .bio import PALETTE, chip

        if direction is None or (isinstance(direction, str) and direction == "auto"):
            cx, cy = clip.layer_centre(layer)          # normalised, y-down
            direction = (RIGHT if cx >= 0.5 else LEFT) if abs(cx - 0.5) >= abs(cy - 0.5) \
                else (DOWN if cy >= 0.5 else UP)
        tag = chip(text, color or PALETTE["accent"], font_size=font_size)
        line = Line(stroke_width=2.5, color=color or PALETTE["accent"])

        def place(group):
            anchor = clip.edge_of(layer, direction)
            target = clip.point(layer)
            group[0].next_to(anchor, direction, buff=buff)
            start = group[0].get_critical_point(-np.array(direction, dtype=float))
            group[1].put_start_and_end_on(start, (anchor + target) / 2)
        group = VGroup(tag, line)
        place(group)
        if follow:
            group.add_updater(place)
        return group

    # ------------------------------------------------------------------ output
    def _add_music(self):
        """Lay the music bed under the whole video, shaped around the narration.

        Done last, because only now are the length and every cue known. Manim
        mixes the audio track after tear_down, so a sound added here still
        lands in the file.
        """
        if not self._cues or not self.music or self.now <= 0:
            return
        from . import music as music_mod
        try:
            bed = music_mod.bed_for(self.now, [(c.start, c.end) for c in self._cues],
                                    seed_text=self._cues[0].text, cache_dir=self.cache_dir,
                                    level=self.music_level, duck=self.music_duck,
                                    source=self.music)
        except Exception as exc:  # music is a nicety; never lose the render over it
            print(f"[explainer] music skipped ({exc})", file=sys.stderr)
            return
        if bed is not None:
            self.add_sound(str(bed), time_offset=-self.now)

    def tear_down(self):
        self._add_music()
        super().tear_down()
        movie = getattr(self.renderer.file_writer, "movie_file_path", None)
        base = Path(movie).with_suffix("") if movie else Path(type(self).__name__)
        if self._cues:
            self._write_srt(base.with_suffix(".srt"))
            self._write_json(base.with_suffix(".cues.json"),
                             [{"start": c.start, "end": c.end, "text": c.text} for c in self._cues])
        if self._chapters:
            self._write_json(base.with_suffix(".chapters.json"),
                             [{"start": c.start, "label": c.label} for c in self._chapters])
        self.write_audit(base.with_suffix(".audit.json"))
        if self.violations:
            print(f"[explainer] {len(self.violations)} layout violation(s):", file=sys.stderr)
            for v in self.violations:
                print(f"  {v}", file=sys.stderr)

    def _write_json(self, target: Path, payload):
        import json
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, indent=2))

    def _write_srt(self, target: Path):
        def ts(t: float) -> str:
            ms = int(round(t * 1000))
            h, ms = divmod(ms, 3_600_000)
            m, ms = divmod(ms, 60_000)
            s, ms = divmod(ms, 1000)
            return f"{h:02}:{m:02}:{s:02},{ms:03}"

        lines = []
        for i, cue in enumerate(self._cues, 1):
            lines += [str(i), f"{ts(cue.start)} --> {ts(cue.end)}", cue.text, ""]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("\n".join(lines))
