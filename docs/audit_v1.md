# Audit record (v1): state after Phase 1

This file records the state of RemitProof after the Phase 1 soundness work. The v0 reference is `docs/audit_baseline.md`.

All figures are computed on the 80-receipt synthetic corpus in `data/`. That corpus is a regression fixture. It was written together with the verifier's lexical rules, so no figure here is evidence of how the system behaves on text it was not written against.

## What changed

| Finding | State at v0 | State at v1 |
| --- | --- | --- |
| F1. The model adds nothing on this corpus | Measured | Unchanged. Still true. |
| F2. An unread instruction could authorize the wrong invoices | 3 probes failing | Closed for the three recorded wordings. An email that names an invoice or credit in a clause the reader cannot classify sends the payment to review with reason `unread_instruction`. |
| F2 residual. A fully classified sentence that is classified wrongly | 1 probe failing | Open. Still 1 probe failing. Not addressed in Phase 1. |
| F3. Uniqueness was claimed on a truncated search | 2 probes failing | Closed. Uniqueness is decided over every ranked invoice and credit, not the capped prompt view. When retrieval drops an email or a strongly indicated customer, or a customer has more than 16 eligible invoices or more than 3 eligible credits, the answer is review with reason `search_incomplete`. |
| F4. Authorization depended on which customer was proposed | 2 probes failing | Closed. A payment resolves only if exactly one allocation is authorizable and the proposal names it. Otherwise the reason is `multiple_authorizable_allocations`. |

Two citation rules were removed from the gate: a selected credit no longer has to be repeated in the citation list, and an email from a trusted sender counts whether or not the proposal cited it.

## Measured figures

Scope: the 30 truth-labelled exceptions that the rules-only baseline does not resolve. 18 of them should be resolved. 12 should go to human review.

| System | Correct resolutions | Wrong automatic resolutions | Correct abstentions | False escalations |
| --- | --- | --- | --- | --- |
| Rules only | 0 | 0 | 12 | 18 |
| Model proposal alone (forced to answer) | 12 | 18 | 0 | 0 |
| Published pipeline at v0 (snapshot in `results/`, not regenerated) | 9 | 0 | 12 | 9 |
| Stored proposals replayed through the v1 pipeline | 12 | 0 | 12 | 6 |
| Verifier only: no model | 18 | 0 | 12 | 0 |

Sources: rows 2 and 3 are in `results/metrics.json`. Rows 1, 4 and 5 are in `audit/v1/verifier_only_baseline.json`, written by `backend/scripts/audit_baseline.py`.

Over all 80 receipts the v1 replay gives 50 normal matches, 12 resolutions and 18 reviews. At v0 it was 50, 9 and 21.

The three new resolutions are `PAY_057`, `PAY_063` and `PAY_068`. In each, the stored proposal already named the correct customer, invoices and credit. It was refused only because it did not repeat the credit in its citation list.

The six remaining false escalations are `PAY_053`, `PAY_064`, `PAY_066`, `PAY_072`, `PAY_078` and `PAY_080`. In each, the stored proposal names a customer, an invoice set or a credit set that differs from the truth label, and the checks refuse it. The verifier-only system resolves all six correctly.

## How much this shows

Uncertainty: 0 wrong in 12 automatic resolutions gives a one-sided 95% upper bound of 22.1% on the wrong-resolution rate. 12 correct in 18 gives a 95% Wilson interval of 43.7% to 83.7% on coverage. For the verifier-only system, 0 wrong in 18 gives an upper bound of 15.3%.

The move from 9 to 12 is three payments on one fixture. The v0 interval (29.0% to 71.0%) and the v1 interval overlap. It is not evidence of a general improvement.

The stored proposals come from a model whose identity is not verified.

The new rules cost nothing on this corpus: no legacy email contains an unread ID, no legacy payment has an incomplete search, and no legacy payment has two authorizable allocations. Their cost on other text is not measured here.

## What this record does not show

- Behaviour on remittance text written by anyone other than the author of the verifier.
- Behaviour with a live model. No identity-verified model run is recorded.
- Behaviour on ledgers where payments share customers. No two payments in the corpus do.
- How often the unread-instruction rule sends a readable, harmless email to review.
- Anything about a sentence the reader classifies with confidence and gets wrong.

## Reproducing this file

| Check | Command |
| --- | --- |
| Frozen inputs are unchanged | `python backend/scripts/freeze_manifest.py --check` |
| v1 report matches a fresh run | `python backend/scripts/audit_baseline.py --check` |
| v0 report is kept | `python -m pytest -q backend/tests/test_audit_baseline.py -k v0_report` |
| The open probe fails for the documented reason | `python -m pytest -q backend/tests/test_soundness_probes.py --runxfail` |
| Full suite | `python -m pytest -q backend/tests` |

Expected at this record: 60 frozen files, the report matches, 1 test passes for the v0 report, 1 probe fails and 13 tests pass under `--runxfail`, and the full suite reports 430 passed and 1 expected failure.
