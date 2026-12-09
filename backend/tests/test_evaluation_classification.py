"""Issue #21 in the harness: the confusion table, and an abstention of the model
against a failure. A small kit and a reader that is wrong on purpose."""

import json
from pathlib import Path
from typing import Any

import httpx2 as httpx
import pytest

from app.docintel import evaluate as ev
from app.docintel.omni import OmniSettings
from app.models import Document, DocumentType, Extraction
from tests.test_evaluate import StubReader, doc, small_kit
from tests.test_evaluation_combine import run, save

Json = dict[str, Any]
# file -> (true type, type of `classify`, how `classify` ended)
CASES = {
    "a.pdf": ("repair_invoice", "repair_quote", "answer"),  # a look-alike error
    "b.pdf": ("medical_report", "medical_report", "answer"),
    "c.pdf": ("unknown", "unknown", "answer"),  # the model abstains: right
    "d.pdf": ("unknown", "receipt", "answer"),  # the nearest type: wrong
    "e.pdf": ("unknown", "unknown", "failed"),  # no answer: not an abstention
    "f.pdf": ("booking_confirmation", "unknown", "answer"),  # a false unknown
    "g.pdf": ("booking_confirmation", "unknown", "unreadable"),
}


def key(kind: str) -> Json:
    return {"document_type": kind, "fields": [], "line_items": []}


class Says(StubReader):
    """Says how each `classify` ended, as `OmniReader` does. Its `extract` asks the
    model again and gets an answer: that must not hide the failure of `classify`."""

    last_classify: str | None = None

    def classify(self, document: Document, data: bytes) -> str:
        self.last_classify = CASES[document.file][2]
        return super().classify(document, data)

    def extract(self, document: Document, data: bytes, workflow: str) -> Extraction:
        self.last_classify = "answer"
        kind = "receipt" if document.file == "e.pdf" else CASES[document.file][1]
        return Extraction.model_validate({"document_type": kind})


def says(reader: type[StubReader] = Says) -> StubReader:
    return reader({}, {file: said for file, (_, said, _) in CASES.items()})


@pytest.fixture
def kit_of_seven(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    keys = {file: key(true) for file, (true, _, _) in CASES.items()}
    small_kit(tmp_path / "data", monkeypatch, keys)
    out = tmp_path / "reports"
    out.mkdir()
    return out


def test_the_confusion_table_counts_each_document_once(kit_of_seven: Path) -> None:
    report = ev.evaluate(says)
    c = report["pooled"]["classification"]
    types = [t.value for t in DocumentType]
    assert list(c["table"]) == types
    assert all(list(row) == [*types, "no_answer"] for row in c["table"].values())
    found = {
        (true, said): n
        for true, row in c["table"].items()
        for said, n in row.items()
        if n
    }
    assert found == {
        ("repair_invoice", "repair_quote"): 1,
        ("medical_report", "medical_report"): 1,
        ("unknown", "unknown"): 1,
        ("unknown", "receipt"): 1,
        ("unknown", "no_answer"): 1,  # e.pdf: never in the column `unknown`
        ("booking_confirmation", "unknown"): 1,
        ("booking_confirmation", "no_answer"): 1,
    }
    assert c["outcomes"] is True and (c["failed"], c["unreadable"]) == (1, 1)
    assert (c["non_claim"], c["unknown_right"], c["unknown_recall"]) == (3, 1, 0.3333)
    assert (c["claim"], c["false_unknown"], c["false_unknown_rate"]) == (4, 1, 0.25)
    pairs = {"repair_invoice/repair_quote": 1, "medical_invoice/medical_report": 0}
    assert c["look_alike"] == pairs
    assert (c["types_compared"], c["type_disagreement"]) == (7, 1)  # e.pdf
    # a failure is not a right type, and the answer of `extract` does not hide it
    e = doc(report, "e.pdf")
    assert (e["classified"], e["classify_outcome"]) == ("unknown", "failed")
    assert e["classified_right"] is False and e["extracted_type"] == "receipt"
    assert report["pooled"]["documents"]["classified_right"] == 2  # b.pdf and c.pdf
    # the pass rate keeps its definition: no expected field, so d.pdf passes
    assert doc(report, "d.pdf")["passed"] is True


def test_the_summary_shows_the_table_and_the_numbers(kit_of_seven: Path) -> None:
    text = ev.summary_text(ev.evaluate(says))
    assert "| | repair_quote | medical_report | receipt | unknown | no_answer |" in text
    assert "| unknown | 0 | 0 | 1 | 1 | 1 |" in text
    assert "give `unknown`: 1 of 3; claim documents that give `unknown`: 1 of 4" in text
    assert "failed 1 of 7, unreadable 1 of 7" in text
    assert "give two types: 1 of 7" in text and "not available" not in text


def test_a_reader_that_does_not_say_how_classify_ended_gives_no_number_about_it(
    kit_of_seven: Path,
) -> None:
    """The fixture reader, or a reader of somebody else: an "unknown" can be a
    failure, so the harness gives no count of abstentions and no count of failures."""
    report = ev.evaluate(lambda: says(StubReader))
    c = report["pooled"]["classification"]
    assert c["outcomes"] is False
    for name in ("failed", "unreadable", "unknown_right", "unknown_recall"):
        assert c[name] is None, name
    assert c["false_unknown"] is None and c["false_unknown_rate"] is None
    assert c["table"]["unknown"]["unknown"] == 2  # what `classify` returned
    assert c["look_alike"]["repair_invoice/repair_quote"] == 1
    text = ev.summary_text(report)
    assert "not available" in text and "an `unknown` can be a failure" in text


def test_each_run_has_its_table_and_saved_reports_combine(kit_of_seven: Path) -> None:
    one, two = run(says, 1), run(says, 2)
    assert two["run_details"][1]["overall"]["classification"]["failed"] == 1
    assert two["pooled"]["classification"]["failed"] == 2
    files = [save(kit_of_seven, "1.json", one), save(kit_of_seven, "2.json", two)]
    c = ev.combine(files)["pooled"]["classification"]
    assert c["table"]["unknown"] == dict.fromkeys(c["table"]["unknown"], 0) | {
        "unknown": 3,
        "receipt": 3,
        "no_answer": 3,
    }
    assert (c["non_claim"], c["unknown_right"], c["unknown_recall"]) == (9, 3, 0.3333)


def test_a_report_from_before_issue_21_combines_and_never_shows_zero_failures(
    kit_of_seven: Path,
) -> None:
    old, new = run(says, 1), run(says, 1)
    del old["pooled"]["classification"]
    for detail in old["run_details"]:
        del detail["overall"]["classification"]
        for d in detail["documents"]:
            del d["classify_outcome"]
    files = [save(kit_of_seven, "old.json", old), save(kit_of_seven, "new.json", new)]
    combined = ev.combine(files)
    c = combined["pooled"]["classification"]
    assert c["outcomes"] is False and c["failed"] is None and c["unreadable"] is None
    assert c["unknown_recall"] is None and c["false_unknown_rate"] is None
    assert c["table"]["unknown"]["unknown"] == 3  # 2 of the old report, 1 of the new
    assert combined["run_details"][1]["overall"]["classification"]["failed"] == 1
    assert "not available" in ev.summary_text(combined)


def test_a_200_with_no_type_is_a_failure_of_the_omni_reader_in_the_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first answer is a 200 with no JSON. `extract` asks again and the model
    abstains. The document is no claim document, but its `classify` did not say so."""
    calls: list[int] = []

    def endpoint(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        said = (
            "no json" if len(calls) == 1 else json.dumps({"document_type": "unknown"})
        )
        return httpx.Response(200, json={"choices": [{"message": {"content": said}}]})

    small_kit(tmp_path, monkeypatch, {"a.pdf": key("unknown")})
    for name in ("NVIDIA_KEY", "VLM_BASE_URL", "VLM_MODEL"):
        monkeypatch.setenv(name, "https://vlm.test/v1")
    options = OmniSettings(classify_prompt="v2", combined=True)
    make, settings, meter = ev._omni(
        httpx.MockTransport(endpoint), lambda s: None, options
    )
    report = ev.evaluate(make, settings=settings, meter=meter)
    d = doc(report, "a.pdf")
    assert (d["classified"], d["classify_outcome"]) == ("unknown", "failed")
    assert d["classified_right"] is False and d["extracted_type"] == "unknown"
    assert report["http"]["by_status"] == {"200": 2}
    c = report["pooled"]["classification"]
    assert (c["failed"], c["unknown_right"], c["unknown_recall"]) == (1, 0, 0.0)
    # the two settings are named only when they are not the defaults (old reports)
    assert (settings["classify_prompt"], settings["combined"]) == ("v2", True)
    assert not {"classify_prompt", "combined"} & set(ev._omni()[1])
