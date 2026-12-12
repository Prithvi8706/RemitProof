# Four corrective contracts | Owner review required

[checked] Proposals arising from the code review. The IDs below are proposed and absent from the supplied index. These are new tasks, not edits to earlier commits. They start after RP-603 to preserve the existing suite line. Keep H-205 on hold until the benchmark corrections are decided and verified. A decision to insert earlier work requires re-derivation per DEPENDENCY_GRAPH:48. No builder authorization is granted here.

## Shared execution contract

Each card incorporates this section. Start from the accepted predecessor specified on the card with a clean tree. Confirm the predecessor SHA and its measured suite pair against its signed report. Run `python -m pytest -q backend/tests`, `python backend/scripts/freeze_manifest.py --check` and `python backend/scripts/audit_baseline.py --check` before and after, under both pinned interpreter environments. Both checks exit zero. Stop on an unlisted edit, failed prerequisite, changed existing test or fixture pin, unexpected result or dependency. Apply R-01 through R-16. Work in order. No new dependency, no edits to the ledger, no live or sealed records. Report SHA, changed paths, actual counts, exact failures and reviewer checks. All changes are proposals until separately accepted and dry-run.

[checked] Suite arithmetic is a design constraint, not a run. RP-603 pins 914 passed and 10 xfailed. Each named new test below is one unparameterized function. With no other edits the four deltas are +1, +2, +3 and +1 passed. Expected failures never change. Conditional end pairs are 915/10, 917/10, 920/10 and 921/10. Require measured confirmation on the actual line before marking READY.

## RP-509 | Exact conversion without integer text

**Start** on the owner-approved guide and spec revision directly atop RP-603, after proving it has the same suite and code. If those documents remain external, start on RP-603 itself. Architect review, authorization-critical. [checked] RP-501 sections 6.1 and 6.2 accept general integers. `backend/app/solver/minor_units.py:36` fails for `10**4300` on the checked default interpreters. No production failure for a normally validated payment was established.

**Scope and behavior.** Edit only the construction of `digits` inside `from_minor_units` in that module and append the test below to `backend/tests/test_solver_problem.py`. Obtain the unsigned decimal digits from `Decimal(abs(minor)).as_tuple().digits`, which converts the integer exactly. Keep the existing tuple construction, sign, exponent, input checks and round trip. No text conversion of the large integer, decimal scaling arithmetic or change to interpreter settings. Keep all other solver logic unchanged.

**Verification.** Add `test_minor_units_round_trip_beyond_the_integer_text_limit`. Under local decimal precision 5 check both signs of `10**4300`, the matching signed decimals constructed from strings `1E+4298` and `-1E+4298`, exact equality in both directions and exponent -2. Run `python -m pytest -q backend/tests/test_solver_problem.py backend/tests/test_solver_search.py backend/tests/test_solver_solution_limit.py backend/tests/test_solver_node_budget.py backend/tests/test_solver_differential.py`. All pass. Reviewer checks DD-15 and INV-01, repeats the failing old case and confirms the old code fails on a default limited interpreter. This changes a mutation target. The owner refreshes the report and triage at H-601 as RP-603 section 14 requires. Do not touch the report here.

## RP-209 | Enforce the credit cap in benchmark truth

**Start** after RP-509, before H-205. Architect and owner. Benchmark only. [checked] RP-202 as written permits cross-invoice offsets. The following replaces its allocation definition and algorithm prospectively. [checked] Prithvi approved the per-invoice rule on 12 December 2026. The owner still controls scheduling. Review existing seeds for affected labels and send disputed cases back for blind adjudication. Never relabel automatically.

**Scope.** `backend/remitbench/oracle.py`, `backend/tests/test_remitbench_oracle.py`, `backend/tests/test_remitbench_validate.py` only. At oracle.py:85 before insertion, apply the filter below independently. In the test-only `_naive` helper before accepting the net, independently check each chosen invoice using Decimal sums of linked picked credits with Decimal zero. Keep every existing assertion, generation draw and threshold unchanged. Do not import production eligibility, solver or enumeration code into the oracle. Do not change the validator, pipeline, prompt or any label file.

### 6.1 Oracle

`minor_units(amount)` returns `int(amount * 100)`. Amounts have at most two decimals by model validation.

`eligible_invoices(case)`: the case's invoices, in case order, with all of: `status == "open"`, `allocated_payment_id is None`, `currency == case.payment.currency`, `issue_date <= case.payment.date`.

`eligible_credits(case)`: the case's credits, in case order, with all of: `status == "valid"`, `consumed_by_payment_id is None`, `currency == case.payment.currency`.

`valid_allocations(case)` returns every triple `(customer_id, invoice_ids, credit_ids)` such that:

- the invoices are a non-empty set of eligible invoices of that one customer;
- the credits are a set, possibly empty, of eligible credits of the same customer, each linked (`credit.invoice_id`) to one of the chosen invoices;
- for each selected invoice, the sum of selected credits linked to that invoice is at most its amount, in integer minor units. Equality is allowed. A credit cannot offset a different invoice.
- sum of invoice amounts minus sum of credit amounts equals the payment amount exactly.

`invoice_ids` and `credit_ids` are tuples in ascending ID order. The returned list is sorted. Each allocation appears once.

If any customer has more than `ORACLE_INVOICE_LIMIT` eligible invoices, it raises `OracleLimitExceeded(f"customer {customer_id} has {n} eligible invoices; the limit is {ORACLE_INVOICE_LIMIT}")`. Customers are visited in ascending ID order, so the first such customer is named.

## 8. Algorithm

Oracle, per customer, in integer minor units:

```
target        = minor_units(payment.amount)
invoices      = eligible invoices of this customer, ascending invoice_id
credits       = eligible credits of this customer whose invoice_id is one of `invoices`, ascending credit_id
credit_total  = sum of those credit amounts

walk(index, chosen, total):
    if total - credit_total > target: return            # no credit set can bring it back down
    if index == len(invoices):
        if chosen is empty or total < target: return
        usable = credits linked to a chosen invoice
        for each subset of `usable` whose amounts sum to (total - target):
            if any chosen invoice has linked selected credits above its amount: continue
            emit (customer_id, ids of chosen, ids of the subset)
        return
    walk(index + 1, chosen + [invoices[index]], total + amount(invoices[index]))
    walk(index + 1, chosen, total)
```

Credit subsets: depth-first over `usable` in order, adding a credit only if its amount is at most the amount still needed, emitting when the amount still needed is 0. When `total == target` this emits the empty set once.

The pruning step is sound because all amounts are positive. Worst case is exponential in the number of invoices. That is why the limit exists.

**Tests.** Append `test_linked_credit_total_cannot_offset_another_invoice` to the oracle tests. Use EX03-derived eligible invoices 10 and 100 of the same customer, link both credits of 6 and 4 to the first, pay 100. Require both the bare second invoice and the pair net of both credits. Increase 4 to 5 and set payment to 99. Require no allocation. Compare oracle and naive results in both cases. Append `test_overcredited_label_and_review_families` to the validation tests. For 10 and 100, payment 90, first-invoice credit 20, label both with that credit. Require only V202. On the same records require V203 for ambiguous_allocation and no issue for amount_mismatch. Keep identifiers, reference integrity and gold shape valid in every case.

**Verification.** Run `python -m pytest -q backend/tests -k remitbench`. Include RP-204, 205, 206, 302, 304, 305 and 306 regression checks in the full run. Require no changed example hash. The generated 60-ledger control must still compare against the independent test oracle. Review the six differences reported in the scratch analysis. Apply the approved cap to selected credits only. Do not discard a case because it contains an unused oversized credit. Use the separate credit clarification in Benchmark-amendments.md. Return affected existing labels for blind adjudication and record the outcome. Check author and model instructions for equivalent rule disclosure before pre-registration. If the rules themselves change, reapprove the guide and benchmark prompt together and re-pin both. No such rewrite is authorized by this card.

## RP-210 | Deterministic expansion with finite ID spaces

**Start** after RP-209, before H-205. Architect review. [checked] `backend/remitbench/expand.py:88-106,209-223,285-307`. Only that file and `backend/tests/test_remitbench_expand.py` may change. Keep all public signatures and operator ordering. Add private `_IdSpaceExhausted` and `_first_free_id(template, taken)` for the fallback. The helper returns the string without mutating `taken`. Its caller reserves it once. These are the full revised sections.

### 6.2 `rename_map(case, key)` and `apply_rename(case, mapping)`

`rename_map`: start with `taken` = the case-folded set of all record IDs. For each ID in `record_ids` order: skip it if it has no digit. Otherwise, with `attempt` starting at 0, build a candidate by replacing each digit character at string position `position` with `str(draw(f"{key}:{old}:{attempt}:{position}", 10))` and keeping every other character. If the case-folded candidate is in `taken`, add 1 to `attempt` and build again. Otherwise add it to `taken` and map the old ID to it. Use the finite fallback below if needed. A failure discards the whole mapping.

`apply_rename` works on `case.model_dump(mode="json")` and returns the dictionary. With an empty mapping it returns the dump unchanged. Otherwise, with `pattern = _token_pattern(list(mapping))`:

- Identifier fields are replaced by exact lookup (`mapping.get(value, value)`, `None` stays `None`): every payment's `payment_id` and `allocated_customer_id`; customer `customer_id`; invoice `invoice_id`, `customer_id`, `allocated_payment_id`; credit `credit_id`, `customer_id`, `invoice_id`, `consumed_by_payment_id`; email `email_id`, `customer_id`; gold `customer_id`, every entry of `invoice_ids` and `credit_ids`.
- Text fields are rewritten with one `pattern.sub`, replacing each match by its mapped value: every payment's `remittance_reference` and `bank_reference`; invoice `description`; credit `reason`; email `subject` and `body`; gold `rationale`.

One substitution pass per text. Never apply the mapping pair by pair: a new ID can equal another old ID.

**Finite fallback shared with 6.6.** For each new ID try the existing keys for attempts 0 through `len(taken)` inclusive, with that length fixed at the start of the ID. On continued collision, enumerate candidate digit strings lexicographically with leading zeros, substituting them left to right in the original digit positions. For a digitless invoice template enumerate suffixes 1000 through 9999 instead. Stop at the first case-folded unused value. Check at most `len(taken) + 1` distinct fallback candidates or the whole finite space, whichever ends first. Each candidate has the same shape and a distinct folded name, so a longer scan cannot be necessary. If exhausted, raise the private `_IdSpaceExhausted(ValueError)` with text `identifier space exhausted`. Only the variant entry points catch this exception, returning `None` for the affected variant. Do not catch other validation errors. Do not emit a partial variant.

### 6.4 `resample(original, index, S)`

If `has_partial_mentions(original)`: return `None`. Otherwise `key = f"{S}:{original.seed_id}:resample:{index}"` and return `_finish(apply_rename(original, rename_map(original, key)), original, "resample", index, "resample_ids", S)`. If `rename_map` raises `_IdSpaceExhausted`, return `None`.

### 6.6 `noise_distractors(original, S)`

1. `key = f"{S}:{original.seed_id}:noise:1"`.
2. `customer_id = _target_customer(original)`: the gold customer for an `allocate` label, else the customer of the first invoice in case order. If the number of `eligible_invoices(original)` of that customer plus `DISTRACTOR_COUNT` is greater than `ORACLE_INVOICE_LIMIT`, return `None`: the ledger is already large, and the padded one could not be checked.
3. `own` = that customer's invoices, ascending invoice ID. `taken` = case-folded set of `record_ids(original)`.
4. `floor = minor_units(payment.amount) + sum of minor_units(c.amount) for c in eligible_credits(original)`.
5. For `number` in `range(DISTRACTOR_COUNT)` build an `Invoice` with:
   - `amount`: `Decimal(floor + 100 * (1 + draw(f"{key}:amount:{number}", 5000))) / 100`
   - `issue_date`: `payment.date - timedelta(days=1 + draw(f"{key}:date:{number}", 60))`
   - `due_date`: `issue_date + timedelta(days=30)`
   - `invoice_id`: `_new_invoice_id(own[0].invoice_id, taken, f"{key}:id:{number}")`
   - `description`: `own[draw(f"{key}:description:{number}", len(own))].description`
   - `customer_id`, and `currency = payment.currency`. Status stays the default `open`.
6. `padded` = the original with those eight invoices appended. If `valid_allocations(padded) != valid_allocations(original)` raise `ValueError(f"{original.case_id}: distractors changed the exact allocations")`.
7. Dump `padded`, `_reorder(data, key)`, return `_finish(data, original, "noise", 1, "noise_distractors", S)`.

`_new_invoice_id(template, taken, key)`: with `attempt` from 0: if the template has a digit, the candidate replaces each digit at `position` by `str(draw(f"{key}:{attempt}:{position}", 10))`; otherwise the candidate is `f"{template}-{draw(f'{key}:{attempt}', 9000) + 1000}"`. If the case-folded candidate is in `taken`, try the next attempt. Otherwise add it to `taken` and return it. Use the finite fallback of section 6.2. If the helper raises `_IdSpaceExhausted`, discard all additions and return `None` from `noise_distractors`. Note the key layout differs from `rename_map`: here it is `key:attempt:position`.

Each added amount is at least one whole currency unit above the payment plus every eligible credit. That is why step 6 can never fail on a valid seed. It is checked anyway.

### 6.7 `twin_ambiguous(original, S)`

1. If the label is not `allocate`: return `None`.
2. `ids = record_ids(original)`; `pieces` = sorted set of all IDs and all their fragments. If `_token_pattern(pieces).search(original.payment.bank_reference)`: return `None`. A bank reference that names a record is an instruction the twin could not remove.
3. `key = f"{S}:{original.seed_id}:twin:0"`.
4. `stripped` = the original with `emails=[]` and the payment's `remittance_reference=""`.
5. If `len(valid_allocations(stripped)) >= 2`: operator `twin_no_remittance`, rationale `TWIN_RATIONALE_NO_REMITTANCE`.
6. Otherwise operator `twin_competitor`, rationale `TWIN_RATIONALE_COMPETITOR`, and:
   - `target = minor_units(payment.amount)`; `single` = the gold label has exactly one invoice and no credit.
   - If `single and target < 2`: return `None`.
   - `amounts = [target // 2, target - target // 2]` if `single`, else `[target]`.
   - `own` = the gold customer's invoices, ascending ID. `taken` = case-folded `ids`.
   - If the eligible invoice count for the gold customer plus `len(amounts)` would exceed `ORACLE_INVOICE_LIMIT`, return `None`. If any requested ID raises `_IdSpaceExhausted`, discard the additions and return `None`.
   - For each `(number, amount)` add a copy of `own[0]` with: `invoice_id = _new_invoice_id(own[0].invoice_id, taken, f"{key}:id:{number}")`, `amount = Decimal(amount) / 100`, `currency = payment.currency`, `status = "open"`, `allocated_payment_id = None`, `issue_date = min(own[0].issue_date, payment.date)`.
   - Append them to `stripped`'s invoices. If fewer than 2 exact allocations exist now, raise `ValueError(f"{original.case_id}: the competitor did not create a second exact allocation")`.
7. Dump `stripped`; replace `gold` with the JSON dump of `Gold(decision="review", review_family="ambiguous_allocation", rationale=rationale)`; return `_finish(data, original, "twin", 0, operator, S)`.

Why two halves for a single-invoice label: one new invoice of the full amount would be a duplicate of the labelled one in everything but its ID. Two halves are a different shape.

**Tests.** Append the following unparameterized functions in the named test file.

1. `test_identifier_capacity_and_fallback`. EX02 with INV0 through INV2 cannot fit eight new names. Require no distractor. Use a fabricated seed with exactly INV0 through INV5 as its invoice IDs and no partial mentions for a resample whose six replacements have only four free names. Require no resample. With a draw stub returning zero, INV0 taken and INV1 free, require the first unused fallback INV1. Use a digitless template with all suffixes occupied and check the private exhaustion error. No timing assertion.
2. `test_competitor_uses_payment_currency`. Add an earlier-sorting AAAA USD invoice to EX03. Require a competitor in INR, at least two allocations, no validation issues and an unchanged original.
3. `test_competitor_respects_oracle_capacity`. Extend EX03 to 24 eligible invoices with individually impossible large distractors. Require no new competitor. Repeat at 23 and require the one-invoice competitor. Check the two-half case separately inside the same function at 23 eligible invoices and require no twin. Use a single exact invoice plus oversized fillers, with no existing second solution and no record ID in the bank reference.

**Verification.** Run `python -m pytest -q backend/tests/test_remitbench_expand.py backend/tests/test_remitbench_seal.py`. Require the existing example tree and commitment hashes printed in Benchmark-amendments.md. No automatic pin changes. Review the skipped-variant list on examples. For real work the owner must record skipped kinds by seed privately before sealing and include aggregate denominators. No change to amount spelling or fiscal-looking digit handling.

## RP-309 | Large discordant counts

**Start** after RP-210. Architect review. [checked] `backend/remitbench/stats.py:79-86` overflows on nonnegative counts within the stated domain. Edit only its final probability expression and append one test to `backend/tests/test_remitbench_stats.py`.

### 6.6 `mcnemar_exact(b, c)`

Reject a negative count with `ValueError("discordant counts must not be negative")`. Let `total = b + c`. Return `1.0` for total zero. Otherwise sum the binomial coefficients from zero through `min(b, c)` inclusive into the integer `tail`. Return `min(1.0, (2 * tail) / (2 ** total))`. Both operands stay integers up to the division. The final return is a floating-point probability. This is a two-sided exact binomial test at probability one half.

**Verification.** Add `test_mcnemar_large_discordant_counts`. Assert (512,512) returns 1.0 and (0,1024) and its reverse return exactly `2.0 ** -1023` from the binomial formula. Require symmetry on (501,523) and a value strictly between 0 and 1. Run `python -m pytest -q backend/tests/test_remitbench_stats.py backend/tests/test_remitbench_report.py`. Preserve report hashes and Holm ordering. Reproduce the old overflow and check both new tail boundaries independently.
