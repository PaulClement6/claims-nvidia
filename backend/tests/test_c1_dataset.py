"""C1, the classification set of issue #21 (`data/mock/c1`): twelve documents, their
answer keys and the manifest. Every test reads the committed files. The set is not
part of the kit (`demo.NOT_KIT`); the kit, N1 and MP1 have their own tests."""

import json
from pathlib import Path
from typing import Any

import pytest

from app import demo
from app.docintel import evaluate as ev
from app.docintel import omni
from app.docintel.fixture import FixtureReader
from tests.reader_contract import MOCK
from tests.test_n1_generator import gen

C1 = MOCK / "c1"
TYPES = {
    "c01-repair-invoice": "repair_invoice",
    "c02-repair-quote": "repair_quote",
    "c03-repair-invoice-no-title": "repair_invoice",
    "c04-repair-cost-estimate": "repair_quote",
    "c05-medical-invoice": "medical_invoice",
    "c06-medical-report": "medical_report",
    "c07-medical-invoice-diagnosis": "medical_invoice",
    "c08-medical-report-cost": "medical_report",
    "c09-menu": "unknown",
    "c10-letter": "unknown",
    "c11-price-list": "unknown",
    "c12-notice": "unknown",
}
PAIRS = [("c01", "c02"), ("c03", "c04"), ("c05", "c06"), ("c07", "c08")]


def key(stem: str) -> dict[str, Any]:
    found: dict[str, Any] = json.loads((C1 / f"{stem}.expected.json").read_text())
    return found


def page(stem: str) -> omni.Page:
    [only] = omni.pages((C1 / f"{stem}.pdf").read_bytes())  # one page each
    return only


def test_the_folder_holds_the_twelve_documents_their_keys_and_the_manifest() -> None:
    names = sorted(p.name for p in C1.iterdir())
    expected = [f"{s}.{e}" for s in TYPES for e in ("expected.json", "pdf")]
    assert names == sorted([*expected, "manifest.json"])
    manifest = json.loads((C1 / "manifest.json").read_text())
    assert (manifest["set"], manifest["issue"]) == ("c1", 21)
    assert "development set" in manifest["purpose"]
    listed = {d["file"]: (d["document_type"], d["kind"]) for d in manifest["documents"]}
    assert listed == {f"{s}.pdf": (t, "text") for s, t in TYPES.items()}


@pytest.mark.parametrize("stem", TYPES)
def test_each_answer_key_is_valid_and_its_evidence_is_on_the_page(stem: str) -> None:
    found = key(stem)
    ev._check_key(found)  # the rules of the harness for an answer key
    assert found["document_type"] == TYPES[stem]
    text = page(stem).text
    assert text.strip()  # a text PDF
    if TYPES[stem] == "unknown":  # no claim document: nothing to read
        assert found["fields"] == [] and found["line_items"] == []
        return
    assert len(found["fields"]) >= 4
    for f in found["fields"]:
        assert f["page"] == 1 and omni._shown(f["snippet"], text), f["name"]
        assert omni._holds(f["snippet"], f["value"]), f["name"]
    has_lines = TYPES[stem] != "medical_report"
    assert bool(found["line_items"]) == has_lines
    assert all(omni._on_page(line, text) for line in found["line_items"])


@pytest.mark.parametrize(("one", "other"), PAIRS)
def test_two_look_alike_documents_have_one_layout_and_two_types(
    one: str, other: str
) -> None:
    """The same sender, the same person and most of the words: the type is not in
    the layout."""
    a, b = (next(s for s in TYPES if s.startswith(p)) for p in (one, other))
    assert TYPES[a] != TYPES[b]
    lines_a, lines_b = (set(page(s).text.splitlines()) for s in (a, b))
    assert len(lines_a & lines_b) >= 8
    assert page(a).size == page(b).size


def test_the_generator_gives_the_committed_bytes_on_every_run(tmp_path: Path) -> None:
    gen.generate_c1(tmp_path / "a")
    gen.generate_c1(tmp_path / "b")
    for path in sorted(C1.iterdir()):
        made = (tmp_path / "a" / path.name).read_bytes()
        assert made == (tmp_path / "b" / path.name).read_bytes() == path.read_bytes()
        assert b"\r" not in made or path.suffix == ".pdf", path.name
    assert len(list((tmp_path / "a").iterdir())) == 25


def test_c1_is_a_set_of_the_harness_and_not_of_the_kit() -> None:
    assert "c1" in demo.NOT_KIT and "c1" in ev.SETS
    assert len(demo._kit()) == 35 and len(ev.kit()) == 35
    docs = ev.kit("c1")
    assert [d.id for d in docs] == [f"c1/{s}.pdf" for s in TYPES]
    assert all(d.key is not None and d.kind == "clean" for d in docs)
    report = ev.evaluate(FixtureReader, document_set="c1")
    assert report["kit"]["set"] == "c1" and report["complete"] is True
    assert report["pooled"]["documents"]["classified_right"] == 12
    c = report["pooled"]["classification"]
    assert (c["non_claim"], c["claim"]) == (4, 8)
    assert c["table"]["unknown"]["unknown"] == 4 and sum(c["look_alike"].values()) == 0
    assert ev.report_paths(report, Path("x"))[1] == Path("x/latest-c1.json")
