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


class ExplainerScene(LayoutAuditMixin, Scene):
    voice: str = os.environ.get("EXPLAINER_VOICE", "Hugh")
    speech_model: str = os.environ.get("EXPLAINER_SPEECH_MODEL", "phonon")
    ollama_host: str = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
    cache_dir: Path = Path(os.environ.get("EXPLAINER_CACHE", ".cache/voiceover"))
    gap_after: float = 0.25  # breathing room after each narrated line

    def setup(self):
        super().setup()
        self._cues: list[_Cue] = []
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

    # ------------------------------------------------------------------ output
    def tear_down(self):
        super().tear_down()
        movie = getattr(self.renderer.file_writer, "movie_file_path", None)
        base = Path(movie).with_suffix("") if movie else Path(type(self).__name__)
        if self._cues:
            self._write_srt(base.with_suffix(".srt"))
        self.write_audit(base.with_suffix(".audit.json"))
        if self.violations:
            print(f"[explainer] {len(self.violations)} layout violation(s):", file=sys.stderr)
            for v in self.violations:
                print(f"  {v}", file=sys.stderr)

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
