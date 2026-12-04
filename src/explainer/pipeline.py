"""Orchestration: topic (+ sources) -> script -> code -> render -> audit -> repair -> final.

The loop has two tiers:

  1. Mechanical repair. Render, collect tracebacks and layout-audit violations,
     hand them back to the codegen model. No human or vision model involved, and
     the defects are specific enough that a fix is usually one round.
  2. Optional vision polish. Once it renders clean, sample frames and let a vision
     model flag composition problems. Softer signal, so it is capped and off by
     default for speed.
"""

from __future__ import annotations

import json
import shutil
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import render as render_mod
from . import stages
from .config import Config
from .sources import load as load_sources


def log(msg: str):
    print(f"[explainer] {msg}", file=sys.stderr, flush=True)


@dataclass
class RunResult:
    run_dir: Path
    video: Path | None
    script: stages.Script | None = None
    attempts: int = 0
    violations: list = field(default_factory=list)
    critique: dict | None = None
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.video is not None and self.error is None


def _slug(text: str) -> str:
    keep = [c.lower() if c.isalnum() else "-" for c in text]
    return "".join(keep).strip("-").replace("--", "-")[:50] or "explainer"


def run(cfg: Config, topic: str, source_paths: list[Path] | None = None, notes: str = "",
        polish: bool = False, final_quality: str = "h", keep_going: bool = False) -> RunResult:
    run_dir = Path(cfg.workdir) / f"{time.strftime('%Y%m%d-%H%M%S')}-{_slug(topic)}"
    run_dir.mkdir(parents=True, exist_ok=True)
    media_dir = run_dir / "media"
    scene_file = run_dir / "scene.py"
    result = RunResult(run_dir=run_dir, video=None)
    log(f"run directory: {run_dir}")

    # -- 1. sources + script ------------------------------------------------
    sources = load_sources(list(source_paths or []))
    if sources:
        log(f"loaded {len(sources)} source(s): {', '.join(s.name for s in sources)}")
    log(f"writing script with {cfg.script_model} ...")
    try:
        script = stages.write_script(cfg, topic, sources, notes=notes)
    except Exception as exc:
        result.error = f"scriptwriting failed: {exc}"
        return result
    result.script = script
    (run_dir / "script.json").write_text(script.to_json())
    log(f"script: {script.title!r}, {len(script.beats)} beats")

    # -- 2. code ------------------------------------------------------------
    log(f"generating scene code with {cfg.code_model} ...")
    try:
        code = stages.generate_code(cfg, script)
    except Exception as exc:
        result.error = f"codegen failed: {exc}"
        return result
    scene_file.write_text(code)

    # -- 3. mechanical repair loop -----------------------------------------
    rr = None
    for attempt in range(1, cfg.max_fix_attempts + 1):
        result.attempts = attempt
        log(f"render attempt {attempt}/{cfg.max_fix_attempts} (-q{cfg.quality}) ...")
        rr = render_mod.render(scene_file, "Explainer", media_dir, quality=cfg.quality,
                               env_extra={"EXPLAINER_CACHE": str(Path(cfg.cache_dir).resolve()),
                                          "EXPLAINER_VOICE": cfg.voice,
                                          "EXPLAINER_SPEECH_MODEL": cfg.speech_model})
        (run_dir / f"attempt-{attempt}.py").write_text(scene_file.read_text())
        if rr.clean:
            log("renders clean, no layout violations")
            break
        problem = rr.problem_report()
        log(("render failed" if not rr.ok else f"{len(rr.blocking)} blocking layout violation(s)") + "; repairing")
        for line in problem.splitlines()[:12]:
            log(f"  {line}")
        if attempt == cfg.max_fix_attempts:
            break
        try:
            code = stages.repair_code(cfg, script, code, problem)
        except Exception as exc:
            result.error = f"repair failed: {exc}"
            return result
        scene_file.write_text(code)

    if rr is None or not rr.ok:
        result.error = "scene never rendered successfully"
        if rr:
            (run_dir / "last-traceback.txt").write_text(rr.traceback or "")
        return result
    result.violations = [str(v) for v in rr.audit]
    if rr.advisories:
        log(f"{len(rr.advisories)} advisory note(s) (not blocking):")
        for v in rr.advisories:
            log(f"  {v}")
    if rr.blocking and not keep_going:
        log(f"giving up with {len(rr.blocking)} blocking violation(s) still open; draft kept")

    # -- 4. optional vision polish -----------------------------------------
    if polish and rr.video:
        info = render_mod.media_info(rr.video)
        dur = info.get("duration") or 0
        times = [dur * f for f in (0.1, 0.3, 0.5, 0.7, 0.9)]
        frames = render_mod.probe_frames(rr.video, times, run_dir / "frames")
        log(f"vision critique with {cfg.vision_model} on {len(frames)} frames ...")
        result.critique = stages.critique_frames(cfg, frames)
        issues = result.critique.get("issues", [])
        if result.critique.get("verdict") == "revise" and issues:
            log(f"critique raised {len(issues)} issue(s); one polish round")
            problem = "A reviewer looking at frames of the video reported:\n" + \
                      "\n".join(f"- {i}" for i in issues)
            try:
                code = stages.repair_code(cfg, script, code, problem)
                scene_file.write_text(code)
                polished = render_mod.render(scene_file, "Explainer", media_dir, quality=cfg.quality)
                if polished.clean:
                    rr = polished
                    log("polish round applied")
                else:
                    log("polish round regressed; keeping the previous version")
                    scene_file.write_text((run_dir / f"attempt-{result.attempts}.py").read_text())
            except Exception as exc:
                log(f"polish round failed ({exc}); keeping the previous version")

    # -- 5. final quality render -------------------------------------------
    if final_quality and final_quality != cfg.quality:
        log(f"final render at -q{final_quality} ...")
        final = render_mod.render(scene_file, "Explainer", media_dir, quality=final_quality,
                                  env_extra={"EXPLAINER_CACHE": str(Path(cfg.cache_dir).resolve()),
                                             "EXPLAINER_VOICE": cfg.voice,
                                             "EXPLAINER_SPEECH_MODEL": cfg.speech_model})
        if final.ok:
            rr = final
        else:
            log("final render failed; keeping the draft quality render")

    # -- 6. collect ---------------------------------------------------------
    out_dir = run_dir / "out"
    out_dir.mkdir(exist_ok=True)
    video = Path(rr.video)
    final_video = out_dir / f"{_slug(script.title)}.mp4"
    shutil.copy2(video, final_video)
    for ext in (".srt",):
        side = video.with_suffix(ext)
        if side.exists():
            shutil.copy2(side, final_video.with_suffix(ext))
    info = render_mod.media_info(final_video)
    poster_times = [(info.get("duration") or 10) * 0.6]
    posters = render_mod.probe_frames(final_video, poster_times, out_dir)
    if posters:
        posters[0].rename(out_dir / f"{_slug(script.title)}-poster.png")
    (run_dir / "result.json").write_text(json.dumps({
        "topic": topic, "title": script.title, "video": str(final_video),
        "attempts": result.attempts, "violations": result.violations,
        "critique": result.critique, "media": info,
    }, indent=2))

    result.video = final_video
    log(f"done: {final_video} ({info.get('duration', 0):.1f}s, audio={info.get('has_audio')})")
    return result
