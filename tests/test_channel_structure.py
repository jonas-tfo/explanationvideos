"""Structure, citation safety and description assembly."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pytest

from explainer.channel import Channel
from explainer.description import Chapter, build, normalise, timestamp
from explainer.research import Reference, Research, topic_terms, validate_citations, _relevant
from explainer.script import Script


def _research():
    return Research(queries=["q"], references=[
        Reference(id="R1", title="An Unstable Intermediate", authors=["Sydney Brenner", "Francois Jacob"],
                  year=1961, venue="Nature", doi="https://doi.org/10.1038/190576a0", citations=2000,
                  landmark=True),
        Reference(id="R2", title="mRNA vaccines", authors=["Norbert Pardi"], year=2018,
                  venue="Nat Rev", doi="https://doi.org/10.1038/x", citations=5000),
    ])


def _script_dict(cites):
    return {"title": "T", "thesis": "Th", "intro": {"narration": "hook", "visual": "v"},
            "sections": [{"id": "s1", "heading": "H1", "narration": "n1", "visual": "v1", "cites": cites}],
            "next_topics": ["CRISPR"]}


# --- citation safety: the thing that must never fail -----------------------

def test_invented_citations_are_dropped():
    s = Script.from_dict(_script_dict(["R1", "R9", "Smith 2020"]), Channel(), _research())
    assert s.sections[0].cites == ["R1"]
    assert set(s.dropped_citations) == {"R9", "SMITH 2020"}


def test_validate_citations_normalises_ids():
    known = _research().by_id()
    good, bad = validate_citations(["r2", "[R1]", "R42"], known)
    assert good == ["R2", "R1"] and bad == ["R42"]


def test_no_research_means_no_citations():
    s = Script.from_dict(_script_dict(["R1"]), Channel(), None)
    assert s.sections[0].cites == []


# --- relevance gate --------------------------------------------------------

def test_relevance_gate_keeps_tagged_classic_and_drops_offtopic():
    terms = topic_terms("how mRNA vaccines work")
    assert "mrna" in terms and "work" not in terms  # 'work' is a stopword
    brenner = Reference(id="", title="An Unstable Intermediate Carrying Information",
                        authors=[], year=1961, venue=None, doi=None,
                        tags=["RNA and protein synthesis mechanisms", "mRNA vaccines"])
    hpv = Reference(id="", title="Evidence Regarding Human Papillomavirus Testing",
                    authors=[], year=2012, venue=None, doi=None,
                    tags=["Cervical Cancer and HPV Research", "HPV testing"])
    assert _relevant(brenner, terms)      # title lacks 'mRNA'; keywords save it
    assert not _relevant(hpv, terms)


# --- structure -------------------------------------------------------------

def test_outro_comes_from_channel_not_the_model():
    ch = Channel(cta="Comment below. {topics} Thanks.")
    s = Script.from_dict(_script_dict([]), ch, None)
    assert "Comment below." in s.outro and "CRISPR" in s.outro


def test_outro_handles_no_suggested_topics():
    d = _script_dict([]); d["next_topics"] = []
    s = Script.from_dict(d, Channel(), None)
    assert s.outro and "{topics}" not in s.outro


def test_script_requires_sections():
    with pytest.raises(ValueError):
        Script.from_dict({"title": "x", "sections": []}, Channel(), None)


# --- youtube chapter rules -------------------------------------------------

def test_timestamp_formats():
    assert (timestamp(0), timestamp(75), timestamp(3725)) == ("0:00", "1:15", "1:02:05")


def test_first_chapter_is_forced_to_zero():
    out = normalise([Chapter(2.4, "Intro"), Chapter(30, "A"), Chapter(60, "B")], 90)
    assert out[0].start == 0.0


def test_short_chapters_are_merged_away():
    out = normalise([Chapter(0, "Intro"), Chapter(5, "Too soon"), Chapter(30, "A"), Chapter(60, "B")], 90)
    assert [c.label for c in out] == ["Intro", "A", "B"]


def test_too_few_chapters_yields_none():
    assert normalise([Chapter(0, "A"), Chapter(30, "B")], 60) == []


def test_trailing_stub_chapter_dropped():
    out = normalise([Chapter(0, "A"), Chapter(20, "B"), Chapter(40, "C"), Chapter(59, "stub")], 60)
    assert [c.label for c in out] == ["A", "B", "C"]


# --- description -----------------------------------------------------------

def test_description_has_chapters_refs_and_cta():
    r = _research()
    s = Script.from_dict(_script_dict(["R1"]), Channel(), r)
    body = build(s, s.references(r), Channel(), 
                 [Chapter(0, "Introduction"), Chapter(20, "H1"), Chapter(45, "What next?")], 70)
    assert "0:00 Introduction" in body
    assert "10.1038/190576a0" in body          # cited reference, with resolvable DOI
    assert "• " in body and "◦ " in body       # cited vs further reading
    assert "What should I explain next?" in body


def test_cited_reference_is_listed_first():
    r = _research()
    s = Script.from_dict(_script_dict(["R2"]), Channel(), r)
    assert s.references(r)[0].id == "R2"
