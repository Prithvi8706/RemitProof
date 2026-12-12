# RemitProof research contracts

[checked] These documents target [RP-506 at a1c460c](https://github.com/Prithvi8706/RemitProof/tree/a1c460cbe4c94de7db45e84efb4fd5f3fc995b40). Source paths, line numbers and test counts refer to that snapshot. Use its [specification](https://github.com/Prithvi8706/RemitProof/tree/a1c460cbe4c94de7db45e84efb4fd5f3fc995b40/spec) for prerequisites.

## Search

[checked] [RP-507](../../../spec/tasks/RP-507.md) is the canonical solver handoff. [DD-06](../../../spec/DESIGN_DECISIONS.md) describes both review fallbacks. The owner chose both behaviours. Owner review of the revised record and the implementation remains open. The 2,000,000-node budget is shared across customers. Finding a 2,049th allocation also stops search. Both outcomes require human review and expose no partial list.

[checked] Test 9 now includes a complete retrieved proof set with 50 customers. This preserves 21 new tests and the planned transition from 760 to 781 passes with one expected failure. The target is unverified until implementation. The downstream suite totals in RP-508, RP-601, RP-604, RP-606, RP-605 and RP-603 stay unchanged for this amendment.

## Benchmark

- [Author guide](AUTHORING_GUIDE.md) and [RP-203 sections 6.2 and 14](../../../spec/tasks/RP-203.md) give the revised fictional-domain protocol. Keep sender-intent notes outside the repository and blind files.
- [Benchmark amendments](Benchmark-amendments.md) cover the separate credit clarification and RP-205 through RP-207. Verify consistent instructions for labellers and the baseline model before running comparisons.
- [Corrective contracts](Corrective-contracts.md) propose fixes for integer conversion, linked credits, expansion and statistical calculations. Scheduling remains provisional.
- [RP-308](../../../spec/tasks/RP-308.md) proposes agreement and conformal abstention as benchmark comparisons. They have no authorization role.

## Verification

[checked] [Verification results](Verification.md) distinguish the [CI observations](CI-evidence.json) from local checks. The [offline replay](verify_rp506.py) still needs the locked Python environments. The normal CI runs cover the unmodified solver.

## Contract review results

[checked] These are code-review verdicts. Check completion, formal acceptance and owner decisions are separate. The four corrective contracts are proposed follow-ups. The verdicts refer to the named commits on the research branches.

| Task and commit | Verdict | Evidence and action |
|---|---|---|
| RP-501 · 05cfd38 | **ACCEPT WITH CHANGE** | [checked] DD-15, INV-01. Integer coefficient and divisibility checks, equality-inclusive credit cap and eligibility reuse are sound at app/solver/minor_units.py:9-29 and problem.py:42-90. At minor_units.py:36 the string conversion rejects a valid large integer, including through the line 27 round trip. Use RP-509. **No change to RP-502 through RP-504**. Their integer interface, ordering and stop logic stay intact. |
| RP-502 · d654661 | **ACCEPT** | [checked] app/solver/branch_and_bound.py:37,43,45 matches sections 8.3 and 8.4. Prithvi retains the independent derivation and acceptance. |
| RP-503 · 1b5b3f5 | **ACCEPT** | [checked] DD-16 and INV-06. The stop follows recording at branch_and_bound.py:54-58. The precondition at 73-74 and the handler at 81-85 cover all groups. The option order and earlier comparisons are unchanged. A stopped prefix is sorted and cannot be reported complete. |
| RP-504 · f789676 | **ACCEPT** | [checked] INV-06/12. branch_and_bound.py:52-54 checks before counting, 91-98 shares the counter and catches only the private stop. Calling the exception superclass at **30** (29 is the signature) preserves the exception argument and has no effect on status. |
| RP-506 · a1c460c | **ACCEPT** | [checked] Test-only DD-16 implementation. tests/cpsat_oracle.py:54-96 builds separate customer models from the records, links and caps credits, requires a nonempty exact allocation. Lines 138-172 exclude the entire first assignment, require a proven infeasible second solve for uniqueness and preserve uncertainty elsewhere. Two actual witnesses suffice for ambiguity. tests/test_solver_differential.py:210-218 uses the last of the selected prefix. Full independent CP-SAT rerun remains open. |
| RP-106 · 369237b | **ACCEPT** | [checked] INV-06/16. tests/test_search_properties.py:45-102 independently enumerates sets with integer cents and checks linked totals. Service imports at 9-11 are used by the surrounding comparisons. Constructor keywords at 23-26 and fixture helpers at **214-238** keep hand cases isolated. |
| RP-202 · cecc77e | **ACCEPT WITH CHANGE** | [checked] remitbench/oracle.py:83-91 follows the literal section 6.1, as does tests/test_remitbench_oracle.py:45-73. Both allow excess credits to spill onto another invoice. This is an unintended benchmark definition gap under DD-26. [RP-209](../../../spec/tasks/RP-209.md) proposes limiting selected credits to their own invoice amount, with equality allowed. Obtain written owner acceptance of the contract before implementation. validate.py:191-192 uses only location and type for schema errors. |
| RP-205 · 2d9d8b4 | **ACCEPT WITH CHANGE** | [checked] DD-26. remitbench/expand.py:95-105 and 211-223 can retry forever. Lines 285-307 can copy the wrong currency or cross the oracle limit. RP-210 addresses these separately from the two formatting decisions. Lines 342-349 validate before writing. |
| RP-301 · 48cb406 | **ACCEPT WITH CHANGE** | [checked] Seed resampling at remitbench/stats.py:115-135 and both interval methods agree with the intended statistics. Line 86 and contract 6.6 convert a large power of two to float before division. Reproduced overflow at 512 versus 512. Apply RP-309. |
| RP-302 · 7580522 | **ACCEPT** | [checked] DD-27. remitbench/scoring.py:13-26 classifies allocation on a review label as wrong. systems.py:57-61 allocates only on matched_normally. tests/test_remitbench_scoring.py:134-146 checks all four null proportions as required by section 9. Section 12 row 7 understates the number. Keep the stronger assertions. |
| RP-303 · 2e00c8b | **ACCEPT** | [checked] DD-25/27. remitbench/baselines.py:72-80 closes the response correctly. Lines 87-145 restrict the request to input fields, handle failures as review, and leave proposals unchecked. Prompt has no worked case. Prompt pin matches. A changed benchmark rule requires a separate fairness check. |
