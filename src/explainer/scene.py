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

    def setup(self):
        super().setup()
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

    # ------------------------------------------------------------------ output
    def tear_down(self):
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
