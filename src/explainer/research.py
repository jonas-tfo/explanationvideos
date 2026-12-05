"""Reference discovery via OpenAlex.

Citations are FETCHED, never generated. A model asked for "the paper that
introduced mRNA vaccines" will happily invent an author list and a DOI that
resolves to nothing, which is the one error a science channel cannot afford.
So: the scriptwriter may only cite reference ids from a list retrieved here,
and `validate_citations()` strips anything it made up anyway.

Two passes per query, because they surface different things:
  * landmark — `title_and_abstract.search` sorted by citations, which finds the
    historically important paper (Karikó & Weissman 2008 for mRNA vaccines)
  * recent   — relevance search, which finds current reviews

No contact details are sent to OpenAlex. Their "polite pool" invites a mailto
in the User-Agent for better rate limits; set EXPLAINER_CONTACT yourself if you
want that, it is deliberately not auto-filled from anything on this machine.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field

OPENALEX = "https://api.openalex.org/works"
USER_AGENT = "explainer-research/0.1"


@dataclass
class Reference:
    id: str                      # R1, R2, ... — how the script cites it
    title: str
    authors: list[str]
    year: int | None
    venue: str | None
    doi: str | None
    citations: int = 0
    url: str | None = None
    landmark: bool = False
    tags: list[str] = field(default_factory=list)  # OpenAlex topics + keywords

    # -- formatting --------------------------------------------------------
    def printable_authors(self) -> tuple[list[str], bool]:
        """Author names that can actually be shown, and whether any were dropped.

        Some publisher deposits are mis-encoded at source — OpenAlex and
        Crossref agree on the mojibake, so it cannot be repaired from
        metadata — and a reference list reading "Jes\ufffds Garc\ufffda" looks
        like the channel cannot spell its sources' names. Dropping the
        unrenderable names and keeping "et al." is wrong by omission rather
        than wrong on the page.
        """
        good = [a for a in self.authors if "\ufffd" not in a]
        return good, len(good) != len(self.authors)

    def short(self) -> str:
        """On-screen form: 'Karikó & Weissman, 2008'."""
        authors, dropped = self.printable_authors()
        if not authors:
            return f"{self.title[:30]}, {self.year or 'n.d.'}"
        last = [a.split()[-1] for a in authors]
        if dropped and len(last) < 3:
            return f"{last[0]} et al., {self.year or 'n.d.'}"
        if len(last) == 1:
            who = last[0]
        elif len(last) == 2:
            who = f"{last[0]} & {last[1]}"
        else:
            who = f"{last[0]} et al."
        return f"{who}, {self.year or 'n.d.'}"

    def full(self) -> str:
        """Description form, with a resolvable link."""
        names, dropped = self.printable_authors()
        authors = ", ".join(names[:4]) + (" et al." if len(names) > 4 or dropped else "")
        bits = [f"{authors} ({self.year or 'n.d.'}). {self.title}."]
        if self.venue:
            bits.append(f"{self.venue}.")
        link = self.doi or self.url
        if link:
            bits.append(link)
        return " ".join(bits)

    def brief(self) -> str:
        """Compact line for the scriptwriter prompt."""
        tag = " [landmark]" if self.landmark else ""
        return f"{self.id}{tag}: {self.short()} — {self.title} ({self.citations} citations)"


@dataclass
class Research:
    queries: list[str] = field(default_factory=list)
    references: list[Reference] = field(default_factory=list)

    def by_id(self) -> dict[str, Reference]:
        return {r.id: r for r in self.references}

    def prompt_block(self) -> str:
        if not self.references:
            return ""
        lines = "\n".join(r.brief() for r in self.references)
        return (
            "Verified references you may cite. Cite ONLY by these ids, in the "
            '"cites" field of a section. Never invent a paper, author or year, '
            "and never put a citation id inside narration text.\n\n" + lines
        )

    def to_json(self) -> str:
        return json.dumps(
            {"queries": self.queries, "references": [asdict(r) for r in self.references]},
            indent=2,
        )


def _get(url: str, timeout: float = 30) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    contact = os.environ.get("EXPLAINER_CONTACT", "").strip()
    if contact:  # opt-in only
        req.add_header("From", contact)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def _parse(work: dict) -> Reference | None:
    title = (work.get("display_name") or "").strip()
    if not title:
        return None
    authors = [
        a["author"]["display_name"]
        for a in work.get("authorships", [])
        if a.get("author", {}).get("display_name")
    ]
    loc = work.get("primary_location") or {}
    source = (loc.get("source") or {}).get("display_name")
    oa = work.get("open_access") or {}
    tags = [t.get("display_name", "") for t in (work.get("topics") or [])]
    tags += [k.get("display_name", "") for k in (work.get("keywords") or [])]
    return Reference(
        id="",
        title=title,
        authors=authors,
        year=work.get("publication_year"),
        venue=source,
        doi=work.get("doi"),
        citations=work.get("cited_by_count", 0) or 0,
        url=oa.get("oa_url") or (work.get("ids") or {}).get("openalex"),
        tags=[t for t in tags if t],
    )


ORIGINS_BEFORE = 2016  # "how did this field start" cut-off


SELECT = ("display_name,publication_year,authorships,primary_location,doi,"
          "cited_by_count,open_access,ids,topics,keywords")


def _search(query: str, mode: str, per_page: int = 6) -> list[Reference]:
    q = urllib.parse.quote(query)
    if mode == "origins":
        # Foundational work gets buried under modern mega-cited trials, so ask
        # for it explicitly by capping the year.
        url = (f"{OPENALEX}?filter=title_and_abstract.search:{q},"
               f"publication_year:<{ORIGINS_BEFORE}"
               f"&sort=cited_by_count:desc&per_page={per_page}&select={SELECT}")
    elif mode == "landmark":
        url = (f"{OPENALEX}?filter=title_and_abstract.search:{q}"
               f"&sort=cited_by_count:desc&per_page={per_page}&select={SELECT}")
    else:
        url = f"{OPENALEX}?search={q}&per_page={per_page}&select={SELECT}"
    try:
        data = _get(url)
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        return []
    out = []
    for work in data.get("results", []):
        ref = _parse(work)
        if ref:
            ref.landmark = mode == "origins"
            out.append(ref)
    return out


def _key(ref: Reference) -> str:
    if ref.doi:
        return ref.doi.lower()
    return re.sub(r"\W+", "", ref.title.lower())[:80]


STOPWORDS = {
    "how", "what", "why", "when", "does", "did", "the", "and", "for", "with",
    "from", "into", "using", "work", "works", "working", "explained", "explain",
    "introduction", "overview", "modern", "new", "about", "its", "their", "are",
    "that", "this", "can", "you", "your", "science", "research", "study",
}


def topic_terms(topic: str) -> set[str]:
    """Distinctive words a relevant paper should mention somewhere."""
    words = re.findall(r"[a-z0-9\-]+", topic.lower())
    return {w for w in words if len(w) >= 3 and w not in STOPWORDS}


def anchor_query(topic: str) -> str:
    """The topic with filler words removed, used as a deterministic first query.

    Model-proposed queries vary run to run, and a weak set quietly produces a
    weak bibliography. Anchoring on the topic itself guarantees a floor.
    """
    words = [w for w in re.findall(r"[A-Za-z0-9\-]+", topic) if w.lower() not in STOPWORDS]
    return " ".join(words[:8]) or topic


def _relevant(ref: Reference, terms: set[str]) -> bool:
    """Keep only papers that actually mention the subject.

    Sorting an `origins` query by citations happily returns the most-cited old
    paper that merely shares a generic word ("vaccine"), so check the title plus
    OpenAlex's own topics and keywords. Those keywords are what rescue a paper
    like Brenner 1961, whose title never says "mRNA" but which is tagged with it.
    """
    if not terms:
        return True
    hay = " ".join([ref.title] + ref.tags).lower()
    return any(t in hay for t in terms)


def _first_author(ref: Reference) -> str:
    return ref.authors[0].split()[-1].lower() if ref.authors else ref.title[:20].lower()


def gather(queries: list[str], limit: int = 6, min_citations: int = 5,
           max_per_author: int = 2, topic: str = "") -> Research:
    """Fetch, dedupe and rank references for the given queries.

    Selection is quota-based rather than "top N by citations". Pure citation
    ranking on a medical topic returns six near-identical clinical trials and
    buries the paper the field actually started with.
    """
    terms = topic_terms(topic) if topic else set()
    buckets: dict[str, dict[str, Reference]] = {"origins": {}, "landmark": {}, "recent": {}}
    for query in queries[:3]:
        for mode in ("origins", "landmark", "recent"):
            for ref in _search(query, mode):
                k = _key(ref)
                if k and k not in buckets[mode] and _relevant(ref, terms):
                    buckets[mode][k] = ref

    def pool(mode: str) -> list[Reference]:
        refs = [r for r in buckets[mode].values() if r.citations >= min_citations or mode == "origins"]
        refs.sort(key=lambda r: -r.citations)
        return refs

    # Aim for a third of the list on origins so the video can open historically.
    quotas = [("origins", max(1, limit // 3)), ("landmark", limit), ("recent", limit)]

    chosen: list[Reference] = []
    taken: set[str] = set()
    author_count: dict[str, int] = {}

    def take(ref: Reference) -> bool:
        k = _key(ref)
        if k in taken:
            return False
        who = _first_author(ref)
        if author_count.get(who, 0) >= max_per_author:
            return False  # keep one group's trial series from eating the list
        taken.add(k)
        author_count[who] = author_count.get(who, 0) + 1
        ref.landmark = ref.landmark or (ref.year or 9999) < ORIGINS_BEFORE  # "historical" marker
        chosen.append(ref)
        return True

    for mode, quota in quotas:
        got = 0
        for ref in pool(mode):
            if len(chosen) >= limit or got >= quota:
                break
            if take(ref):
                got += 1

    chosen.sort(key=lambda r: (r.year or 9999))  # chronological reads better in a description
    for i, ref in enumerate(chosen, 1):
        ref.id = f"R{i}"
    return Research(queries=queries, references=chosen)


def fetch_doi(doi: str) -> Reference | None:
    """Look up one paper by DOI. Lets a user pin a reference they know matters
    (the 2007 phage-resistance paper, a clinical trial) while keeping the rule
    that nothing reaches the script unless OpenAlex confirms it exists."""
    doi = doi.strip().removeprefix("https://doi.org/").removeprefix("doi:")
    url = f"{OPENALEX}/doi:{urllib.parse.quote(doi)}?select={SELECT}"
    try:
        ref = _parse(_get(url))
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        return None
    if ref:
        ref.landmark = (ref.year or 9999) < ORIGINS_BEFORE
    return ref


def merge(research: Research | None, extra: list[Reference]) -> Research:
    """Add pinned references to a gathered set, dedupe, renumber chronologically."""
    refs = list(research.references) if research else []
    seen = {_key(r) for r in refs}
    for ref in extra:
        if ref and _key(ref) not in seen:
            refs.append(ref)
            seen.add(_key(ref))
    refs.sort(key=lambda r: (r.year or 9999))
    for i, ref in enumerate(refs, 1):
        ref.id = f"R{i}"
    return Research(queries=research.queries if research else [], references=refs)


_CITE_RE = re.compile(r"\bR\d+\b")


def validate_citations(cites: list[str], known: dict[str, Reference]) -> tuple[list[str], list[str]]:
    """Split a model's citation list into (valid ids, invented ids)."""
    good, bad = [], []
    for raw in cites:
        token = str(raw).strip()
        m = _CITE_RE.search(token.upper())
        key = m.group(0) if m else token.upper()
        (good if key in known else bad).append(key)
    # preserve order, drop duplicates
    return list(dict.fromkeys(good)), list(dict.fromkeys(bad))
