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
    res = run(cfg, args.topic, args.sources, notes=args.notes, polish=args.polish,
              final_quality="" if args.draft else "h", do_research=args.research,
              max_refs=args.refs, channel=Channel.load(args.channel))
    if not res.ok:
        print(res.error or "failed", file=sys.stderr)
        return 1
    print(res.video)
    if res.description:
        print(res.description)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
