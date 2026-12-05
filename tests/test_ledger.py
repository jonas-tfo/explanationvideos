"""Ledger: duplicate detection and persistence."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from explainer.ledger import Episode, Ledger


def _led(tmp_path):
    led = Ledger.load(tmp_path / "ledger.json")
    led.record(slug="how-mrna-vaccines-work", topic="how mRNA vaccines work",
               title="How mRNA Vaccines Work", sections=["A", "B"],
               references=["10.1038/x"], duration=108.0, video="v.mp4", run_dir="r")
    return led


def test_roundtrip(tmp_path):
    led = _led(tmp_path)
    again = Ledger.load(tmp_path / "ledger.json")
    assert [e.title for e in again.episodes] == ["How mRNA Vaccines Work"]
    assert again.episodes[0].references == ["10.1038/x"]


def test_same_topic_is_flagged(tmp_path):
    hits = _led(tmp_path).similar("how mRNA vaccines work")
    assert hits and hits[0][0] == 1.0


def test_unrelated_topic_is_not_flagged(tmp_path):
    assert _led(tmp_path).similar("how CRISPR base editing works") == []


def test_rerun_replaces_rather_than_duplicates(tmp_path):
    led = _led(tmp_path)
    led.record(slug="how-mrna-vaccines-work", topic="how mRNA vaccines work",
               title="How mRNA Vaccines Work v2", sections=[], references=[],
               duration=90.0, video="v2.mp4", run_dir="r2")
    assert len(led.episodes) == 1 and led.episodes[0].title.endswith("v2")


def test_covered_block_lists_titles(tmp_path):
    block = _led(tmp_path).covered_block()
    assert "How mRNA Vaccines Work" in block and "Do not re-explain" in block


def test_empty_ledger_is_silent(tmp_path):
    led = Ledger.load(tmp_path / "nope.json")
    assert led.episodes == [] and led.covered_block() == ""
    assert led.similar("anything") == []


def test_corrupt_ledger_does_not_crash(tmp_path):
    p = tmp_path / "ledger.json"; p.write_text("{not json")
    assert Ledger.load(p).episodes == []
