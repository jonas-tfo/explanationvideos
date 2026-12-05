"""Orchestration: topic (+ sources) -> researched, structured, narrated episode.

    research   OpenAlex -> verified references (fetched, never generated)
    script     LLM      -> hook + sections + cites, outro from channel config
    codegen    LLM      -> Manim scene with chapter markers and on-screen cites
    render     Manim    -> narration via local TTS, layout audited as it draws
    repair     LLM      -> fed the audit's exact coordinates, up to N rounds
    polish     vision   -> optional composition critique (soft signal)
    publish             -> MP4, SRT, poster, description.txt with chapters + refs
"""

from __future__ import annotations

import json
import shutil
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import description as desc_mod
from . import render as render_mod
from . import research as research_mod
from . import stages
from .channel import Channel
from .config import Config
from .ledger import Ledger
from .script import Script
from .sources import load as load_sources
from .thumbnail import SCENE_STUB, pick_hero, variants, write_spec


def log(msg: str):
    print(f"[explainer] {msg}", file=sys.stderr, flush=True)


@dataclass
class RunResult:
    run_dir: Path
    video: Path | None
    script: Script | None = None
    attempts: int = 0
    violations: list = field(default_factory=list)
    critique: dict | None = None
    description: Path | None = None
    thumbnails: list = field(default_factory=list)
    references: int = 0
    assets: dict = field(default_factory=dict)
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.video is not None and self.error is None


def _slug(text: str) -> str:
    out = "".join(c.lower() if c.isalnum() else "-" for c in text)
    while "--" in out:
        out = out.replace("--", "-")
    return out.strip("-")[:50] or "explainer"


def _env(cfg: Config, run_dir: Path | None = None, channel: Channel | None = None) -> dict:
    env = {
        "EXPLAINER_CACHE": str(Path(cfg.cache_dir).resolve()),
        "EXPLAINER_VOICE": cfg.voice,
        "EXPLAINER_SPEECH_MODEL": cfg.speech_model,
    }
    if channel is not None:
        music = channel.music
        if music and music != "generated" and not Path(music).expanduser().is_absolute():
            music = str(Path(music).expanduser().resolve())   # the scene runs elsewhere
        env["EXPLAINER_MUSIC"] = music
        env["EXPLAINER_MUSIC_LEVEL"] = str(channel.music_level)
        env["EXPLAINER_MUSIC_DUCK"] = str(channel.music_duck)
    if run_dir is not None:
        env["EXPLAINER_ASSETS"] = str((Path(run_dir) / "assets").resolve())
    return env


def run(cfg: Config, topic: str, source_paths: list[Path] | None = None, notes: str = "",
        polish: bool = False, final_quality: str = "h", do_research: bool = True,
        max_refs: int = 6, channel: Channel | None = None, ledger: Ledger | None = None,
        force: bool = False, thumbnails: bool = True, molecules: bool = True,
        assets_file: Path | None = None) -> RunResult:
    channel = channel or Channel.load()
    ledger = ledger if ledger is not None else Ledger.load()
    run_dir = Path(cfg.workdir) / f"{time.strftime('%Y%m%d-%H%M%S')}-{_slug(topic)}"

    # -- 0. have we covered this already? (before creating anything) -------
    overlap = ledger.similar(topic)
    if overlap:
        for score, ep in overlap[:3]:
            log(f"already covered ({score:.0%} overlap): {ep.title!r} on {ep.date}")
        if not force:
            return RunResult(run_dir=run_dir, video=None, error=(
                "topic overlaps an existing episode; pass --force to make it "
                "anyway, or pick a narrower angle"))

    run_dir.mkdir(parents=True, exist_ok=True)
    media_dir = run_dir / "media"
    scene_file = run_dir / "scene.py"
    result = RunResult(run_dir=run_dir, video=None)
    log(f"run directory: {run_dir}")

    # -- 1. research --------------------------------------------------------
    research = None
    if do_research:
        queries = stages.propose_queries(cfg, topic)
        log(f"searching OpenAlex: {'; '.join(queries)}")
        research = research_mod.gather(queries, limit=max_refs, topic=topic)
        (run_dir / "references.json").write_text(research.to_json())
        result.references = len(research.references)
        if research.references:
            log(f"{len(research.references)} verified reference(s):")
            for ref in research.references:
                log(f"  {ref.id} {ref.short()} — {ref.title[:60]}")
        else:
            log("no references found; continuing without citations")
            research = None

    # -- 2. sources + script ------------------------------------------------
    sources = load_sources(list(source_paths or []))
    if sources:
        log(f"loaded {len(sources)} source file(s): {', '.join(s.name for s in sources)}")
    log(f"writing script with {cfg.script_model} ...")
    try:
        script = stages.write_script(cfg, topic, sources, channel, research, notes=notes,
                                     covered=ledger.covered_block())
    except Exception as exc:
        result.error = f"scriptwriting failed: {exc}"
        return result
    result.script = script
    (run_dir / "script.json").write_text(script.to_json())
    log(f"script: {script.title!r} — {len(script.sections)} sections, "
        f"{len(script.cited_ids)} citation(s)")
    if script.dropped_citations:
        # The guard that matters: the model reached for a paper that does not exist.
        log(f"DROPPED invented citation ids: {', '.join(script.dropped_citations)}")

    # -- 2b. molecular assets (Blender) -------------------------------------
    asset_brief = ""
    if molecules:
        from . import molecules as mol_mod
        try:
            if assets_file:
                assets = mol_mod.load_assets_file(assets_file)
                log(f"using {len(assets)} asset spec(s) from {assets_file}")
            else:
                log(f"choosing molecular structures with {cfg.script_model} ...")
                assets = stages.propose_assets(cfg, script, research,
                                               cfg.asset_cache_dir, log=log)
            if assets:
                (run_dir / "assets.json").write_text(json.dumps(
                    {"assets": [a.to_dict() for a in assets]}, indent=1))
                frames = sum(a.frames for a in assets)
                log(f"rendering {len(assets)} molecule asset(s), {frames} frame(s) total ...")
                manifest = mol_mod.render_manifest(assets, run_dir / "assets",
                                                   cfg.asset_cache_dir, log=log)
                result.assets = manifest
                asset_brief = mol_mod.brief(manifest)
                for name, err in manifest.get("errors", {}).items():
                    log(f"asset {name} unavailable to the scene: {err.splitlines()[0]}")
        except Exception as exc:
            log(f"molecule stage failed ({exc}); continuing with drawn visuals only")

    # -- 3. code ------------------------------------------------------------
    log(f"generating scene code with {cfg.code_model} ...")
    try:
        code = stages.generate_code(cfg, script, research, asset_brief)
    except Exception as exc:
        result.error = f"codegen failed: {exc}"
        return result
    scene_file.write_text(code)

    # -- 4. mechanical repair loop -----------------------------------------
    rr = None
    for attempt in range(1, cfg.max_fix_attempts + 1):
        result.attempts = attempt
        log(f"render attempt {attempt}/{cfg.max_fix_attempts} (-q{cfg.quality}) ...")
        rr = render_mod.render(scene_file, "Explainer", media_dir, quality=cfg.quality,
                               env_extra=_env(cfg, run_dir, channel))
        (run_dir / f"attempt-{attempt}.py").write_text(scene_file.read_text())
        if rr.clean:
            log("renders clean, no blocking layout violations")
            break
        problem = rr.problem_report()
        log(("render failed" if not rr.ok else f"{len(rr.blocking)} blocking violation(s)")
            + "; repairing")
        for line in problem.splitlines()[:12]:
            log(f"  {line}")
        if attempt == cfg.max_fix_attempts:
            break
        try:
            code = stages.repair_code(cfg, script, code, problem, research, asset_brief)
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
    for v in rr.advisories:
        log(f"advisory: {v}")
    if rr.blocking:
        log(f"giving up with {len(rr.blocking)} blocking violation(s) still open; draft kept")

    # -- 5. optional vision polish -----------------------------------------
    if polish and rr.video:
        info = render_mod.media_info(rr.video)
        dur = info.get("duration") or 0
        frames = render_mod.probe_frames(rr.video, [dur * f for f in (0.1, 0.3, 0.5, 0.7, 0.9)],
                                         run_dir / "frames")
        log(f"vision critique with {cfg.vision_model} on {len(frames)} frames ...")
        result.critique = stages.critique_frames(cfg, frames)
        issues = result.critique.get("issues", [])
        if result.critique.get("verdict") == "revise" and issues:
            log(f"critique raised {len(issues)} issue(s); one polish round")
            problem = ("A reviewer looking at frames of the video reported:\n"
                       + "\n".join(f"- {i}" for i in issues))
            keep = scene_file.read_text()
            try:
                scene_file.write_text(stages.repair_code(cfg, script, keep, problem, research,
                                                         asset_brief))
                polished = render_mod.render(scene_file, "Explainer", media_dir,
                                             quality=cfg.quality, env_extra=_env(cfg, run_dir, channel))
                if polished.clean:
                    rr = polished
                    log("polish round applied")
                else:
                    log("polish round regressed; reverting")
                    scene_file.write_text(keep)
            except Exception as exc:
                log(f"polish round failed ({exc}); reverting")
                scene_file.write_text(keep)

    # -- 6. final quality render -------------------------------------------
    if final_quality and final_quality != cfg.quality:
        log(f"final render at -q{final_quality} ...")
        final = render_mod.render(scene_file, "Explainer", media_dir, quality=final_quality,
                                  env_extra=_env(cfg, run_dir, channel))
        if final.ok:
            rr = final
        else:
            log("final render failed; keeping the draft-quality render")

    # -- 7. publish ---------------------------------------------------------
    out_dir = run_dir / "out"
    out_dir.mkdir(exist_ok=True)
    stem = _slug(script.title)
    video = Path(rr.video)
    final_video = out_dir / f"{stem}.mp4"
    shutil.copy2(video, final_video)
    if video.with_suffix(".srt").exists():
        shutil.copy2(video.with_suffix(".srt"), final_video.with_suffix(".srt"))

    info = render_mod.media_info(final_video)
    duration = info.get("duration") or 0.0

    chapters = desc_mod.load_chapters(video.with_suffix(".chapters.json"))
    if not chapters:
        labels = ["Introduction"] + [s.heading for s in script.sections] + ["What next?"]
        chapters = desc_mod.chapters_from_cues(video.with_suffix(".cues.json"), labels)
        if chapters:
            log("scene emitted no chapter markers; derived them from narration starts")

    refs = script.references(research)
    written = desc_mod.write_parts(out_dir / "description", script, refs, channel,
                                   chapters, duration)
    result.description = written["description"]
    if not desc_mod.normalise(chapters, duration):
        log("WARNING: chapters do not meet YouTube's rules; description omits them")
    log(f"description: {written['description'].parent}/ "
        f"({', '.join(sorted(p.name for p in written.values()))})")

    posters = render_mod.probe_frames(final_video, [duration * 0.6], out_dir)
    if posters:
        posters[0].rename(out_dir / f"{stem}-poster.png")

    # -- 8. thumbnails ------------------------------------------------------
    if thumbnails:
        thumb_dir = out_dir / "thumbnails"
        work = run_dir / "thumbs"
        work.mkdir(exist_ok=True)
        oldest = min((r.year for r in refs if r.year), default=None)
        # Hand the thumbnail the episode's own rendered structure. Without it
        # every candidate is type on a dark field, and one episode's thumbnail
        # is indistinguishable from the next one's.
        hero = pick_hero(run_dir / "assets" / "manifest.json")
        write_spec(work / "thumbnails.json", script.headlines(), script.kicker or "",
                   channel.accent, channel.background, str(oldest) if oldest else "",
                   hero)
        (work / "thumbs.py").write_text(SCENE_STUB)
        # Not every template applies to every episode — the number-led one
        # needs a year, the hero ones need a rendered frame — so ask how many
        # candidates there will actually be rather than how many exist.
        n_thumbs = len(variants(script.headlines(), script.kicker or "", channel.accent,
                                channel.background, str(oldest) if oldest else "", hero))
        log(f"rendering {n_thumbs} thumbnail candidates ...")
        try:
            result.thumbnails = render_mod.render_thumbnails(
                work / "thumbs.py", thumb_dir, n_thumbs, run_dir / "media")
            log(f"thumbnails: {thumb_dir}/ ({len(result.thumbnails)} options)")
        except Exception as exc:
            log(f"thumbnail step failed ({exc}); video is unaffected")

    (run_dir / "result.json").write_text(json.dumps({
        "topic": topic, "title": script.title, "video": str(final_video),
        "description": str(result.description),
        "thumbnails": [str(t) for t in result.thumbnails],
        "attempts": result.attempts,
        "references": result.references, "cited": script.cited_ids,
        "dropped_citations": script.dropped_citations,
        "violations": result.violations, "critique": result.critique, "media": info,
        "assets": {k: {"pdb": v["pdb"], "title": v["title"], "frames": len(v["frames"])}
                   for k, v in (result.assets.get("assets") or {}).items()},
    }, indent=2))

    # -- 9. ledger ----------------------------------------------------------
    cited_dois = [r.doi or r.url or r.title for r in refs if r.id in set(script.cited_ids)]
    ledger.record(slug=stem, topic=topic, title=script.title,
                  sections=[s.heading for s in script.sections],
                  references=cited_dois, duration=duration,
                  video=str(final_video.resolve()), run_dir=str(run_dir.resolve()))
    log(f"recorded in ledger: {ledger.path}")

    result.video = final_video
    log(f"done: {final_video} ({duration:.1f}s, audio={info.get('has_audio')})")
    return result
