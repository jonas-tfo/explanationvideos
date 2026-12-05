"""Render a scene file with Manim and report back structured results."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .audit import Violation, load_audit


@dataclass
class RenderResult:
    ok: bool
    video: Path | None
    audit: list[Violation] = field(default_factory=list)
    traceback: str | None = None
    stdout: str = ""
    stderr: str = ""

    @property
    def blocking(self) -> list[Violation]:
        return [v for v in self.audit if v.blocking]

    @property
    def advisories(self) -> list[Violation]:
        return [v for v in self.audit if not v.blocking]

    @property
    def clean(self) -> bool:
        """Good enough to ship: rendered, with no blocking layout defects."""
        return self.ok and not self.blocking

    def problem_report(self) -> str:
        """The defect list handed back to the codegen model."""
        if self.traceback:
            return f"The scene failed to render. Python traceback:\n\n{self.traceback}"
        if self.blocking:
            lines = "\n".join(f"- {v}" for v in self.blocking)
            return (
                "The scene rendered, but the layout audit found these defects. "
                "Fix every one of them:\n\n" + lines
            )
        return ""


_TB = re.compile(r"(Traceback \(most recent call last\):.*)", re.S)


def _find_output(media_dir: Path, scene: str) -> Path | None:
    candidates = sorted(
        media_dir.rglob(f"{scene}.mp4"), key=lambda p: p.stat().st_mtime, reverse=True
    )
    return candidates[0] if candidates else None


def render(scene_file: Path, scene_name: str, media_dir: Path, quality: str = "l",
           timeout: float = 3600, env_extra: dict | None = None) -> RenderResult:
    scene_file = Path(scene_file).resolve()
    media_dir = Path(media_dir).resolve()
    media_dir.mkdir(parents=True, exist_ok=True)

    env = dict(os.environ)
    # Let the generated scene import the `explainer` package without installation.
    src_root = str(Path(__file__).resolve().parents[1])
    env["PYTHONPATH"] = src_root + os.pathsep + env.get("PYTHONPATH", "")
    env.update(env_extra or {})

    cmd = [
        sys.executable, "-m", "manim",
        f"-q{quality}",
        "--media_dir", str(media_dir),
        str(scene_file), scene_name,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                              cwd=scene_file.parent, env=env)
    except subprocess.TimeoutExpired as exc:
        return RenderResult(ok=False, video=None, traceback=f"render timed out after {timeout}s: {exc}")

    combined = proc.stdout + proc.stderr
    if proc.returncode != 0:
        m = _TB.search(combined)
        tb = m.group(1) if m else combined[-4000:]
        return RenderResult(ok=False, video=None, traceback=tb.strip(),
                            stdout=proc.stdout, stderr=proc.stderr)

    video = _find_output(media_dir, scene_name)
    audit: list[Violation] = []
    if video:
        audit_file = video.with_suffix(".audit.json")
        if audit_file.exists():
            audit = load_audit(audit_file)
    return RenderResult(ok=video is not None, video=video, audit=audit,
                        stdout=proc.stdout, stderr=proc.stderr,
                        traceback=None if video else "manim exited 0 but produced no video")


def probe_frames(video: Path, times: list[float], out_dir: Path) -> list[Path]:
    """Extract frames at the given timestamps, for vision review or a poster."""
    import av

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    container = av.open(str(video))
    stream = container.streams.video[0]
    pending = sorted(times)
    for frame in container.decode(stream):
        if not pending:
            break
        t = float(frame.pts * stream.time_base)
        while pending and t >= pending[0]:
            target = out_dir / f"frame_{int(pending[0] * 1000):07d}.png"
            frame.to_image().save(target)
            written.append(target)
            pending.pop(0)
    container.close()
    return written


def media_info(video: Path) -> dict:
    """Duration and stream presence — cheap sanity check on the muxed result."""
    import av

    container = av.open(str(video))
    info = {
        "duration": (container.duration or 0) / 1e6,
        "has_audio": bool(container.streams.audio),
        "has_video": bool(container.streams.video),
    }
    if container.streams.video:
        vs = container.streams.video[0]
        info["width"], info["height"] = vs.width, vs.height
    if container.streams.audio:
        a = container.streams.audio[0]
        info["audio_duration"] = float(a.duration * a.time_base) if a.duration else None
    container.close()
    return info


def render_thumbnails(scene_file: Path, out_dir: Path, count: int, media_dir: Path,
                      width: int = 1280, height: int = 720, timeout: float = 900) -> list[Path]:
    """Render each Thumb** class to a single PNG and collect them in `out_dir`.

    `-s` saves the last frame only, so a still costs a fraction of a video render.
    """
    scene_file = Path(scene_file).resolve()
    media_dir = Path(media_dir).resolve()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    env = dict(os.environ)
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1]) + os.pathsep + env.get("PYTHONPATH", "")

    written: list[Path] = []
    for i in range(1, count + 1):
        name = f"Thumb{i:02d}"
        cmd = [sys.executable, "-m", "manim", "-s", "-qh",
               "-r", f"{width},{height}", "--media_dir", str(media_dir),
               str(scene_file), name]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                              cwd=scene_file.parent, env=env)
        if proc.returncode != 0:
            continue
        images = sorted(media_dir.rglob(f"{name}*.png"), key=lambda p: p.stat().st_mtime,
                        reverse=True)
        if images:
            target = out_dir / f"thumb-{i:02d}.png"
            shutil.copy2(images[0], target)
            written.append(target)
    return written
