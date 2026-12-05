"""Channel identity and the fixed parts of every video.

Intro and outro are deliberately NOT left to the model. A channel needs the same
sign-off every episode, and a language model rewrites it every time — that is the
opposite of a format. The model supplies the hook and the suggested next topics;
everything else here is template.

Override by dropping a `channel.toml` next to the project root.
"""

from __future__ import annotations

import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path

DEFAULT_PATH = Path("channel.toml")


@dataclass
class Channel:
    name: str = "Explainer"
    tagline: str = "science, explained properly"
    # Outro. {topics} is replaced with the model's suggested next topics.
    cta: str = (
        "If there is a topic you want explained like this, put it in the comments. "
        "I read all of them, and the suggestions genuinely decide what gets made next. "
        "{topics} "
        "If anything here was unclear or wrong, say so, and I will cover it properly "
        "in a follow up."
    )
    cta_card: str = "What should I explain next?"
    cta_sub: str = "Leave a comment"
    accent: str = "#f28c28"
    background: str = "#0f1117"
    description_footer: str = (
        "Corrections and topic suggestions are welcome in the comments.\n"
        "Animated with Manim."
    )
    # Shown under the title card at the start.
    intro_card_sub: str = ""
    sources_note: str = "Sources and further reading"
    # Background music: "generated" (an original ambient bed made to fit each
    # cut), a path to your own licensed track, or "" for none. `music_level` is
    # dBFS RMS while the narrator speaks (narration sits near -21), and the bed
    # rises by `music_duck` dB in the pauses.
    music: str = "generated"
    music_level: float = -40.0
    music_duck: float = 6.0

    @classmethod
    def load(cls, path: Path | None = None) -> "Channel":
        path = Path(path or DEFAULT_PATH)
        if not path.exists():
            return cls()
        data = tomllib.loads(path.read_text())
        known = {f for f in cls().__dict__}
        return cls(**{k: v for k, v in data.items() if k in known})

    def outro_narration(self, topics: list[str]) -> str:
        if topics:
            cleaned = [t.strip().rstrip(".") for t in topics if t.strip()][:3]
            if len(cleaned) == 1:
                phrase = f"Some people have asked about {cleaned[0]}, and that one is on the list."
            elif cleaned:
                phrase = ("Things on the list so far include "
                          + ", ".join(cleaned[:-1]) + f", and {cleaned[-1]}.")
            else:
                phrase = ""
        else:
            phrase = ""
        return " ".join(self.cta.format(topics=phrase).split())

    def to_dict(self) -> dict:
        return asdict(self)
