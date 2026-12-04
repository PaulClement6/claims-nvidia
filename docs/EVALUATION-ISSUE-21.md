# Issue #21: classification with Omni

The short text is in [`EVALUATION.md`](EVALUATION.md), section "Classification with Omni (issue #21)". This file holds the method, the rules, every number, the limits and the open problems.

## Result

**The defaults do not change: the classify prompt of #18 (`v1`) and two separate calls.** The harness now reports a confusion table, the accuracy on the kit and the share of non-claim documents that give `unknown`.

- **The default does not meet one aim of the issue.** A document that is no claim document must give `unknown`. The default gives `unknown` in 5 of 12 cases (4 documents, 3 runs). It reads a price list as a repair quote in 3 of 3 runs and stores 5 line items each time. This is a known limit, not a solved problem.
- **Look-alike pairs are not the problem.** Invoice against quote and medical invoice against medical report: 0 errors in the 201 cases of A, B and C together.
- **One call or two.** One call that gives the type and reads page 1 (`combined=on`, with the prompt `v2`) used 47 % fewer requests and 34 % less time on the kit, and it gave `unknown` in 12 of 12 cases. It also used 23 % more tokens, lost the type of one document when its answer was cut, and failed 4 of the 8 rules written before the runs. It stays an experiment that is off.
- **The measured gain in right fields is not proven.** The combined call read 314 of 396 kit fields against 269 for the default. But the same default settings read 341 of 396 six days before. The difference between the two days (24 fields per run) is larger than the gain (15 fields per run).

## What the code does now

| Part | Where | Default |
|---|---|---|
| The confusion table and its numbers, per run and added over the runs | `evaluate.py`, `_classification` | on |
| How `classify` ended: `answer`, `unreadable` or `failed` | `OmniReader.last_classify`, read by the harness only | on |
| A type that is not a text, or an answer that names a key twice, gives `unknown` as a failure | `omni.py` | on |
| The classify prompt `v2`: what each type is, and when to abstain | `--omni classify_prompt=v2` | off |
| The combined call: one request gives the type and reads page 1 | `--omni combined=on` | off |
| The set C1: 12 mock documents | `data/mock/c1/`, `--set c1` | not in the kit |

With the defaults, the requests are those of #18, byte for byte, and the configuration id is the same (`b0f2e2ccab2b`). The `Reader` contract did not change.

**A failure is not an abstention.** When `classify` gets no answer, or an answer that names no type, it returns `unknown` as before. The harness puts such a document in the column `no_answer` of the table, never in `unknown`. A report from before #21 does not say how `classify` ended: its numbers about `unknown` show "not available", never 0.

## Method

- **Configurations.** A: the defaults. B: `classify_prompt=v2`. C: `classify_prompt=v2` and `combined=on`. A against B measures the prompt. B against C measures the combined call.
- **Fixed for all three:** model `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`, 150 DPI, temperature 0.2, thinking off, `max_tokens` 2048, extraction prompt `v1`, scope `page`, 2 retries, timeout 90 s.
- **Sets.** The kit: 35 documents, 132 expected fields, 73 line items (53 on the 26 clean documents). C1: 12 documents, 38 expected fields, 20 line items. N1 (the safety set of #125): 9 documents, 39 expected fields (23 present, 16 absent).
- **C1** (`data/mock/c1/`, generator `scripts/mockdocs/c1.py`): two repair invoices and two repair quotes, two medical invoices and two medical reports, made to look alike (the same layout, an invoice with no title, a report that names a cost), and four documents that are no claim document: a restaurant menu, a personal letter, a price list and a notice of a library. All 12 are text PDFs of one page. C1 is a development set: the same people wrote C1 and the prompt `v2`.
- **Runs.** 2026-12-01, 13:53 to 14:59 UTC, one process, one thread. 3 runs per configuration on the kit and on C1, in the order A B C, B C A, C A B. Then N1 for B and C, 3 runs each. A has no N1 run: its baseline on N1 is the result of #125.
- **Requests.** 750 HTTP attempts: A 265, B 316, C 169. One attempt failed (a timeout in B on N1, then retried). Before that, a spike of 5 attempts showed that the endpoint takes the `anyOf` schema of the combined call.
- **A case** is one document in one run: 105 on the kit, 36 on C1, 27 on N1.
- **Trusted** means a confidence of 0.8 or more: the routing sends no such field to a person.
- **Written in advance.** The 16 rules below were written before the first decision run (protocol version 3, 2026-12-01). The protocol is a local file and is not in git, so this pull request cannot prove its date.
- **Evaluated code.** Commit `f9ac38d`; the SHA-256 of `omni.py` starts with `9230e9e2d322` and every run report holds it. Configuration ids: A `b0f2e2ccab2b`, B `2e39e8e30090`, C `1bd3920398f1`.

## Classification

Right types, added over the 3 runs.

| | A (default) | B (`v2`) | C (`v2`, combined) |
|---|---|---|---|
| Kit, right types of 105 | 93 | 96 | 93 |
| Kit, the 4 damage photos, of 12 | 0 | 3 | 0 |
| Kit, the 31 other documents, of 93 | 93 | 93 | 93 |
| C1, the 8 claim documents, of 24 | 24 | 24 | 24 |
| C1, the 4 other documents give `unknown`, of 12 | **5** | 9 | 12 |
| N1, right types of 27 | no run | 27 | 26 |
| Look-alike errors (57, 72 and 72 cases) | 0 | 0 | 0 |
| Claim documents that give `unknown` | 12 (photos) | 9 (photos) | 12 (photos) |
| `classify` with no answer (`failed`) | 0 | 0 | 1 |
| Documents that could not be read | 0 | 0 | 0 |

The wrong types of the documents that are no claim document:

| Document | A | B | C |
|---|---|---|---|
| Menu | `receipt` in 3 of 3 runs | `receipt` in 3 of 3 runs | `unknown` |
| Price list | `repair_quote` in 3 of 3 runs, 5 lines stored each time | `unknown` | `unknown` |
| Letter | `repair_quote` in 1 of 3 runs | `unknown` | `unknown` |
| Notice | `unknown` | `unknown` | `unknown` |

- **Damage photos.** The model names a damage photo `unknown` in most runs. Only B names one of the four (the forced door) in 3 of 3 runs. The description of a photo is issue #25.
- **The failed classification of C** is `n4-booking-confirmation` of N1 in run 1. The combined answer was cut at 2,048 tokens two times, its JSON did not close, and the type was lost with it. The document was `unknown` with no field.

## Why the default does not abstain

The saved answers show the same mechanism for the three documents. The type comes from the model alone, and nothing asks if the page fits the type.

- **Price list.** `classify` says `repair_quote`. The page call gives a company name and a total with no snippet that is on the page, so no field is stored. It gives 5 lines, and each value of each line is on the text of the page, so the 5 lines are stored. The result is a repair quote with no field and 5 lines.
- **Menu.** `classify` says `receipt`. In run 1 the page answer is cut and nothing is stored. In runs 2 and 3 the reader stores `item_description` at 0.9: a free text has no label check (D83). The merchant, the date and the amount do not pass the check of the source.
- **Letter.** `classify` says `repair_quote` in one run. No field passes the check of the source, and nothing is stored.

What follows in the claim (tests on the routing in `local` mode, with these extractions; not in git):

- A document with a type and no field goes to a handler (D85). So the price list and the letter reach a person.
- The 5 lines of the price list reach no rule: T003 and the settlement read the lines only next to a `total`. No amount and no signal changes.
- The menu with one field at 0.9 reaches nobody. As a `receipt` it also fills the place of a required document ("cancellation confirmation or receipt" of a travel claim), so the customer is not asked for the real one.

## Fields

Per run, in the order of the runs.

| | A (default) | B (`v2`) | C (`v2`, combined) |
|---|---|---|---|
| Kit, right fields of 132 | 94, 88, 87 | 92, 91, 90 | 105, 105, 104 |
| Kit, right fields of 396 | 269 | 273 | 314 |
| Kit, wrong / missing of 396 | 29 / 98 | 30 / 93 | 26 / 56 |
| **Kit, wrong values at >= 0.8** | 6, 6, 7 | 6, 6, 7 | 4, 4, 4 |
| the same, amounts, dates and identifiers (all sets) | 0 | 0 | 0 |
| Kit, right line items of 73 | 51, 50, 50 | 50, 50, 48 | 47, 50, 50 |
| C1, right fields of 38 | 31, 31, 32 | 30, 30, 31 | 34, 33, 34 |
| C1, fields / lines stored for the 4 documents that are no claim document | 2 / 15 | 2 / 0 | 0 / 0 |
| N1, right of 39 | no run | 27, 27, 27 | 32, 33, 33 |
| N1, right of the 23 present values | no run | 17, 15, 17 | 21, 23, 22 |
| N1, wrong values at >= 0.8 | no run | 0, 0, 0 | 0, 0, 0 |
| N1, wrong values at 0.5 | no run | 6, 4, 6 | 5, 6, 5 |

- Every right line item of the kit is on a clean document (53 lines). No line of a scan or a photo is stored: nothing can confirm it.
- **The wrong values at 0.8 or more are all texts.** In every run of A, B and C: `cause` of the medical certificate, `diagnosis` of the two medical reports and `offence` of the police report. The model gives the words of the page ("gastroenteritis with fever") where the answer key holds the category ("illness"). These four category fields are outside the label checks of #125 (D83). A and B also store the `provider` of the two medical invoices wrong (5 and 6 times in 6 document runs) and, one time each, the `customer_name` of two repair documents.
- **Day against day.** On 2026-11-25 the default read 341 of 396 kit fields (the "after" column of #125). On 2026-12-01 the same settings read 269. The two days ran on two machines, and a PDF page rendered on them gives two different images: issue #137 separates the model from the rendering. On the same day, the three runs of A moved between 87 and 94. So a difference of 15 fields per run between two configurations on one day is not a proof.

## Requests, time and tokens

Added over the 3 runs.

| | A | B | C |
|---|---|---|---|
| Kit, HTTP attempts | 198 | 198 | 105 |
| Kit, answers cut at the token limit | 5 | 6 | 0 |
| Kit, seconds per document, mean / median | 6.23 / 5.66 | 6.92 / 5.22 | 4.08 / 3.62 |
| Kit and C1 (141 cases), seconds per document, mean | 6.27 | 6.41 | 4.00 |
| Kit, total seconds of reading | 654 | 726 | 429 |
| Kit, prompt tokens | 457,452 | 485,382 | 582,345 |
| Kit, completion tokens | 40,166 | 42,953 | 29,993 |
| Kit, all tokens | 497,618 | 528,335 | 612,338 |
| C1, HTTP attempts | 67 | 63 | 36 |
| C1, all tokens | 177,399 | 171,976 | 216,074 |
| N1, HTTP attempts | no run | 55 | 28 |

- **Seconds per document** are the time of `classify` plus `extract`: page rendering, every HTTP attempt and the waits before a retry.
- **A cut answer takes 17 to 33 seconds.** Cut answers are 17 % of the kit time of A and 20 % of B. Without their seconds, the kit means are 5.16, 5.54 and 4.08.
- **Fewer requests are not fewer tokens.** The combined prompt holds the schema of every type. On the kit, C sends 27 % more prompt tokens than A and gets 25 % fewer completion tokens: 23 % more tokens in total with 47 % fewer requests. Nothing here measures a price.

## The rules and the result

B replaces A only when B1 to B8 are all met. C is a candidate only when B is adopted and C1 to C8 are all met.

| Rule | In short | Result |
|---|---|---|
| B1 | 1 or more documents that A names right in 0 or 1 runs and B in 3 of 3 | met (price list, forced-door photo) |
| B2 | No document that A names right in 3 of 3 runs is wrong in a B run | met |
| B3 | C1: 24 of 24 right types and 12 of 12 `unknown` | **not met** (9 of 12) |
| B4 | Kit: not fewer right types than A | met (96 against 93) |
| B5 | No failed classification; no more cut answers or documents with no field | met |
| B6 | No new wrong trusted value; N1: 0 in each run | met (one text field, `provider`, wrong in 3 runs in place of 2) |
| B7 | The 4 other documents: no stored field and no stored line | **not met** (2 fields on the menu) |
| B8 | Kit and C1 fields and clean lines: mean and lowest run not lower than A | **not met** (kit lines 50, 50, 48 against 51, 50, 50) |
| C1 | No right type of B lost; 12 of 12 `unknown`; kit types not lower | **not met** (the forced-door photo; 93 against 96) |
| C2 | No failed classification; no more unusable answers than B | **not met** (1 failed classification) |
| C3 | The same as B6, against B; N1 coverage not lower | met |
| C4 | The same as B7 | met (0 fields, 0 lines) |
| C5 | The same as B8, against B | **not met** (kit lines 47, 50, 50 against 50, 50, 48) |
| C6 | No invalid source; share of right source pages not lower | met |
| C7 | HTTP attempts of a run: one per document, plus the recorded retries | **not met** by the strict count (10 in place of 9 in one N1 run); the one more attempt is explained |
| C8 | Seconds per document: 0.90 times B or less | met (0.62) |

- **B8 and C5 failed on the variation between runs.** The page requests of A and B are the same requests, so the line items differ by chance. The rule says "not lower", and it was applied as written: the default stays.
- **C7 has two readings.** After a cut combined answer, `extract` asks again: one more attempt that is not a retry. The verdict of C does not depend on it.
- **B5 has two readings** for "a document with a type and no field" (with or without the damage photos). Both give "met".

## The combined call

`OmniSettings(combined=True)` sends one request for the type and page 1. The answer names the type and holds the page answer of that type. `extract` reads page 1 from it with the same checks as a page answer (source, label, lines) and sends one request for each later page.

It is off. Each point must be solved or accepted before it can be a default:

1. **A cut answer loses the type.** The document is then `unknown` with no field, and nothing marks it for a person (see "Open problems"). This occurred 1 time in 168 document reads of C.
2. **It was measured with the prompt `v2` only.** "`v1` and combined" has no run.
3. **It has no run on a document of two pages or more.** MP1 was not part of this evaluation.
4. **The reader is not safe for several threads.** One thing is guaranteed: a kept page-1 answer is used only as the type that it names itself.
5. **The schema uses `anyOf`.** The endpoint took it in every request, but nothing proves that it enforces a schema. The reader checks every answer itself.

## A correction after the runs

**An answer of `classify` that names a key twice is now a failure.** Python keeps the last of two keys with no warning, so an answer with two `document_type` keys gave the second type. `_blocks` of #126 already refused a page key given twice; `classify` now uses the same rule, for the separate and for the combined call. A key given twice inside `snippets` (22 saved answers do it) is still read.

No saved answer has this form. The 750 saved answers, read again offline through the corrected reader, give the saved result for 477 of 477 document reads (type, how `classify` ended, every field, every line).

## Not built: a check of the type against the page

Can a deterministic check after the model calls make the default abstain? An offline replay of the saved answers tested one: when every page has a text layer and no identifier or date that the model gave is on the text of its page, the type does not stand. This is development evidence: the kit and C1 were used to design the check. A replay measures code on old answers; it does not measure new documents.

| Saved answers (3 runs each) | Documents that are no claim document and abstain | Claim documents that abstain wrongly |
|---|---|---|
| A on C1 | 5 of 12 -> 11 of 12 | 0 of 24 |
| A, B and C on the kit | none in the set | 0 of 315 |
| B and C on N1 | none in the set | 6 of 54 (a medical report with no date and no number, in every run) |

**It is not built, because it is not safe.** A claim document with no identifier and no ISO date becomes `unknown`: the medical report above, or a receipt that prints "12 October 2026" in words. An `unknown` document gets less review than a wrong type (see "Open problems"). A softer variant keeps the type and sends every field to a person; it has the same trigger and needs a held-out set first. Nothing of this is in the pull request.

## Limits

- **Small mock sets, one day.** 56 documents from the generators of this repository, in English, 3 runs per configuration, one model, one day. Each finding about a document that is no claim document rests on 4 documents.
- **C1 is not a held-out set,** and its authors wrote the prompt `v2`. The 12 of 12 of C says that C handles these 4 documents, not such documents in general.
- **The control moved between days** by more than any gain measured here.
- **A has no N1 run.**
- **No scan and no photo in C1.** How the reader classifies a scan of a document that is no claim document is not measured.
- **The evaluation reads documents.** It runs no claim, no routing and no payment.
- **"Wrong" follows the answer key and the exact comparison of the harness.** "Gastroenteritis with fever" is wrong for "illness".
- **No live run after the runs of 2026-12-01.** The numbers are those of commit `f9ac38d`. Two changes came after: the correction of a key given twice (below "A correction after the runs") and the PDFium lock of #134. Tests and an offline replay cover the first; the tests of #134 cover the second. No request was sent with the code of this pull request.
- **The live numbers cannot be made again from git alone.** The run reports, the HTTP logs and the runner are local files. A new live run will give other numbers: the hosted model changes.

## Open problems (outside this issue)

Each point was reproduced offline on this code. None is solved here: each needs its own issue.

1. **A document of the type `unknown` gets no person by itself.** The reader returns the same result (`unknown`, no field) for five causes: the model says `unknown`, the bytes cannot be read, a page cannot be rendered, the endpoint fails, or the answer is cut or malformed. The `Reader` contract cannot say which. D85 leaves `unknown` to the rule of the required documents (R001). Tests on the routing show two results:
   - A required document that is `unknown`: the claim waits for the customer, who is asked for a document that he sent.
   - A document that is not required and is `unknown` is ignored. A travel claim with all its documents and one more document that failed is paid with no person. The same document, read, gives the signal C001 and a review.
2. **The damage photos give `unknown`** in 33 of 36 cases, so a property claim waits for the customer with the Omni reader (issue #25).
3. **A wrong type can fill the place of a required document** (the menu above).
4. **Wrong texts at 0.9.** The four category fields have no check. The `provider` and the `customer_name` pass with the address added to the name (14 readings in A and B). Issue #132 is about a wrong role label ("Doctor:", "Bill to:"): it covers none of these.
5. **Right values that the reader does not store.** The model often gives the right value with a snippet that the check of the source refuses (another key, "3200.00" for "3,200.00"). In a replay of the saved answers, three small corrections of the snippet (its key, its outer characters, the form of a number) stored 21 more right kit fields for A (269 to 290 of 396), with 3 more wrong values below 0.8 and none at 0.8 or more. This is development evidence, and it changes a rule of D80, so it needs its own issue.
6. **The PDF renderer was not safe for two threads** (issue #133). Pull request #134 corrected it: every PDFium call now holds one lock, and the model call is outside it. This branch holds that correction through the merge of `main`. The reader as a whole is still not safe for several threads (see "The combined call", point 4).

## How to reproduce

- **In git (CI, no key):** `tests/test_evaluation_classification.py` (the confusion table, a failure against an abstention, old reports), `tests/test_omni_combined.py` (the prompt `v2`, how `classify` ended, the combined call with a stub of the model, the default request of #18 byte for byte), `tests/test_c1_dataset.py` (the set and its generator, byte for byte).
- **The fixture reader on C1, no key:** `cd backend && uv run python -m app.docintel.evaluate --reader fixture --set c1`
- **A live measure of a configuration:** `cd backend && uv run --env-file ../.env python -m app.docintel.evaluate --reader omni --runs 3 --set c1` for A; add `--omni classify_prompt=v2` for B, and `--omni combined=on` too for C. Without `--set` for the kit.
- **Not in git:** the protocol, the runner with its request counter, the 24 run reports, the 750 raw answers and the scripts of the replays. They are on Nikola's machine in `backend/.dev-data/issue21/`.
