"""Issue #21 with a stubbed HTTP client: the classify prompt `v2`, how `classify`
ended, and the combined call (the type and page 1 in one request). No key, no network.
The checks of a field (snippet, label, lines) have their tests in `test_omni_reader`:
here, only that the combined call goes through them.
"""

import hashlib
import json
import threading
from typing import Any

import httpx2 as httpx
import pytest

from app.docintel import omni
from app.docintel.omni import UNVERIFIED, VERIFIED, OmniReader, OmniSettings
from app.docintel.schemas import SCHEMAS
from app.fraud.routing import LOW_CONFIDENCE
from app.models import Document, DocumentType
from tests.reader_contract import MOCK
from tests.test_omni_reader import (
    ALL_FOUR,
    ANSWER,
    BOOKING,
    CANCELLATION,
    URL,
    Stub,
    answer_from,
    doc,
    image_of,
    names,
    nothing_on,
    two_pages,
)

INVOICE = MOCK / "claim-2-property" / "repair-invoice.pdf"
CUT = '{"document_type": "booking_confirmation", "values": {"booking_refer'
WAIT = 5.0  # seconds: a guard against a test that hangs, never a way to order steps


@pytest.fixture(autouse=True)
def env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NVIDIA_KEY", "test-key-value")
    monkeypatch.setenv("VLM_BASE_URL", URL)
    monkeypatch.setenv("VLM_MODEL", "omni-test")


def reader(stub: Stub, **settings: Any) -> OmniReader:
    client = httpx.Client(transport=httpx.MockTransport(stub.handle))
    return OmniReader(
        client=client, sleep=stub.waits.append, settings=OmniSettings(**settings)
    )


def both(path: Any = BOOKING, **values: Any) -> dict[str, Any]:
    """The perfect combined answer for a mock document: its type and its page."""
    key = json.loads(path.with_suffix(".expected.json").read_text())
    return {"document_type": key["document_type"]} | answer_from(path, **values)


def text(request: dict[str, Any]) -> str:
    part: str = request["messages"][0]["content"][0]["text"]
    return part


# ---------------------------------------------------------------- classify


def test_the_default_classify_request_is_the_request_of_issue_18() -> None:
    stub = Stub(ANSWER)
    reader(stub).classify(doc(), BOOKING.read_bytes())
    assert text(stub.requests[0]) == omni.CLASSIFY
    assert omni.CLASSIFY == omni.QUESTION + omni.ONE_TYPE + omni.KINDS["v1"]
    assert (omni.ISSUE_18.classify_prompt, omni.ISSUE_18.combined) == ("v1", False)


def test_the_classify_prompt_v2_says_what_each_type_is_and_when_to_abstain() -> None:
    assert set(omni.TYPES) == {t.value for t in DocumentType} - {"unknown"}
    stub = Stub(ANSWER)
    kind = reader(stub, classify_prompt="v2").classify(doc(), BOOKING.read_bytes())
    sent = text(stub.requests[0])
    assert kind == "booking_confirmation" and sent != omni.CLASSIFY
    assert all(f"- {name}: {what}." in sent for name, what in omni.TYPES.items())
    assert "- unknown:" in sent and "never the nearest type" in sent
    form = stub.requests[0]["response_format"]["json_schema"]["schema"]
    assert form == omni.CLASSIFY_SCHEMA  # the same answer form as v1
    v1, v2 = OmniSettings(), OmniSettings(classify_prompt="v2")
    assert omni.config_id(v1) != omni.config_id(v2)
    assert omni.prompt_sha256("v1") != omni.prompt_sha256("v1", classify_prompt="v2")


@pytest.mark.parametrize(
    ("replies", "kind", "ended"),
    [
        ([ANSWER], "booking_confirmation", "answer"),
        ([{"document_type": "unknown"}], "unknown", "answer"),  # the model abstains
        ([500, 500, 500], "unknown", "failed"),
        (["not json"], "unknown", "failed"),  # a 200 that is no classification
        ([{"document_type": "menu"}], "unknown", "failed"),
    ],
)
def test_classify_says_how_it_ended(replies: list[Any], kind: str, ended: str) -> None:
    """An "unknown" of the model and an "unknown" after a failure are not the same."""
    r = reader(Stub(*replies))
    assert r.last_classify is None
    assert r.classify(doc(), BOOKING.read_bytes()) == kind
    assert r.last_classify == ended


@pytest.mark.parametrize("combined", [False, True])
def test_an_answer_that_names_a_key_twice_is_a_failure(combined: bool) -> None:
    """Python keeps the last of two keys with no warning: which type is it? The rule
    of `_blocks` (#126). A key twice inside `snippets` (seen live) is still read."""
    twice = '{"document_type": "receipt", "document_type": "booking_confirmation"}'
    r = reader(Stub(twice), combined=combined)
    assert r.classify(doc(), BOOKING.read_bytes()) == "unknown"
    assert r.last_classify == "failed" and r._types == {} and not r._first
    inner = '"snippets": {"total": "x", "total": "y", '
    r = reader(Stub(json.dumps(both()).replace('"snippets": {', inner)), combined=True)
    assert names(r.extract(doc(), BOOKING.read_bytes(), "travel")) == ALL_FOUR


def test_classify_says_unreadable_with_no_request_and_answer_from_the_cache() -> None:
    stub = Stub(ANSWER)
    r = reader(stub)
    assert r.classify(doc(), b"not a document") == "unknown"
    assert r.last_classify == "unreadable" and stub.requests == []
    r.classify(doc(), BOOKING.read_bytes())
    r.classify(doc(), b"not a document")
    assert r.classify(doc(), BOOKING.read_bytes()) == "booking_confirmation"
    assert r.last_classify == "answer" and len(stub.requests) == 1


# ---------------------------------------------------------------- the combined call


@pytest.mark.parametrize(
    "bad",
    [
        {"combined": True, "prompt": "described"},
        {"combined": True, "scope": "document"},
        {"classify_prompt": "v3"},
    ],
)
def test_bad_settings_of_issue_21_are_refused(bad: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="combined|classify_prompt"):
        OmniSettings(**bad)
    with pytest.raises(TypeError):
        OmniSettings(combined="on")  # type: ignore[arg-type]


def test_the_combined_schema_has_one_alternative_per_type_made_from_the_schemas() -> (
    None
):
    form = omni.combined_schema()
    options = {o["properties"]["document_type"]["enum"][0]: o for o in form["anyOf"]}
    assert list(options) == [t.value for t in DocumentType]
    for kind, option in options.items():
        assert next(iter(option["properties"])) == "document_type"  # the type first
        assert option["additionalProperties"] is False
        if kind in ("unknown", "damage_photo"):  # nothing to read
            assert list(option["properties"]) == ["document_type"]
            continue
        page = omni.answer_schema(SCHEMAS[DocumentType(kind)])
        assert option["properties"]["values"] == page["properties"]["values"]
        assert option["required"] == ["document_type", "values", "snippets"]
    refs = {r.split("/")[-1] for r in json.dumps(form).split('"') if "#/$defs/" in r}
    assert refs == set(form["$defs"]) == {"LineItem", "CancellationLine"}


def test_the_combined_prompt_holds_the_types_the_rules_of_v1_and_every_schema() -> None:
    sent = omni.combined_prompt("v2", 3)
    assert omni.KINDS["v2"] in sent and "page 1 of 3" in sent
    assert omni.RULES in sent and len(omni.RULES.splitlines()) == 3
    assert all(line in omni.EXTRACT for line in omni.RULES.splitlines())
    for kind, schema in SCHEMAS.items():
        shown = f"{kind.value}: " + json.dumps(omni.values_schema(schema))
        assert (shown in sent) == (kind is not DocumentType.damage_photo)
    assert omni.KINDS["v1"] in omni.combined_prompt("v1", 1)
    ids = {omni.config_id(OmniSettings(combined=c)) for c in (False, True)}
    assert len(ids) == 2


@pytest.mark.parametrize("classify_first", [True, False])
def test_one_request_gives_the_type_and_the_fields_of_a_one_page_document(
    classify_first: bool,
) -> None:
    """`extract` works alone too: it makes the combined call when `classify` did not."""
    stub = Stub(both())
    r = reader(stub, combined=True, classify_prompt="v2")
    data = BOOKING.read_bytes()
    if classify_first:
        assert r.classify(doc(), data) == "booking_confirmation"
    out = r.extract(doc(), data, "travel")
    assert out.document_type == "booking_confirmation" and names(out) == ALL_FOUR
    assert {f.confidence for f in out.fields} == {VERIFIED}
    assert {(f.source.document_id, f.source.page) for f in out.fields} == {
        ("D-omni", 1)
    }
    assert [i["amount"] for i in out.line_items] == [840.0, 900.0, 100.0]
    [request] = stub.requests  # no second request for page 1
    assert text(request) == omni.combined_prompt("v2", 1)
    assert request["response_format"]["json_schema"]["schema"] == omni.combined_schema()
    assert r._first == {}  # the answer was used once and is not kept


def test_the_pages_after_page_1_are_read_with_a_page_call_of_the_type() -> None:
    second = nothing_on(DocumentType.booking_confirmation)
    second["values"]["traveller_name"] = "Anna Keller"
    second["snippets"]["traveller_name"] = "Anna Keller"
    stub = Stub(both(traveller_name=None), second)
    out = reader(stub, combined=True).extract(doc(2), two_pages(), "travel")
    pages_of = {f.name: f.source.page for f in out.fields}
    assert pages_of == {
        "booking_reference": 1,
        "departure_date": 1,
        "trip_price": 1,
        "traveller_name": 2,
    }
    assert len(stub.requests) == 2  # the combined call, then page 2
    assert "page 1 of 2" in text(stub.requests[0])
    # one image per request: page 1 only in the combined call, then page 2
    assert image_of(stub.requests[0]) != image_of(stub.requests[1])
    kind = DocumentType.booking_confirmation
    schema = omni.values_schema(SCHEMAS[kind])
    assert text(stub.requests[1]) == omni.page_prompt("v1", kind.value, 2, 2, schema)


def test_a_later_page_that_fails_sends_every_field_to_a_person() -> None:
    stub = Stub(both(), 500, 500, 500)
    out = reader(stub, combined=True).extract(doc(2), two_pages(), "travel")
    assert names(out) == ALL_FOUR and out.line_items == []
    assert all(f.confidence < LOW_CONFIDENCE for f in out.fields)
    assert len(stub.requests) == 4  # no new request for page 1


def test_a_field_of_another_schema_is_never_stored() -> None:
    """The endpoint is not proven to enforce the schema: `_read` drops the keys."""
    answer = both()
    answer["values"] |= {"invoice_number": "RE-1", "total": 1840.0}
    answer["snippets"] |= {"invoice_number": "WPR-482913", "total": "CHF 1,840.00"}
    out = reader(Stub(answer), combined=True).extract(doc(), BOOKING.read_bytes(), "x")
    assert names(out) == ALL_FOUR

    wrong_type = both() | {"document_type": "repair_invoice"}  # values of a booking
    out = reader(Stub(wrong_type), combined=True).extract(
        doc(), BOOKING.read_bytes(), "x"
    )
    assert out.document_type == "repair_invoice" and out.fields == []


def test_the_label_check_of_issue_125_reads_the_combined_answer_too() -> None:
    answer = both(booking_reference="K-30418")  # the customer number of the page
    answer["snippets"]["booking_reference"] = "K-30418"
    out = reader(Stub(answer), combined=True).extract(doc(), BOOKING.read_bytes(), "x")
    by_name = {f.name: f.confidence for f in out.fields}
    assert by_name.pop("booking_reference") == UNVERIFIED
    assert set(by_name.values()) == {VERIFIED}


def test_the_same_bytes_under_two_document_ids_give_each_its_own_source() -> None:
    """The kept answer holds no document id, and it is used once: the second
    `extract` reads page 1 with a page call, as the separate calls do."""
    stub = Stub(both(), answer_from(BOOKING))
    r = reader(stub, combined=True)
    data = BOOKING.read_bytes()
    first = r.extract(Document(id="D-1", file="a.pdf"), data, "travel")
    second = r.extract(Document(id="D-2", file="b.pdf"), data, "travel")
    assert {f.source.document_id for f in first.fields} == {"D-1"}
    assert {f.source.document_id for f in second.fields} == {"D-2"}
    assert names(first) == names(second) == ALL_FOUR
    assert len(stub.requests) == 2 and "page 1 of 1 of a" in text(stub.requests[1])


def test_the_oldest_answer_that_waits_is_dropped_and_its_page_is_asked_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(omni, "MAX_FIRST", 2)
    files = (BOOKING, CANCELLATION, INVOICE)
    stub = Stub(*(both(p) for p in files), answer_from(BOOKING))
    r = reader(stub, combined=True)
    for path in files:
        r.classify(doc(), path.read_bytes())
    assert len(r._first) == 2 and len(r._types) == 3  # the type is still known
    out = r.extract(doc(), BOOKING.read_bytes(), "travel")  # the oldest: a page call
    assert names(out) == ALL_FOUR and len(stub.requests) == 4
    assert r.extract(doc(), INVOICE.read_bytes(), "property").fields
    assert len(stub.requests) == 4 and len(r._first) == 1


@pytest.mark.parametrize("bad", [CUT, "no json", {"document_type": ["receipt"]}, 400])
def test_a_combined_answer_with_no_type_is_a_failure_and_extract_asks_once_more(
    bad: Any,
) -> None:
    """A cut answer loses the type too. Nothing is repaired; no page call follows."""
    stub = Stub(bad, both())
    r = reader(stub, combined=True)
    assert r.classify(doc(), BOOKING.read_bytes()) == "unknown"
    assert r.last_classify == "failed" and r._first == {}
    assert names(r.extract(doc(), BOOKING.read_bytes(), "travel")) == ALL_FOUR
    assert len(stub.requests) == 2

    stub = Stub(bad, bad)  # the second failure is final: an unknown type, no field
    r = reader(stub, combined=True)
    r.classify(doc(), BOOKING.read_bytes())
    out = r.extract(doc(), BOOKING.read_bytes(), "travel")
    assert out.document_type == "unknown" and out.fields == []
    assert len(stub.requests) == 2


def test_a_type_with_values_that_cannot_be_read_gives_the_type_and_no_field() -> None:
    stub = Stub({"document_type": "booking_confirmation", "values": "x"})
    out = reader(stub, combined=True).extract(doc(), BOOKING.read_bytes(), "travel")
    assert out.document_type == "booking_confirmation" and out.fields == []
    assert len(stub.requests) == 1  # page 1 is not asked again


@pytest.mark.parametrize("kind", ["unknown", "damage_photo"])
def test_a_combined_answer_with_nothing_to_read_gives_no_field(kind: str) -> None:
    stub = Stub({"document_type": kind, "values": {"total": 9.0}, "snippets": {}})
    r = reader(stub, combined=True)
    out = r.extract(doc(), BOOKING.read_bytes(), "travel")
    assert out.document_type == kind and out.fields == [] and out.line_items == []
    assert len(stub.requests) == 1 and r._first == {} and r.last_classify == "answer"


class Gate(dict[str, str]):
    """The type cache of a reader with a stop for a test: the thread that writes the
    type `held` waits just after its write, until the test lets it go."""

    def __init__(self, held: str) -> None:
        super().__init__()
        self.held, self.wrote, self.go = held, threading.Event(), threading.Event()

    def __setitem__(self, key: str, value: str) -> None:
        super().__setitem__(key, value)
        if value == self.held:
            self.wrote.set()
            assert self.go.wait(WAIT)


def test_two_threads_with_two_types_for_the_same_bytes_never_mix_answers() -> None:
    """Finding F1. Two uploads of the same bytes are classified at the same time,
    and the model gives two types. Thread `one` writes its type (repair_invoice);
    thread `two` then writes its type (repair_quote) and its answer; thread `one`
    then writes its answer. The reader holds the type of `two` and the answer of
    `one`. Before the correction, `extract` stored `total` and `repair_company` of
    the invoice answer at 0.9 under the type repair_quote. Events order every step:
    no sleep, no chance. `two` starts when `one` waits for its answer, because the
    PDF renderer must not run in two threads at the same time."""
    data = INVOICE.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    as_quote = nothing_on(
        DocumentType.repair_quote
    )  # what a page call as a quote reads
    as_quote["values"]["customer_name"] = "Marco Bianchi"
    as_quote["snippets"]["customer_name"] = "Marco Bianchi"
    asked = {name: threading.Event() for name in ("one", "two")}
    gate = Gate("repair_invoice")
    sent: list[dict[str, Any]] = []

    def endpoint(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        said: dict[str, Any] = as_quote  # the main thread: a page call of `extract`
        thread = threading.current_thread().name
        if thread == "one":  # answered when `two` asked too: both passed the cache
            asked["one"].set()
            assert asked["two"].wait(WAIT)
            said = both(INVOICE)
        if thread == "two":  # answered when `one` wrote its type
            asked["two"].set()
            assert gate.wrote.wait(WAIT)
            said = {"document_type": "repair_quote"} | as_quote
        content = json.dumps(said)
        return httpx.Response(
            200, json={"choices": [{"message": {"content": content}}]}
        )

    client = httpx.Client(transport=httpx.MockTransport(endpoint))
    r = OmniReader(client=client, settings=OmniSettings(combined=True))
    r._types = gate
    kinds: dict[str, str] = {}

    def classify() -> None:
        kinds[threading.current_thread().name] = r.classify(doc(), data)

    one, two = (threading.Thread(target=classify, name=n) for n in ("one", "two"))
    one.start()
    assert asked["one"].wait(WAIT)
    two.start()
    two.join(WAIT)  # `two` wrote its type and its answer
    gate.go.set()
    one.join(WAIT)  # `one` wrote its answer last
    assert kinds == {"one": "repair_invoice", "two": "repair_quote"}
    assert r._types[digest] == "repair_quote"  # the state of the defect
    assert r._first[digest]["document_type"] == "repair_invoice"

    for own in ("D-1", "D-2"):
        out = r.extract(Document(id=own, file="x.pdf"), data, "property")
        assert out.document_type == "repair_quote"
        assert names(out) == {"customer_name"}  # no field of the invoice answer
        assert {(f.source.document_id, f.source.page) for f in out.fields} == {(own, 1)}
    # the cost of the safe side: each `extract` reads page 1 with a page call
    assert len(sent) == 4 and r._first == {}
    assert all("page 1 of 1 of a repair_quote" in text(request) for request in sent[2:])
