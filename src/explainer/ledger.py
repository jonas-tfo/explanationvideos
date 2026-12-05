"""The channel ledger: what has already been covered.

Two jobs:

1. Stop episode 12 from re-explaining episode 3. The ledger is checked before
   writing and the covered titles are passed to the scriptwriter, which is told
   it may *reference* earlier episodes but must not re-teach them.
2. Be the channel's own record — what was published, when, and which papers each
   episode cited, so a correction can be traced back to its source.

Stored as a single JSON file at the project root (`ledger.json`), appended to
only when a run produces a video.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .research import topic_terms

DEFAULT_PATH = Path("ledger.json")
SIMILAR_THRESHOLD = 0.6  # Jaccard overlap of topic terms


@dataclass
class Episode:
    slug: str
    topic: str
    title: str
    date: str
    sections: list[str] = field(default_factory=list)
    references: list[str] = field(default_factory=list)   # DOIs actually cited
    duration: float = 0.0
    video: str = ""
    run_dir: str = ""

    def terms(self) -> set[str]:
        return topic_terms(f"{self.topic} {self.title}")


@dataclass
class Ledger:
    path: Path = DEFAULT_PATH
    episodes: list[Episode] = field(default_factory=list)

    # -- io ----------------------------------------------------------------
    @classmethod
    def load(cls, path: Path | None = None) -> "Ledger":
        path = Path(path or DEFAULT_PATH)
        if not path.exists():
            return cls(path=path)
        try:
            raw = json.loads(path.read_text())
        except json.JSONDecodeError:
            return cls(path=path)
        known = set(Episode.__dataclass_fields__)
        eps = [Episode(**{k: v for k, v in e.items() if k in known}) for e in raw.get("episodes", [])]
        return cls(path=path, episodes=eps)

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"episodes": [asdict(e) for e in self.episodes]}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2))
        tmp.replace(self.path)

    # -- queries -----------------------------------------------------------
    def similar(self, topic: str, threshold: float = SIMILAR_THRESHOLD) -> list[tuple[float, Episode]]:
        """Episodes whose subject overlaps this topic, most similar first."""
        terms = topic_terms(topic)
        if not terms:
            return []
        hits = []
        for ep in self.episodes:
            other = ep.terms()
            if not other:
                continue
            overlap = len(terms & other) / len(terms | other)
            if overlap >= threshold:
                hits.append((overlap, ep))
        hits.sort(key=lambda x: -x[0])
        return hits

    def covered_block(self, limit: int = 20) -> str:
        """The 'already covered' note handed to the scriptwriter."""
        if not self.episodes:
            return ""
        recent = self.episodes[-limit:]
        lines = "\n".join(f"- {e.title}" for e in recent)
        return (
            "Episodes this channel has already published. Do not re-explain these "
            "from scratch; you may refer to them in passing as something the viewer "
            "may already have seen.\n\n" + lines
        )

    # -- mutation ----------------------------------------------------------
    def add(self, episode: Episode) -> Episode:
        self.episodes = [e for e in self.episodes if e.slug != episode.slug]
        self.episodes.append(episode)
        self.save()
        return episode

    def record(self, *, slug: str, topic: str, title: str, sections: list[str],
               references: list[str], duration: float, video: str, run_dir: str) -> Episode:
        return self.add(Episode(
            slug=slug, topic=topic, title=title,
            date=time.strftime("%Y-%m-%d"), sections=sections,
            references=references, duration=duration, video=video, run_dir=run_dir,
        ))
