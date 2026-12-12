# RemitProof verification record

12 December 2026 · [checked] Reviewed commit `a1c460cbe4c94de7db45e84efb4fd5f3fc995b40` on rp/RP-506. This record distinguishes GitHub results, local checks and checks still to run. The review used public fixtures and no live model.

## What ran on GitHub

[checked] [Workflow 48766379015](https://github.com/Prithvi8706/RemitProof/actions/runs/48766379015) ran on this exact commit. The job metadata and selected original log lines are in CI-evidence.json.

| Job | Measured result |
|---|---|
| [Python 3.9.25](https://github.com/Prithvi8706/RemitProof/actions/runs/48766379015/job/149919035829) | [checked] 760 passed, 1 xfailed, 1 warning in 74.10 s |
| [Python 3.13.18](https://github.com/Prithvi8706/RemitProof/actions/runs/48766379015/job/149919035913) | [checked] 760 passed, 1 xfailed, 1 warning in 40.37 s |
| [Node 24](https://github.com/Prithvi8706/RemitProof/actions/runs/48766379015/job/149919035332) | [checked] Frontend job successful |

[checked] Both backend jobs installed from the hash-locked development file, checked dependencies, then ran `python -m pytest -q backend/tests`. The logs show pytest 8.3.5, Hypothesis 6.141.1 and OR-Tools 9.15.6755. The warning is the known `asyncio_default_fixture_loop_scope` option at backend/pytest.ini:4, acknowledged in IMPLEMENTER_RULES:82. The sole explicit xfail marker I found is the strict F2 probe at tests/test_soundness_probes.py:229.

[checked] The ordinary suite includes the RP-205 repeatability test at tests/test_remitbench_expand.py:93-107. It checks two generated trees against the pin and a different seed against inequality. Both matrices therefore exercise this pin. The suite includes the unmodified differential file with its unconditional CP-SAT import. The CI log gives aggregate counts only. It does not show a standalone 14-test invocation or the injected defect. The two baseline CLI checks below were run separately.

## What ran in review

[checked] Compared 201 downloaded files with their Git tree blob IDs, including all backend app and test files, the benchmark package, the two check scripts and the frozen inputs. This was a partial snapshot. On Python 3.12.16 from its root, both commands exited zero.

| Command | Local observation |
|---|---|
| `python -B backend/scripts/freeze_manifest.py --check` | [checked] All 60 frozen files matched audit/v0/frozen_inputs.json. |
| `python -B backend/scripts/audit_baseline.py --check` | [checked] A fresh verifier-only run matched audit/v1/verifier_only_baseline.json. |

[checked] For the defective solver I repeated the specified one-minor-unit changes in an isolated module. These local checks used Hypothesis 6.130.5. CP-SAT was unavailable here. They provide independent evidence about the fault while the locked mutation remains open.

| RP-506 case | Local result with injection |
|---|---|
| Generated ledgers | [checked] All 300 draws agreed across solver, enumerator and brute force. The limited verdict agreed as well. |
| 60 larger ledgers | [checked] Seed 18 was the only change to the limited verdict. The ordinary solver completed with one allocation at 51,316.82. The modified solver also returned 51,316.81 for that same payment, stopping at two. Counts moved from 38 unique and 22 ambiguous to 37 and 23. |
| Adversarial families | [checked] Mismatches against the brute-force sets were 3/18 for equal amounts, 3/14 for sums of others, 26/28 for one minor unit apart and 0/14 for credits equal to differences. |

### Reproducible outstanding check

Use the existing hash-locked environments from a clean checkout of the commit above. Use a separate, clean checkout of RP-506. From its root point these commands to the script in this documentation directory in the dev checkout.

```sh
python3.9 -B /path/to/verify_rp506.py
python3.13 -B /path/to/verify_rp506.py
```

[checked] The supplied script checks the commit, clean status, interpreter family and three dependency versions. It copies tracked Python files, pytest configuration and public examples into a temporary directory. It requires 14 passing differential cases and one passing RP-205 pin test before injecting the defect into the temporary solver. It checks the six mutated outcomes by test name and failure location. Expect failures for test 9 and three families of test 10, with test 8 and the remaining family passing. The script exits successfully only for that pattern and rechecks the original checkout. Retain the terminal transcript. Install nothing.

[checked] I checked Python 3.9 syntax, both source digests and the exact mutation anchors. I exercised its result parser with synthetic XML including a wrong failure location that it rejected. No locked end-to-end run of this script is claimed.

## Additional checks

[checked] The checks below use source inspection and direct calls on public examples in temporary directories. They do not replace owner review or certify branch acceptance.

| Task | Evidence |
|---|---|
| RP-201 | [checked] All three example byte counts and SHA-256 values matched section 6.3. The three model field orders match section 5. Dumping preserves field order, writing uses bytes. No remitbench reference anywhere in backend/app. |
| RP-204 | [checked] Each adapter function has one return. The sole gold mention is in the docstring. No reverse import. |
| RP-205 | [checked] No forbidden random, clock or UUID imports. Output validation at expand.py:342 precedes write_case at 349. No gold allocation exceeded the linked invoice cap across the 20 expanded public examples. This says nothing about private labels. |
| RP-207 | [checked] On a disposable source copy, test 6 failed on a synthetic matching sentence. The scanner identified review-sentinel.md. The real post-seal check remains with the owner. |
| RP-208 | [checked] The first kappa example gives (0.7 − 0.5) / (1 − 0.5) = 0.4. The blind command wrote three files outside the repo. Each had an empty label rationale and no gold object. |
| RP-304 | [checked] The decision tests the proposal against valid allocations. The investigator receives the prompt bundle. The acceptance rule itself does not inspect email, payer or narration. Test 2 yielded wrong_allocation on EX02 as intended. |
| RP-305 | [checked] recorder.py:31-62 writes the manifest last. Two verifier-only passes on the expanded examples agreed with no differing cases. The sample manifest contained no case IDs. The owner still runs the CLI and reviews the manifest before H-302. Keep case IDs out of caller-provided provenance. |
| RP-306 | [checked] Six discordant cases in one direction give 2/64 = 0.03125. The first Holm adjustment is 3 × 0.03125 = 0.09375. Recreated the pinned report and Markdown. The first table is explicitly labelled exceptions, with 20 cases on these examples. |
| RP-505 | [checked] From f789676 to 0335431 the development lock gained 181 lines, lost none and added 10 packages. The existing typing-extensions dependency comment gained ortools. First five lines unchanged. One colorama 0.4.6 entry remains. Runtime lock SHA-256 was unchanged at `05bed7eb52be4cc174c614fc7c16d5beb69743b1432bb23a2a8b08b6238a2c4e`. Prithvi retains review of the [actual diff](https://github.com/Prithvi8706/RemitProof/compare/f789676...0335431). |
