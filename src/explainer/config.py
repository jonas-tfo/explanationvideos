"""Central configuration. Everything overridable by environment variable."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _host() -> str:
    h = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
    return h if h.startswith("http") else f"http://{h}"


@dataclass
class Config:
    # --- models -----------------------------------------------------------
    # Script quality is the bottleneck for a channel: the render loop is
    # mechanical, but a flat hook cannot be repaired automatically. Writing and
    # codegen default to Claude through the headless `claude` CLI (use
    # `claude:<model>`, e.g. claude:opus, to pick a model); set
    # EXPLAINER_SCRIPT_MODEL=ollama:gemma4:12b to run the writing locally, or
    # mistral:mistral-large-latest to use the Mistral API.
    script_model: str = field(default_factory=lambda: os.environ.get("EXPLAINER_SCRIPT_MODEL", "claude"))
    code_model: str = field(default_factory=lambda: os.environ.get("EXPLAINER_CODE_MODEL", "claude"))
    vision_model: str = field(default_factory=lambda: os.environ.get("EXPLAINER_VISION_MODEL", "ollama:gemma4:12b"))
    speech_model: str = field(default_factory=lambda: os.environ.get("EXPLAINER_SPEECH_MODEL", "phonon"))
    voice: str = field(default_factory=lambda: os.environ.get("EXPLAINER_VOICE", "Hugh"))

    ollama_host: str = field(default_factory=_host)

    # --- paths ------------------------------------------------------------
    workdir: Path = field(default_factory=lambda: Path(os.environ.get("EXPLAINER_WORKDIR", "runs")))
    cache_dir: Path = field(default_factory=lambda: Path(os.environ.get("EXPLAINER_CACHE", ".cache/voiceover")))
    # Structures and Blender frames are large, slow and independent of the
    # voice, so they live beside the voiceover cache rather than inside it.
    asset_cache_dir: Path = field(default_factory=lambda: Path(
        os.environ.get("EXPLAINER_STRUCTURE_CACHE", ".cache")))

    # --- loop -------------------------------------------------------------
    max_fix_attempts: int = 4       # render/audit repair rounds
    max_polish_rounds: int = 1      # vision-critique rounds after it renders clean
    quality: str = "l"              # manim -q flag for loop renders; final pass uses -qh

    def model_parts(self, spec: str) -> tuple[str, str]:
        """'ollama:gemma4:12b' -> ('ollama', 'gemma4:12b'); 'claude' -> ('claude', '')."""
        backend, _, name = spec.partition(":")
        return backend, name
