"""Command line entry point."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import tts
from .config import Config
from .pipeline import run


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="explainer",
        description="Turn a topic (and optional PDFs) into a narrated Manim explainer.",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    m = sub.add_parser("make", help="generate a video")
    m.add_argument("topic", help="what the video should explain")
    m.add_argument("--pdf", "--source", dest="sources", action="append", default=[],
                   type=Path, help="PDF or text file for grounding (repeatable)")
    m.add_argument("--notes", default="", help="extra direction for the scriptwriter")
    m.add_argument("--voice", default=None, help="TTS voice (see `explainer voices`)")
    m.add_argument("--script-model", default=None)
    m.add_argument("--code-model", default=None, help="e.g. claude or ollama:gemma4:12b")
    m.add_argument("--vision-model", default=None)
    m.add_argument("--polish", action="store_true", help="add a vision-model critique round")
    m.add_argument("--attempts", type=int, default=None, help="max mechanical repair rounds")
    m.add_argument("--draft", action="store_true", help="skip the final high-quality render")
    m.add_argument("--no-research", dest="research", action="store_false", default=True,
                   help="skip the OpenAlex reference search")
    m.add_argument("--refs", type=int, default=6, help="max references to gather")
    m.add_argument("--channel", type=Path, default=None, help="channel.toml to use")
    m.add_argument("--force", action="store_true",
                   help="make it even if the ledger says the topic is covered")
    m.add_argument("--no-thumbnails", dest="thumbnails", action="store_false", default=True)
    m.add_argument("--no-molecules", dest="molecules", action="store_false", default=True,
                   help="skip the Blender structure stage (drawn visuals only)")
    m.add_argument("--assets", type=Path, default=None, metavar="FILE",
                   help="render these molecule specs instead of asking the model")
    m.add_argument("--ledger", type=Path, default=None, help="ledger.json to use")
    m.add_argument("--workdir", type=Path, default=None)

    s = sub.add_parser("script", help="write the script only, print JSON")
    s.add_argument("topic")
    s.add_argument("--pdf", "--source", dest="sources", action="append", default=[], type=Path)
    s.add_argument("--notes", default="")
    s.add_argument("--script-model", default=None)
    s.add_argument("--no-research", dest="research", action="store_false", default=True)
    s.add_argument("--refs", type=int, default=6)

    rs = sub.add_parser("research", help="find and print verified references for a topic")
    rs.add_argument("topic")
    rs.add_argument("--refs", type=int, default=6)
    rs.add_argument("--script-model", default=None)

    r = sub.add_parser("render", help="render an existing scene file with the audit")
    r.add_argument("scene_file", type=Path)
    r.add_argument("--name", default="Explainer")
    r.add_argument("--quality", default="l")
    r.add_argument("--media-dir", type=Path, default=Path("media"))

    lg = sub.add_parser("ledger", help="show what the channel has already covered")
    lg.add_argument("--ledger", type=Path, default=None)
    lg.add_argument("--check", default=None, metavar="TOPIC",
                    help="report overlap with an existing episode")

    tb = sub.add_parser("thumbs", help="render thumbnail candidates without making a video")
    tb.add_argument("headline", nargs="+", help="one or more headline options")
    tb.add_argument("--kicker", default="")
    tb.add_argument("--number", default="", help="a year or figure for the number template")
    tb.add_argument("--out", type=Path, default=Path("thumbnails"))
    tb.add_argument("--channel", type=Path, default=None)

    mol = sub.add_parser("molecules", help="inspect or render molecular structures")
    mol.add_argument("target", help="a PDB id to describe, or a JSON asset spec file to render")
    mol.add_argument("--out", type=Path, default=Path("assets"),
                     help="where to write frames and manifest.json when rendering")
    mol.add_argument("--search", action="store_true",
                     help="treat the target as search text and list matching PDB entries")

    v = sub.add_parser("voices", help="list voices of the speech model")
    v.add_argument("--model", default="phonon")

    sub.add_parser("say", help="synthesize one line").add_argument("text")

    args = p.parse_args(argv)
    cfg = Config()
    for attr in ("script_model", "code_model", "vision_model", "voice"):
        val = getattr(args, attr, None)
        if val:
            setattr(cfg, attr, val)
    if getattr(args, "workdir", None):
        cfg.workdir = args.workdir
    if getattr(args, "attempts", None):
        cfg.max_fix_attempts = args.attempts

    if args.cmd == "ledger":
        from .ledger import Ledger
        led = Ledger.load(args.ledger)
        if args.check:
            hits = led.similar(args.check)
            if not hits:
                print(f"no overlap: {args.check!r} looks new")
                return 0
            for score, ep in hits:
                print(f"{score:.0%}  {ep.date}  {ep.title}")
            return 1
        if not led.episodes:
            print("ledger is empty")
            return 0
        for ep in led.episodes:
            mins = f"{ep.duration / 60:.1f}m" if ep.duration else "-"
            print(f"{ep.date}  {mins:>6}  {ep.title}")
            for sec in ep.sections:
                print(f"              · {sec}")
        return 0

    if args.cmd == "thumbs":
        import tempfile

        from .channel import Channel
        from .render import render_thumbnails
        from .thumbnail import SCENE_STUB, TEMPLATES, write_spec
        ch = Channel.load(args.channel)
        work = Path(tempfile.mkdtemp(prefix="thumbs-"))
        write_spec(work / "thumbnails.json", list(args.headline), args.kicker,
                   ch.accent, ch.background, args.number)
        (work / "thumbs.py").write_text(SCENE_STUB)
        out = render_thumbnails(work / "thumbs.py", args.out, len(TEMPLATES), work / "media")
        for path in out:
            print(path)
        return 0 if out else 1

    if args.cmd == "molecules":
        from . import molecules as mol_mod
        if args.search:
            hits = mol_mod.search(args.target)
            for pid, title in hits:
                print(f"{pid}  {title}")
            return 0 if hits else 1
        target = Path(args.target)
        if target.exists():
            specs = mol_mod.load_assets_file(target)
            print(f"rendering {len(specs)} asset(s), "
                  f"{sum(a.frames for a in specs)} frame(s)", file=sys.stderr)
            manifest = mol_mod.render_manifest(specs, args.out, cfg.asset_cache_dir,
                                               log=lambda m: print(m, file=sys.stderr))
            for name, entry in manifest["assets"].items():
                print(f"{name}  {entry['pdb']}  {len(entry['frames'])} frame(s)  {entry['title'][:60]}")
            for name, err in manifest["errors"].items():
                print(f"{name}  FAILED  {err.splitlines()[0]}", file=sys.stderr)
            return 1 if manifest["errors"] else 0
        try:
            s = mol_mod.fetch(args.target, cfg.asset_cache_dir)
        except mol_mod.StructureError as exc:
            print(exc, file=sys.stderr)
            return 1
        print(f"{s.pdb_id}  {s.title}")
        if s.year:
            print(f"  published {s.year}" + (f"  doi:{s.doi}" if s.doi else ""))
        for c in s.chains:
            print(f"  chain {c.id:3s} {c.kind:8s} {c.residues:5d} res  {c.description[:60]}")
        return 0

    if args.cmd == "voices":
        for voice in tts.list_voices(args.model):
            print(voice)
        return 0

    if args.cmd == "say":
        out = Path("say.wav")
        tts.synthesize(args.text, out, voice=cfg.voice, model=cfg.speech_model, host=cfg.ollama_host)
        print(f"{out} ({tts.duration(out):.2f}s)")
        return 0

    if args.cmd == "research":
        from .research import gather
        from .stages import propose_queries
        queries = propose_queries(cfg, args.topic)
        print("queries:", "; ".join(queries), file=sys.stderr)
        res = gather(queries, limit=args.refs, topic=args.topic)
        for ref in res.references:
            print(f"{ref.id}  {'[historical] ' if ref.landmark else ''}{ref.full()}")
        return 0

    if args.cmd == "script":
        from .channel import Channel
        from .research import gather
        from .sources import load as load_sources
        from .stages import propose_queries, write_script
        research = None
        if args.research:
            research = gather(propose_queries(cfg, args.topic), limit=args.refs, topic=args.topic)
        script = write_script(cfg, args.topic, load_sources(args.sources),
                              Channel.load(), research, notes=args.notes)
        print(script.to_json())
        return 0

    if args.cmd == "render":
        from .render import render as do_render
        res = do_render(args.scene_file, args.name, args.media_dir, quality=args.quality)
        if not res.ok:
            print(res.traceback or "render failed", file=sys.stderr)
            return 1
        print(res.video)
        for v in res.audit:
            print(f"  {v}", file=sys.stderr)
        return 1 if res.blocking else 0

    from .channel import Channel
    from .ledger import Ledger
    res = run(cfg, args.topic, args.sources, notes=args.notes, polish=args.polish,
              final_quality="" if args.draft else "h", do_research=args.research,
              max_refs=args.refs, channel=Channel.load(args.channel),
              ledger=Ledger.load(args.ledger), force=args.force,
              thumbnails=args.thumbnails, molecules=args.molecules,
              assets_file=args.assets)
    if not res.ok:
        print(res.error or "failed", file=sys.stderr)
        return 1
    print(res.video)
    if res.description:
        print(res.description.parent)
    for t in res.thumbnails:
        print(t)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
