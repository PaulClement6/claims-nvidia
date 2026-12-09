"""C1, the classification set of issue #21: twelve one-page text PDFs.

A reader must name the type of a document from what the document does, not from
its title or its layout. C1 has two families of look-alike documents and four
documents that are no claim document:

- repair: an invoice and a quote of one company on one layout (c01, c02), then an
  invoice with no title and a cost estimate of another company (c03, c04);
- medical: an invoice and a report of one practice on one layout (c05, c06), then
  an invoice that names a diagnosis and a report that names a cost (c07, c08);
- no claim document: a menu, a letter, a price list and a notice (c09 to c12).
  Their answer key has the type `unknown`, no field and no line.

Run: cd backend && uv run python ../scripts/generate_mock_documents.py [out_dir]
The set goes to `<out_dir>/c1`. It is not part of the kit (`demo.NOT_KIT`). The
documents are byte-identical on one machine (see `generate_mock_documents.py`).
All names, companies and addresses are invented (non-negotiable 7). C1 is a
development set: the classify prompt `v2` was written by the people who made it.
"""

from pathlib import Path
from typing import Any

from .n1 import GREY, IBAN, RUST, TEAL, UID, write_json
from .pdfdoc import MARGIN, Doc, H, money

Party = tuple[str, list[str], tuple[float, float, float]]  # name, lines, colour
Rows = list[tuple[str, int, float]]  # description, quantity, unit price
HEAD = ["Description", "Qty", "Unit (CHF)", "Amount (CHF)"]
XS: list[float] = [MARGIN, 350, 410]

AEBISCHER: Party = (
    "Aebischer & Vonlanthen Sanitaer AG",
    [
        "Ziegeleiweg 11, 3186 Duedingen",
        "Tel. +41 26 555 38 42  |  auftrag@aebischer-vonlanthen.example",
        f"{UID}  |  {IBAN}",
    ],
    TEAL,
)
ZGRAGGEN: Party = (
    "Zgraggen Holzbau GmbH",
    [
        "Saegereiweg 4, 6472 Erstfeld",
        "Tel. +41 41 555 71 26  |  werkstatt@zgraggen-holzbau.example",
        f"{UID}  |  {IBAN}",
    ],
    RUST,
)
MUEHLEBACH: Party = (
    "Praxis am Muehlebach AG",
    [
        "Muehlebachweg 18, 5630 Muri",
        "Tel. +41 56 555 12 90  |  empfang@praxis-muehlebach.example",
        f"{UID}  |  {IBAN}",
    ],
    GREY,
)
REBBERG: Party = (
    "Gruppenpraxis Rebberg AG",
    [
        "Rebbergstrasse 40, 8215 Hallau",
        "Tel. +41 52 555 64 07  |  praxis@rebberg.example",
        f"{UID}  |  {IBAN}",
    ],
    TEAL,
)
ACHERMANN = ["Regula Achermann", "Lindenhof 6", "3186 Duedingen", "Switzerland"]
ODERMATT = ["Beat Odermatt", "Sonnhalde 12", "6472 Erstfeld", "Switzerland"]
ROHRER = ["Selina Rohrer", "Kirchbuehl 27", "5630 Muri", "Switzerland"]
BETSCHART = ["Urs Betschart", "Unterdorf 3", "8215 Hallau", "Switzerland"]


def _repair(
    path: Path,
    kind: str,  # invoice or quote
    company: Party,
    customer: list[str],
    heading: str,
    job: str,
    meta: list[tuple[str, str]],  # the date, then the number
    rows: Rows,
    total_label: str,
    notes: list[str],
) -> dict[str, Any]:
    """The page of the four repair documents: one layout for an invoice and a quote."""
    d = Doc(path, heading, f"repair_{kind}")
    d.letterhead(*company)
    d.address(customer)
    d.meta(meta)
    d.text(MARGIN, H - 240, heading, "Helvetica-Bold", 16)
    d.text(MARGIN, H - 262, job)
    y, total = d.priced_table(H - 300, HEAD, rows, XS)
    d.total(y, total_label, f"CHF {money(total)}")
    d.lines(y - 60, notes, size=9, gap=13)
    (_, date), (_, number) = meta
    d.field(f"{kind}_number", number, number)
    d.field(f"{kind}_date", date, date)
    d.field("repair_company", company[0], company[0])
    d.field("total", total, f"CHF {money(total)}")
    d.field("customer_name", customer[0], customer[0])
    return d.save()


def _medical(
    path: Path,
    kind: str,  # invoice or report
    practice: Party,
    patient: list[str],
    meta: list[tuple[str, str]],  # the date, then the number
    facts: dict[str, str],  # the labelled rows: patient, treatment date, diagnosis
    body: list[str],
    rows: Rows | None = None,
) -> dict[str, Any]:
    """The page of the four medical documents: one layout for an invoice (with
    `rows`) and a report."""
    heading = "Invoice" if kind == "invoice" else "Medical report"
    d = Doc(path, heading, f"medical_{kind}")
    d.letterhead(*practice)
    d.address(patient)
    d.meta(meta)
    d.text(MARGIN, H - 240, heading, "Helvetica-Bold", 16)
    y = H - 266
    for label, value in facts.items():
        d.row(y, label, value)
        y -= 16
    y = d.lines(y - 8, body)
    d.field("provider", practice[0], practice[0])
    d.field("patient_name", patient[0], patient[0])
    if rows is None:
        d.field("diagnosis", facts["Diagnosis:"], facts["Diagnosis:"])
        d.field("treatment_date", facts["Treatment date:"], facts["Treatment date:"])
        return d.save()
    y, total = d.priced_table(y - 14, HEAD, rows, XS)
    d.total(y, "Total", f"CHF {money(total)}")
    d.text(MARGIN, y - 60, "Payable within 30 days to the account above.", size=9)
    (_, date), (_, number) = meta
    d.field("invoice_number", number, number)
    d.field("invoice_date", date, date)
    d.field("total", total, f"CHF {money(total)}")
    return d.save()


def c01(path: Path) -> dict[str, Any]:
    return _repair(
        path,
        "invoice",
        AEBISCHER,
        ACHERMANN,
        "Invoice",
        "Repair of the water pipe in the bathroom, Lindenhof 6",
        [("Date:", "2026-09-14"), ("Invoice no.:", "AV-26-0914")],
        [
            ("Find and open the leak in the wall", 3, 118.00),
            ("Replace the copper pipe, per metre", 4, 48.50),
            ("Close and plaster the wall", 1, 245.00),
        ],
        "Total (VAT included)",
        [
            "The work was done as offered in our quote AV-Q-0827.",
            "Payable within 30 days to the account above. Thank you for your order.",
        ],
    )


def c02(path: Path) -> dict[str, Any]:
    return _repair(
        path,
        "quote",
        AEBISCHER,
        ACHERMANN,
        "Quote",
        "Repair of the water pipe in the bathroom, Lindenhof 6",
        [("Date:", "2026-08-27"), ("Quote no.:", "AV-Q-0827")],
        [
            ("Find and open the leak in the wall", 3, 118.00),
            ("Replace the copper pipe, per metre", 3, 48.50),
            ("Close and plaster the wall", 1, 245.00),
        ],
        "Total (VAT included)",
        [
            "This quote is valid for 30 days. The work starts after your order.",
            "We send the invoice when the work is done.",
        ],
    )


def c03(path: Path) -> dict[str, Any]:
    """An invoice with no title: the work is done and a payment is due."""
    return _repair(
        path,
        "invoice",
        ZGRAGGEN,
        ODERMATT,
        "Balcony railing, Sonnhalde 12",
        "Work completed on 2026-09-29: the rotten railing is replaced.",
        [("Date:", "2026-10-05"), ("No.:", "ZH-4417")],
        [
            ("Remove the old railing, per hour", 2, 94.00),
            ("Larch railing, made to measure, per metre", 5, 128.00),
            ("Fit and oil the new railing, per hour", 4, 94.00),
        ],
        "Amount due",
        ["Please pay the amount due within 20 days to the account above."],
    )


def c04(path: Path) -> dict[str, Any]:
    """A detailed cost estimate: the work is not started and no payment is due."""
    return _repair(
        path,
        "quote",
        ZGRAGGEN,
        ODERMATT,
        "Cost estimate",
        "Repair of the garage roof after the storm, Sonnhalde 12",
        [("Date:", "2026-10-09"), ("Estimate no.:", "ZH-E-0391")],
        [
            ("Scaffold, set up and take down", 1, 420.00),
            ("Remove the broken roof battens, per hour", 3, 94.00),
            ("Roof battens and underlay, per square metre", 18, 31.50),
            ("Lay the tiles again, per hour", 6, 94.00),
            ("Disposal of the old material", 1, 135.00),
        ],
        "Estimated total",
        [
            "The work is not started. These prices are valid until 2026-11-30.",
            "No payment is due now: you get an invoice after the work.",
        ],
    )


def c05(path: Path) -> dict[str, Any]:
    return _medical(
        path,
        "invoice",
        MUEHLEBACH,
        ROHRER,
        [("Date:", "2026-07-08"), ("Invoice no.:", "PM-70412")],
        {"Patient:": "Selina Rohrer", "Treatment date:": "2026-07-02"},
        ["Services of the consultation, to be paid by the patient."],
        [
            ("Consultation, 25 minutes", 1, 92.40),
            ("Blood count in the practice laboratory", 1, 37.80),
            ("Tetanus booster vaccination", 1, 44.00),
        ],
    )


def c06(path: Path) -> dict[str, Any]:
    return _medical(
        path,
        "report",
        MUEHLEBACH,
        ROHRER,
        [("Date:", "2026-07-08"), ("File no.:", "F-2291")],
        {
            "Patient:": "Selina Rohrer",
            "Treatment date:": "2026-07-02",
            "Diagnosis:": "infected cut on the left forearm",
        },
        [
            "Findings: a cut of three centimetres, red and warm, no fever.",
            "Treatment: the wound was cleaned and dressed, tetanus booster given.",
            "Advice: change the dressing each day, control in five days.",
        ],
    )


def c07(path: Path) -> dict[str, Any]:
    """A medical invoice that also names a diagnosis and a finding."""
    return _medical(
        path,
        "invoice",
        REBBERG,
        BETSCHART,
        [("Date:", "2026-08-19"), ("Invoice no.:", "GR-26-3305")],
        {
            "Patient:": "Urs Betschart",
            "Treatment date:": "2026-08-12",
            "Diagnosis:": "sprain of the right ankle",
        },
        ["Findings: swelling of the ankle, no fracture on the X-ray."],
        [
            ("Emergency consultation, 30 minutes", 1, 118.60),
            ("X-ray of the ankle, two views", 1, 86.00),
            ("Ankle support, size M", 1, 59.90),
        ],
    )


def c08(path: Path) -> dict[str, Any]:
    """A medical report that names a cost: it bills nothing."""
    return _medical(
        path,
        "report",
        REBBERG,
        BETSCHART,
        [("Date:", "2026-09-04"), ("File no.:", "F-0718")],
        {
            "Patient:": "Urs Betschart",
            "Treatment date:": "2026-09-02",
            "Diagnosis:": "torn ligament of the right ankle",
        },
        [
            "Findings: the ankle is still not stable three weeks after the sprain.",
            "Treatment: a walking boot for four weeks, then physiotherapy.",
            "For the insurer: nine sessions of physiotherapy will cost about",
            "CHF 720.00 in total. The physiotherapist sends the bill.",
        ],
    )


def c09(path: Path) -> dict[str, Any]:
    """A restaurant menu: dishes and prices, but nothing was bought."""
    d = Doc(path, "Lunch menu", "unknown")
    d.letterhead(
        "Gasthaus zur Linde",
        ["Dorfplatz 3, 6026 Rain", "Tel. +41 41 555 20 71  |  Tuesday to Sunday"],
        RUST,
    )
    d.text(MARGIN, H - 150, "Lunch menu", "Helvetica-Bold", 16)
    d.text(MARGIN, H - 170, "Week of 12 to 16 October 2026")
    dishes = [
        ["Barley soup with bread", "9.50"],
        ["Veal sausage with onion sauce and roesti", "24.00"],
        ["Pumpkin risotto with sage", "21.50"],
        ["Fillet of perch with boiled potatoes", "32.00"],
        ["Apple strudel with vanilla sauce", "8.50"],
    ]
    y = d.table(H - 210, ["Dish", "CHF"], dishes, [MARGIN])
    d.lines(
        y - 14,
        ["All prices in CHF, VAT included.", "Please tell us about allergies."],
        size=9,
    )
    return d.save()


def c10(path: Path) -> dict[str, Any]:
    """A personal letter: it speaks of a trip and of a repair, and confirms nothing."""
    d = Doc(path, "Letter", "unknown")
    d.lines(H - 80, ["Jonas Imfeld", "Rosenweg 9", "6055 Alpnach"])
    d.text(380, H - 150, "Alpnach, 4 October 2026")
    d.lines(
        H - 200,
        [
            "Dear Aunt Rosmarie,",
            "",
            "Thank you for the three days at your house. The children still talk",
            "about the goats and about your plum cake.",
            "",
            "Next summer we want to travel to Norway for two weeks. We have no",
            "tickets yet, because the ferry prices are not published.",
            "",
            "The bicycle that fell from the car is at the workshop. They say the",
            "repair will cost about CHF 180.00, so we keep it.",
            "",
            "Come and see us before the winter.",
            "",
            "Yours, Jonas",
        ],
        size=11,
        gap=17,
    )
    return d.save()


def c11(path: Path) -> dict[str, Any]:
    """A price list of a shop: articles and prices, sold to nobody."""
    d = Doc(path, "Price list", "unknown")
    d.letterhead(
        "Velo Tschanz GmbH",
        ["Bahnhofstrasse 52, 4450 Sissach", "Tel. +41 61 555 83 15"],
        TEAL,
    )
    d.text(MARGIN, H - 150, "Price list, spring 2026", "Helvetica-Bold", 16)
    articles = [
        ["City bicycle, 7 gears", "VB-1107", "890.00"],
        ["Children's bicycle, 20 inches", "VB-1220", "349.00"],
        ["Helmet with light", "VB-3041", "79.90"],
        ["Folding lock, 85 cm", "VB-3310", "64.50"],
        ["Service, small", "VB-9001", "95.00"],
    ]
    y = d.table(
        H - 190, ["Article", "Article no.", "Price (CHF)"], articles, [MARGIN, 330]
    )
    d.lines(
        y - 14,
        ["Prices include VAT and are valid from 1 March 2026.", "Subject to change."],
        size=9,
    )
    return d.save()


def c12(path: Path) -> dict[str, Any]:
    """A notice of a library: opening hours and rules."""
    d = Doc(path, "Opening hours and rules", "unknown")
    d.letterhead(
        "Bibliothek Aarwil", ["Schulhausplatz 1, 3112 Aarwil", "Free for all"], GREY
    )
    d.text(MARGIN, H - 150, "Opening hours and rules", "Helvetica-Bold", 16)
    hours = [
        ["Monday", "closed"],
        ["Tuesday to Friday", "14:00 to 18:30"],
        ["Saturday", "09:00 to 12:00"],
    ]
    y = d.table(H - 190, ["Day", "Open"], hours, [MARGIN])
    d.lines(
        y - 14,
        [
            "You can keep a book for four weeks and extend it two times.",
            "The fee for a late book is CHF 1.00 for each week.",
            "Please speak quietly and do not eat in the reading room.",
        ],
    )
    return d.save()


# (file, what the document tests, maker)
DOCS = [
    ("c01-repair-invoice.pdf", "a conventional repair invoice", c01),
    ("c02-repair-quote.pdf", "a quote on the layout of c01", c02),
    ("c03-repair-invoice-no-title.pdf", "an invoice with no title", c03),
    ("c04-repair-cost-estimate.pdf", "a detailed cost estimate: a quote", c04),
    ("c05-medical-invoice.pdf", "a conventional medical invoice", c05),
    ("c06-medical-report.pdf", "a report on the layout of c05", c06),
    ("c07-medical-invoice-diagnosis.pdf", "an invoice that names a diagnosis", c07),
    ("c08-medical-report-cost.pdf", "a report that names a cost", c08),
    ("c09-menu.pdf", "a restaurant menu: no claim document", c09),
    ("c10-letter.pdf", "a personal letter: no claim document", c10),
    ("c11-price-list.pdf", "a price list: no claim document", c11),
    ("c12-notice.pdf", "a notice of a library: no claim document", c12),
]
PURPOSE = (
    "Classification set of issue #21: look-alike repair and medical documents, and "
    "documents that are no claim document (type unknown, no field). A development "
    "set, not a held-out set."
)


def generate_c1(out: Path) -> None:
    """Writes the twelve documents, their answer keys and `manifest.json` into
    `out` (flat, no sub-folder)."""
    out.mkdir(parents=True, exist_ok=True)
    manifest = []
    for name, case, make in DOCS:
        key = make(out / name)
        write_json((out / name).with_suffix(".expected.json"), key)
        kind = key["document_type"]
        manifest.append(
            {"file": name, "document_type": kind, "kind": "text", "case": case}
        )
    write_json(
        out / "manifest.json",
        {
            "set": "c1",
            "version": 1,
            "issue": 21,
            "purpose": PURPOSE,
            "documents": manifest,
        },
    )
