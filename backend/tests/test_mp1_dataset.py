"""The MP1 set (issue #126): eight mock documents of two or three pages, to compare one
model call per page with one call per document.

It lives in `data/mock/mp1/`, flat, with an answer key per document and a manifest. It
is not part of the kit (`demo.NOT_KIT`). Every test reads the committed files. The
checks are functions that return a list of problems (`problems`, `scan_problems`): the
same function serves the positive tests (no problem) and the negative tests (the
problem is named), so a check that cannot fail would be seen.

The generator and the source text of the scans: `test_mp1_generator.py`. The set
through the reader, in both scopes: `test_mp1_reader.py`.
"""

import functools
import importlib
import json
import logging
import re
import sys
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageChops
from pypdf import PdfReader

from app import demo
from app.docintel import evaluate, labels, omni
from tests.reader_contract import MOCK

ROOT = MOCK.parents[1]
MP1 = MOCK / "mp1"
NEW_SETS = frozenset({"n1", "mp1", "c1"})  # folders of data/mock that are not the kit
STEMS = [
    "mp1-01-repair-invoice-carried-forward",
    "mp1-02-medical-invoice-continued",
    "mp1-03-cancellation-confirmation-scan",
    "mp1-04-repair-quote-terms",
    "mp1-05-repair-invoice-service-rows",
    "mp1-06-medical-report-scan",
    "mp1-07-booking-confirmation-no-price",
    "mp1-08-police-report-two-dates",
]
S01, S02, S03, S04, S05, S06, S07, S08 = STEMS
SCAN_STEMS = [S03, S06]
TEXT_STEMS = [s for s in STEMS if s not in SCAN_STEMS]
# What the set holds, counted from the answer keys (the issue asks for 8 documents of
# 2 or 3 pages, 6 with a text layer and 2 scans)
EXPECTED_COUNTS = {
    "documents": 8,
    "pages": 19,
    "text_documents": 6,
    "scan_documents": 2,
    "text_pages": 14,
    "scan_pages": 5,
    "fields_scored": 35,
    "fields_present": 33,
    "fields_absent": 2,
    "fields_repeated": 12,
    "line_items": 39,
    "line_items_text": 35,
    "line_items_scan": 4,
}


# ================================================================== the checks


def flat(text: str) -> str:
    """No white space: pypdf may join or split the strings of one line."""
    return "".join(text.split())


def has(text: str, part: str) -> bool:
    return flat(part) in flat(text)


def page_texts(pdf: Path) -> list[str]:
    """The text layer of each page, as the reader sees it."""
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    return [p.extract_text() or "" for p in PdfReader(pdf).pages]


def typed(name: str, value: Any) -> Any:
    """The value as the reader gives it to the label check: a date is a date."""
    if labels.SAFEGUARDED.get(name) == "date" and isinstance(value, str):
        return date.fromisoformat(value)
    return value


def field_problems(kind: str, f: dict[str, Any], texts: list[str]) -> list[str]:
    name, value = f["name"], f["value"]
    if value is None:
        extra = {"snippet", "accepted_pages", "page_snippets"} & set(f)
        return [f"{name}: an absent field has {sorted(extra)}"] if extra else []
    out: list[str] = []
    pages = f.get("accepted_pages") or [f["page"]]
    evidence = f.get("page_snippets") or {str(f["page"]): f["snippet"]}
    if evidence.get(str(f["page"])) != f["snippet"]:
        out.append(f"{name}: the evidence of the key page is not the snippet")
    for p in pages:
        text = evidence.get(str(p))
        if not 1 <= p <= len(texts) or text is None:
            out.append(f"{name}: page {p} does not exist or has no evidence")
            continue
        page = texts[p - 1]
        if not omni._shown(text, page):
            out.append(f"{name}: evidence {text!r} is not shown on page {p}")
        elif not omni._holds(text, value):
            out.append(f"{name}: evidence {text!r} does not hold the value")
        elif not labels.verified(kind, name, typed(name, value), text, page):
            out.append(f"{name}: the label check does not verify {text!r} on page {p}")
    printing = [n for n, t in enumerate(texts, 1) if omni._holds(t, value)]
    if printing and printing[0] != f["page"]:
        out.append(
            f"{name}: the first page that prints the value is {printing[0]}, "
            f"the key says {f['page']}"
        )
    if set(printing) != set(pages):
        out.append(
            f"{name}: the value is printed on pages {printing}, "
            f"the key accepts {sorted(pages)}"
        )
    return out


def line_problems(key: dict[str, Any], texts: list[str]) -> list[str]:
    lines, pages = key["line_items"], key["line_pages"]
    if len(pages) != len(lines):
        return [f"line_pages: {len(pages)} entries for {len(lines)} lines"]
    out: list[str] = []
    if pages != sorted(pages):
        out.append("line_pages is not in page order")
    last: dict[int, int] = {}
    for i, (line, p) in enumerate(zip(lines, pages, strict=True), 1):
        if not 1 <= p <= len(texts):
            out.append(f"line {i}: page {p} does not exist")
            continue
        if not omni._on_page(line, texts[p - 1]):
            out.append(f"line {i}: not on the text of page {p}")
            continue
        description = flat(line["description"])
        out += [
            f"line {i}: its description is also on page {q}"
            for q, t in enumerate(texts, 1)
            if q != p and description in flat(t)
        ]
        position = flat(texts[p - 1]).find(description)
        if position < last.get(p, -1):
            out.append(f"line {i}: not in the order of the lines of page {p}")
        last[p] = position
    return out


def arithmetic_problems(key: dict[str, Any]) -> list[str]:
    out: list[str] = []
    total = Decimal(0)
    for i, line in enumerate(key["line_items"], 1):
        amount = Decimal(str(line["amount"]))
        if "quantity" in line:
            product = Decimal(str(line["quantity"])) * Decimal(str(line["unit_price"]))
            if product != amount:
                out.append(f"line {i}: quantity times unit price is {product}")
        total += amount
    by_name = {f["name"]: f["value"] for f in key["fields"]}
    target = by_name.get("total", by_name.get("refund_received"))
    if key["line_items"] and target is not None and total != Decimal(str(target)):
        out.append(f"sum: the lines add up to {total}, the document gives {target}")
    return out


def problems(pdf: Path, key: dict[str, Any]) -> list[str]:
    """What is wrong when this key is held against a PDF with a text layer."""
    texts = page_texts(pdf)
    out: list[str] = []
    if len(texts) != key["pages"]:
        out.append(f"page count: {len(texts)} in the file, {key['pages']} in the key")
    out += [f"page {n}: no text layer" for n, t in enumerate(texts, 1) if not t.strip()]
    for f in key["fields"]:
        out += field_problems(key["document_type"], f, texts)
    return out + line_problems(key, texts) + arithmetic_problems(key)


def scan_problems(pdf: Path, key: dict[str, Any]) -> list[str]:
    """What is wrong when this PDF is held against the key of a scan."""
    reader = PdfReader(pdf)
    out: list[str] = []
    if len(reader.pages) != key["pages"]:
        out.append(f"page count: {len(reader.pages)} in the file, {key['pages']}")
    for n, page in enumerate(reader.pages, 1):
        if (page.extract_text() or "").strip():
            out.append(f"page {n}: has a text layer")
        if len(page.images) != 1:
            out.append(f"page {n}: {len(page.images)} images, one expected")
        else:
            image = page.images[0].image
            assert image is not None
            if not is_grey(image):
                out.append(f"page {n}: the image is not grey")
            if not 1.40 < image.height / image.width < 1.43:
                out.append(f"page {n}: the image is not A4")
    if b"Exif" in pdf.read_bytes():
        out.append("Exif data in the file")
    return out


def is_grey(image: Image.Image) -> bool:
    """One grey level, or three equal channels."""
    if image.mode == "L":
        return True
    red, green, blue = image.convert("RGB").split()
    return not (
        ImageChops.difference(red, green).getbbox()
        or ImageChops.difference(green, blue).getbbox()
    )


# ===================================================== the files of the set
def key_of(stem: str) -> dict[str, Any]:
    key: dict[str, Any] = json.loads((MP1 / f"{stem}.expected.json").read_text("utf-8"))
    return key


def manifest() -> dict[str, Any]:
    data: dict[str, Any] = json.loads((MP1 / "manifest.json").read_text("utf-8"))
    return data


def counts_of(keys: dict[str, dict[str, Any]], kinds: dict[str, str]) -> dict[str, int]:
    """Every count of the set, computed from keys (a mapping stem -> key) and the
    kind of each stem."""
    fields = [f for k in keys.values() for f in k["fields"]]
    lines = {s: len(k["line_items"]) for s, k in keys.items()}
    return {
        "documents": len(keys),
        "pages": sum(k["pages"] for k in keys.values()),
        "text_documents": sum(v == "text" for v in kinds.values()),
        "scan_documents": sum(v == "scan" for v in kinds.values()),
        "text_pages": sum(k["pages"] for s, k in keys.items() if kinds[s] == "text"),
        "scan_pages": sum(k["pages"] for s, k in keys.items() if kinds[s] == "scan"),
        "fields_scored": len(fields),
        "fields_present": sum(f["value"] is not None for f in fields),
        "fields_absent": sum(f["value"] is None for f in fields),
        "fields_repeated": sum(
            f["value"] is not None and len(f.get("accepted_pages", [])) > 1
            for f in fields
        ),
        "line_items": sum(lines.values()),
        "line_items_text": sum(n for s, n in lines.items() if kinds[s] == "text"),
        "line_items_scan": sum(n for s, n in lines.items() if kinds[s] == "scan"),
    }


@functools.cache
def mp1_module() -> Any:
    """The generator of the set (loaded when a test asks for it)."""
    scripts = str(ROOT / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    return importlib.import_module("mockdocs.mp1")


@pytest.fixture(scope="module")
def printed(tmp_path_factory: pytest.TempPathFactory) -> dict[str, list[list[str]]]:
    """What the generator prints on each page of each document (a fresh run)."""
    made: dict[str, list[list[str]]] = mp1_module().build(
        tmp_path_factory.mktemp("mp1-printed")
    )
    return made


# ================================================================ the contents


def kinds() -> dict[str, str]:
    return {d["file"].removesuffix(".pdf"): d["kind"] for d in manifest()["documents"]}


def test_the_folder_holds_the_eight_documents_their_keys_and_the_manifest_only() -> (
    None
):
    names = sorted(p.name for p in MP1.iterdir())
    assert names == sorted(
        [f"{s}.pdf" for s in STEMS]
        + [f"{s}.expected.json" for s in STEMS]
        + ["manifest.json"]
    )


def test_the_counts_of_the_keys_are_those_of_the_set_and_of_the_manifest() -> None:
    keys = {s: key_of(s) for s in STEMS}
    assert counts_of(keys, kinds()) == EXPECTED_COUNTS == manifest()["counts"]
    assert [s for s in STEMS if kinds()[s] == "scan"] == SCAN_STEMS
    assert [key_of(s)["pages"] for s in STEMS] == [3, 2, 3, 3, 2, 2, 2, 2]
    assert [len(PdfReader(MP1 / f"{s}.pdf").pages) for s in STEMS] == [
        key_of(s)["pages"] for s in STEMS
    ]


def test_every_answer_key_passes_the_schema_of_the_harness() -> None:
    """`evaluate.kit` checks each key against the schema of its document type."""
    assert "mp1" in evaluate.SETS and "n1" in evaluate.SETS
    assert len(evaluate.kit("n1")) == 9
    docs = evaluate.kit("mp1")
    assert [d.id for d in docs] == [f"mp1/{s}.pdf" for s in STEMS]
    assert [d.key_error for d in docs] == [None] * 8
    assert all(d.key is not None for d in docs)
    scans = {d.id for d in docs if d.kind == "scan"}
    assert scans == {f"mp1/{s}.pdf" for s in SCAN_STEMS}
    assert sorted(d.kind for d in docs) == ["clean"] * 6 + ["scan"] * 2


def test_the_kit_is_still_35_documents_and_holds_no_file_of_n1_or_mp1() -> None:
    assert demo.NOT_KIT == NEW_SETS
    found = demo._kit()
    assert len(found) == 35
    assert all(folder not in NEW_SETS for folder, _ in found)
    assert not {name for _, name in found} & {p.name for p in MP1.iterdir()}
    harness = evaluate.kit()
    assert len(harness) == 35
    assert not any(d.id.split("/")[0] in NEW_SETS for d in harness)


def test_the_two_absent_fields_are_the_lures_of_the_set() -> None:
    absent = {
        (s, f["name"]) for s in STEMS for f in key_of(s)["fields"] if f["value"] is None
    }
    assert absent == {(S04, "quote_date"), (S07, "trip_price")}


# ============================================ every snippet is printed on its page


# The one key value that the label check of #125 does not verify. The quote prints its
# total as "Total of the quote", and "total" with another word after it is not taken as
# the total (review of pull request #128). The reader stores this right value at 0.5,
# so a person checks it. The set is frozen: the wording of the document stays.
NOT_VERIFIED = {
    S04: ["total: the label check does not verify 'CHF 8,488.50' on page 2"],
}


@pytest.mark.parametrize("stem", TEXT_STEMS)
def test_each_text_pdf_passes_every_check_against_its_key(stem: str) -> None:
    """Each snippet is on the text layer of its page, holds its value and passes the
    label check (one named exception); each line is on its page, in order; the
    amounts add up."""
    assert problems(MP1 / f"{stem}.pdf", key_of(stem)) == NOT_VERIFIED.get(stem, [])


@pytest.mark.parametrize("stem", SCAN_STEMS)
def test_a_scan_has_no_text_layer_one_image_per_page_and_no_exif(stem: str) -> None:
    """What a scan page prints is checked against its source text in
    `test_mp1_generator.py`: nothing here can read an image."""
    assert scan_problems(MP1 / f"{stem}.pdf", key_of(stem)) == []
    assert key_of(stem)["variant"] == "scan"
    assert arithmetic_problems(key_of(stem)) == []


# =================================================================== the lures
# (stem, field, value, snippet, page, text on the page that makes it a lure)
LURES: list[tuple[str, str, Any, str, int, str]] = [
    (S01, "total", 2435.0, "2,435.00", 1, "subtotal, carried forward"),
    (S01, "total", 2435.0, "2,435.00", 2, "brought forward"),
    (S01, "total", 6361.0, "6,361.00", 2, "carried forward"),
    (S01, "total", 6361.0, "6,361.00", 3, "brought forward"),
    (S01, "invoice_date", "2026-09-28", "2026-09-28", 1, "work done, from"),
    (S01, "invoice_date", "2026-10-02", "2026-10-02", 1, "work done, to"),
    (S02, "invoice_number", "PN-90352", "PN-90352", 1, "patient number"),
    (S02, "total", 650.0, "650.00", 1, "cost estimate"),
    (S02, "total", 650.0, "CHF 650.00", 1, "cost estimate"),
    (S02, "invoice_date", "2026-08-28", "2026-08-28", 1, "date of the estimate"),
    (S04, "quote_date", "2026-10-06", "2026-10-06", 1, "site visit"),
    (S04, "quote_date", "2026-12-18", "2026-12-18", 2, "valid until"),
    (S04, "quote_date", "2026-02-15", "2026-02-15", 3, "edition of the terms"),
    (S07, "trip_price", 430.0, "430.00", 2, "deposit"),
    (S07, "trip_price", 430.0, "CHF 430.00", 2, "deposit"),
    (S07, "trip_price", 600.0, "600.00", 2, "instalment"),
    (S07, "trip_price", 600.0, "CHF 600.00", 2, "instalment"),
    (S07, "departure_date", "2027-01-23", "2027-01-23", 2, "return"),
    (S07, "booking_reference", "C-48271", "C-48271", 1, "customer number"),
    (S08, "incident_date", "2026-11-11", "2026-11-11", 1, "date of report"),
    (S08, "incident_date", "2026-11-11", "2026-11-11", 2, "signature date"),
]


@pytest.mark.parametrize(
    ("stem", "name", "value", "snippet", "page", "why"),
    LURES,
    ids=[f"{s[:6]}-{n}-{p}-{w}" for s, n, _, sn, p, w in LURES],
)
def test_a_lure_does_not_verify_as_the_field_it_looks_like(
    stem: str, name: str, value: Any, snippet: str, page: int, why: str
) -> None:
    text = page_texts(MP1 / f"{stem}.pdf")[page - 1]
    assert omni._shown(snippet, text), "the lure is not on the page"  # a real lure
    assert not labels.verified(
        key_of(stem)["document_type"], name, typed(name, value), snippet, text
    ), why


def test_the_label_check_verifies_no_total_of_the_quote() -> None:
    """Since the review of #125, "total" with another word after it is not the total.
    So the lure `Total with options CHF 9,763.50` is no longer verified (before, a
    known limit: 0.9). The cost: the right `Total of the quote CHF 8,488.50` is not
    verified either. Both are pinned, so that a change of the check, or of the
    wording, is seen."""
    text = page_texts(MP1 / f"{S04}.pdf")[1]
    assert omni._shown("CHF 9,763.50", text) and has(text, "Total with options")
    assert not labels.verified("repair_quote", "total", 9763.5, "CHF 9,763.50", text)
    assert omni._shown("CHF 8,488.50", text) and has(text, "Total of the quote")
    assert not labels.verified("repair_quote", "total", 8488.5, "CHF 8,488.50", text)


# ====================================== names and numbers: none from the kit or N1
# THE GENERIC WORDS THAT THE CHECK ALLOWS. Every one is an English word of a form or of
# a line of a bill (never a person, a company, a street, a town or an identifier). They
# may be in the kit or in N1; every other capitalised word may not. "Reto" is not here.
FORM_WORDS = {
    "A", "Accepted", "Address", "AG", "Amount", "Boiler", "Booking", "Calculation",
    "Call-out", "Cancellation", "Cancelled", "CHF", "Cost", "Customer", "Date",
    "Departure", "Description", "Diagnosis", "Disposal", "Dr", "Examined", "Findings",
    "Floor", "Follow-up", "General", "GmbH", "Health", "History", "Insurance",
    "Invoice", "M", "Medical", "Mixer", "Next", "Offence", "Officer", "Optional",
    "Page", "Patient", "Payable", "Police", "Price", "Qty", "Quote", "Refund",
    "Replace", "Report", "Reported", "Reporting", "Return", "SA", "Service", "Signed",
    "Site", "Statement", "Station", "Switzerland", "Tel", "The", "Theft", "Tile",
    "Top", "Total", "Travel", "Traveller", "Treatment", "Trip", "Ultrasound", "Unit",
    "VAT", "Valid", "Wall", "Work", "X-ray",
}  # fmt: skip
WORD = re.compile(r"[0-9a-zà-ÿ]+(?:[.,:/'-][0-9a-zà-ÿ]+)*")
YEAR = re.compile(r"20[23]\d")


@functools.cache
def corpus() -> frozenset[str]:
    """The words of everything that MP1 must not share: the kit and N1 (JSON and PDF
    text of data/mock, outside MP1), the generators of the kit and of N1,
    docs/MOCK-DATA.md, and the texts that go to the model (the worked example and the
    descriptions of the fields)."""
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    texts: list[str] = []
    for p in sorted(MOCK.rglob("*")):
        if p.relative_to(MOCK).parts[0] == "mp1":
            continue
        if p.suffix == ".json":
            texts.append(p.read_text("utf-8"))
        elif p.suffix == ".pdf":
            texts += [pg.extract_text() or "" for pg in PdfReader(p).pages]
    mockdocs = sorted((ROOT / "scripts" / "mockdocs").glob("*.py"))
    own = ("mp1", "paged")  # the generator of MP1 itself
    texts += [p.read_text("utf-8") for p in mockdocs if not p.name.startswith(own)]
    texts.append((ROOT / "docs" / "MOCK-DATA.md").read_text("utf-8"))
    texts.append(omni.EXAMPLE)  # the example of the prompt, with its answer
    texts += list(omni.DESCRIPTIONS.values())
    return frozenset(w for t in texts for w in WORD.findall(t.casefold()))


def name_problems(strings: list[str]) -> list[str]:
    """Capitalised words (a person, a company, a street, a town) that are in the kit,
    in N1 or in the prompt, apart from the generic words of a form."""
    found = {
        n
        for s in strings
        for n in re.findall(r"\b[A-ZÄÖÜ][\w-]*", s)
        if n not in FORM_WORDS and n.casefold() in corpus()
    }
    return [f"name {n!r} is in the kit, in N1 or in the prompt" for n in sorted(found)]


def number_problems(strings: list[str]) -> list[str]:
    """Numbers (an identifier, a date, an amount, a time) of 4 characters or more that
    are in the kit, in N1 or in the prompt. A year alone is allowed, as in N1."""
    found = {
        w
        for s in strings
        for w in WORD.findall(s.casefold())
        if len(w) >= 4 and any(c.isdigit() for c in w) and not YEAR.fullmatch(w)
        if w in corpus()
    }
    return [
        f"number {w!r} is in the kit, in N1 or in the prompt" for w in sorted(found)
    ]


def test_the_check_of_independence_can_find_a_name_and_a_number() -> None:
    assert {"lindenhof", "brunner", "jonas", "tobler"} <= corpus()  # kit and N1 names
    assert name_problems(["Jonas Meier"])
    assert name_problems(["Reto Camenzind"])  # a first name of the kit is found too
    assert number_problems(["Invoice QM-30741 | Date 09.03.2026"])
    assert number_problems(["2026-11-04"])  # a date of the kit
    assert name_problems(["Wydler Badbau AG, Gewerbering 14"]) == []


def test_no_name_and_no_number_of_mp1_is_in_the_kit_n1_or_the_prompt(
    printed: dict[str, list[list[str]]],
) -> None:
    """Every string that the generator prints, on the text PDFs and on the scans."""
    assert sorted(printed) == sorted(f"{s}.pdf" for s in STEMS)
    strings = [s for pages in printed.values() for page in pages for s in page]
    assert name_problems(strings) == []
    assert number_problems(strings) == []


# =================================================================== negatives
# Each negative test changes one thing in a committed key, holds it against the
# committed PDF, and names the problem that the check must find.


def field(key: dict[str, Any], name: str) -> dict[str, Any]:
    [found] = [f for f in key["fields"] if f["name"] == name]
    assert isinstance(found, dict)
    return found


def move_snippet(key: dict[str, Any]) -> None:
    field(key, "invoice_number")["page"] = 2  # the number is on page 1


def accept_wrong_page(key: dict[str, Any]) -> None:
    f = field(key, "invoice_number")
    f["accepted_pages"] = [1, 2]
    f["page_snippets"] = {"1": "RMC-40718", "2": "RMC-40718"}  # page 2 has no number


def swap_lines(key: dict[str, Any]) -> None:
    lines = key["line_items"]
    lines[0], lines[1] = lines[1], lines[0]


def wrong_line_page(key: dict[str, Any]) -> None:
    key["line_pages"][0] = 2


def break_the_sum(key: dict[str, Any]) -> None:
    key["line_items"][2]["unit_price"] = key["line_items"][2]["amount"] = 69.8


def wrong_pages(key: dict[str, Any]) -> None:
    key["pages"] = 3


def a_lure_as_key(key: dict[str, Any]) -> None:
    f = field(key, "invoice_number")
    f["value"] = f["snippet"] = "PN-90352"


def absent_with_snippet(key: dict[str, Any]) -> None:
    field(key, "quote_date")["snippet"] = "2026-10-06"


NEGATIVES: list[tuple[str, Callable[[dict[str, Any]], None], str]] = [
    (S02, move_snippet, "is not shown on page 2"),
    (S02, accept_wrong_page, "is not shown on page 2"),
    (S01, swap_lines, "not in the order of the lines of page 1"),
    (S01, wrong_line_page, "line 1: not on the text of page 2"),
    (S02, break_the_sum, "sum: the lines add up"),
    (S02, wrong_pages, "page count"),
    (S02, a_lure_as_key, "the label check does not verify"),
    (S04, absent_with_snippet, "an absent field has"),
]


@pytest.mark.parametrize(
    ("stem", "change", "problem"),
    NEGATIVES,
    ids=[f"{s[:6]}-{c.__name__}" for s, c, _ in NEGATIVES],
)
def test_the_check_of_a_text_pdf_names_each_mistake_of_a_key(
    stem: str, change: Callable[[dict[str, Any]], None], problem: str
) -> None:
    key = key_of(stem)
    change(key)
    found = problems(MP1 / f"{stem}.pdf", key)
    assert any(problem in p for p in found), found


def test_a_text_pdf_in_place_of_a_scan_is_found_by_the_check_of_the_scans() -> None:
    found = scan_problems(MP1 / f"{S02}.pdf", key_of(S03))  # 2 pages, 3 wanted
    assert any("has a text layer" in p for p in found), found
    assert any("page count" in p for p in found), found
