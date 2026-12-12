# Before inviting authors

[checked] On 12 December 2026 Prithvi approved the revised author guide, fictional domains, separate sender intent and the per-invoice credit rule. The approved guide is byte-identical to the previous review copy. The repository still contains the prior guide and the uncapped benchmark oracle. Use the approved guide with the credit clarification below for recruitment. Hold final label acceptance until validation enforces the approved rule.

### Credit clarification for authors and both labellers

Use a credit note only against its own invoice. Add together the credit notes you use on each invoice. They may cover the invoice exactly. They cannot exceed it or reduce another invoice. If a proposed allocation breaks this rule, consider the other valid allocations before deciding whether to post or review.

[checked] This is a separate application of the newly approved rule. It leaves the approved guide hash intact. Give everyone the same clarification before labelling. Keep records with unused excess credit available. Reject the invalid selection only. Revalidate existing labels and return affected seeds for blind adjudication. Preserve originals, and log label changes before sealing. No private seed was inspected. Check the model-facing instructions for comparable policy disclosure before H-301. Any revised prompt or merged guide needs a new pin and owner approval.

## RP-203 | Record sender intent separately

[checked] In `backend/app/utils/remittance_semantics.py:156-168,171-201`, relationship evidence depends on the normalized domain and the supplied customer names. The separate `example.test` fixture path is outside the guide. This check concerns relationship assertions. It does not authenticate email. The old guide at line 66 leaves the organisation behind each fictional domain implicit.

**Approved protocol.** Keep the author's invented domain. Collect sender intent separately before validation, with no feedback from the reader. The owner records the author’s organisation or unknown for each email ID, freezes this sidecar by seed and keeps it outside the repo, the blind packet, model prompts and all scoring inputs. The second labeller sees the ordinary case alone. Resolve disagreements through the same blind adjudication process. If a different domain would make the software succeed, leave the original alone. Any later aggregate analysis of alignment must be preregistered and performed by the owner under the sealed protocol.

[checked] Trade-off against rule 2 and reviewer check 2. Authors still invent names naturally and never learn how to trigger trust. Consistency and the note cost a little time. Free choice still affects the measured reader result, so report this as a source of variation. The literal ban already overlaps the suffix and everyday words such as “bank” and “company”. The replacement check permits those words and prohibits disclosure of mechanics. Prithvi approved this guide and sender policy. The measured pin identifies that approved file.

## Filling in the fields

- **IDs.** Use the numbering style of a real business you know. Every ID must be unique within the seed and at least four characters long. When a message refers to a record, write the ID in full exactly as it appears in the ledger at least once. After that you may shorten it the way people do.
- **`bank_reference`.** Only the bank's own reference for the transfer, such as a UTR number. Never an invoice number.
- **`remittance_reference`.** Whatever the payer typed in the narration or remarks field. Leave it empty if they typed nothing.
- **`payer_name`.** As a bank statement would show it. It does not have to match the customer's legal name.
- **Emails.** `sender` is an email address. `customer_id` is the customer whose correspondence file the email sits in. Invent an address ending in `.example` for each sender. Use the same domain for the same organisation throughout the seed. If a different organisation sends a message, give it a different domain. In a separate note to the owner, give each email ID and the organisation you intended it to come from, or say “unknown”. Keep that note out of the case file.
- **`author_id`.** The short ID the project owner gave you.
- **`seed_id` and `case_id`.** The owner assigns the seed ID. The case ID is the seed ID followed by `.original.0`.
- **`variant`.** Leave it as it is in the template.
- **No real data.** Invent every company, person, address and number.

[checked] Measured by hashing the full LF-terminated files with SHA-256. Old `aaf48804e1bdf4bf45f250e5902e7ce8c4d2973d3e70fab7a4eebe0e044f0ce3`. Approved `bd193e7100a8b99901311fb04fbd16e444aa6b7b4e7231be5410941011c52bb6` (8,085 UTF-8 bytes, 110 lines). Replace the entire embedded guide and check in `RP-203-sections.md`. The template and the line-count check stay unchanged. This is a revision to the accepted text. Do not replay RP-203's original create-only start checks.

## RP-205 | Keep the amount spelling and digit substitution

[checked] At `expand.py:88-106,209-223,248,297` the code implements sections 6.2, 6.6 and 6.7 as written. The public example expansion with seed 20261113 yielded `187055`, `47250` and `HF/95-62/4799`. Both amounts preserve their value. Treat generated IDs as opaque. A fiscal year embedded in an ID may become implausible. Do not describe these variants as independent human cases. Whole-unit formatting can also tip off a model. Preserve the original bytes for this generation, keep the human originals visible as their own stratum and show the generated-twin sensitivity analysis. Do not use renamed variants where year semantics affect a label. Flag them before sealing, with any exclusion rule frozen in advance.

[checked] No change to those formatting sections or pins. Recomputed `TREE_SHA256 = 9d7991a7baf7cc20d5f491eccf3922baa30213e0716999d2de0d73c458f0dbc9` and example commitment `237b895f5edaaa7ecf99c6e48871f0bab7274bf08085180bcba7fddd4488fa75`. A future formatting change requires regenerating both and checking recorder and report fixtures. **Separate hold** for exhausted IDs, mixed currencies and the invoice-count guard in the corrective contract. No implementation or new hash is assumed.

## RP-206 | Clarify existing behavior

[checked] `remitbench/seal.py:103-104` and `scripts/remitbench_seal.py:32-109` under `backend/`. I reproduced a missing-parent exception and exit 1 after deleting the recorded seed count on an example-only copy. The six computed keys come from `seal.py:40-53`. Documentation only. Neither the commitment nor the sentence fingerprints change. Prithvi's own four-command rehearsal remains separate.

## 9. Edge cases and error handling

| Case | Required behaviour |
| --- | --- |
| `dev_count` smaller than the number of owner seeds | All owner seeds are development seeds, and no other seed is |
| `dev_count` larger than the number of seeds | Every seed is a development seed, the test list is empty |
| Two runs with the same cases, owner list, count and salt | Same split |
| A sentence of fewer than five words | No fingerprint |
| The same sentence quoted, bulleted or commented | Same fingerprint, because leading and trailing non-alphanumeric characters are removed |
| `--test-out` given as a relative path that resolves into the repository | Refused |
| Parent of `--record`, `--out` or `--fingerprints` is missing | The caller must create the parent before running the command. A missing parent raises `FileNotFoundError` on write. Prior writes may remain. Inspect any partial output and use fresh destinations for a retry. |
| A computed commitment key is absent from the recorded object or has a different value | Print `commitment does NOT match` and return 1. Check all computed keys. Extra recorded keys, including `sealed_on`, are ignored. |

## RP-207 | Keep whole sentences and state the limit

[checked] `seal.py:56-88` and `leak.py:35-69`. A fabricated sentence and the same sentence prefixed with `Note: ` produced different fingerprints. Retain the current format. Short windows would expose more common word sequences and create extra false matches. Restrict access and inspect publication inputs separately. No fingerprint, commitment or example hash changes.

## 9. Edge cases and error handling

| Case | Required behaviour |
| --- | --- |
| The sentence appears with other case, extra spaces, or behind `#`, `>`, `-` or quotes | Found. Normalization removes these. |
| The sentence appears with one word changed | No match on that altered sentence. Only equality after normalization is tested. |
| A sentence of fewer than five words | Never fingerprinted, so never found |
| A file in `node_modules` or `.git` | Not read |
| A file that is not valid UTF-8 | Skipped |
| A `.json` file that does not parse | Treated as plain text only |
| A matching sentence follows a word label such as `Note:` in the same sentence, or has additional words appended | It can be missed. The label or added words change the normalized sentence. There is no substring or sliding-window search. |
| Missing fingerprint file | The loader returns an empty set. A clean scan then supplies no evidence of separation. Before using the guard for a sealed run, the owner verifies the intended file against the sealing record. |

### DD-20 replacement limit paragraph

**Limit.** The guard matches complete normalized sentences of at least five words in the covered fields and files. It can miss a verbatim passage joined to a word label or to more text, and it misses paraphrases. An empty or missing fingerprint set cannot establish separation. The owner controls access and checks the sealing artifacts independently.
