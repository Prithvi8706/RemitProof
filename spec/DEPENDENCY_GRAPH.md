# Dependency graph

A task starts only when every dependency is accepted and committed. Owner gates (`OG-n`) are defined in `PROGRESS_LEDGER.md`.

## Phase view

The phase diagram summarizes the original workstreams. The added tasks run after the original written line. See the continuation and task-level edges below.

```mermaid
flowchart TD
    OG0(["OG-0: spec accepted, branch, tag v0"]) --> P0
    P0["Phase 0: freeze and measure<br/>RP-001 to RP-005"] --> P1["Phase 1: soundness<br/>RP-101 to RP-111"]
    P1 --> P2["Phase 2: RemitBench<br/>RP-201 to RP-208"]
    P1 --> P3["Phase 3: baselines and statistics<br/>RP-301 to RP-307"]
    P2 --> P3
    P1 --> P4["Phase 4: reader study<br/>RP-401 to RP-408"]
    P3 --> P4
    P1 --> P5["Phase 5: exact solver<br/>RP-501 to RP-508"]
    P1 --> P6["Phase 6: robustness<br/>RP-601 to RP-607"]
    P4 --> P6
    P5 --> P6
    P1 --> P7["Phase 7: engineering<br/>RP-701 to RP-705"]
    P4 --> P8["Phase 8: sealed run and write-up<br/>RP-801 to RP-804"]
    P5 --> P8
    P6 --> P8
    OG6(["OG-6: pre-registration and policy choice committed"]) --> P8
```

## Critical path and evidence

[checked] The original 43-contract line sums to 174 implementation hours. The earlier estimate of a 157-hour route through RP-507 to the sealed run omitted prerequisites in the edge table. H-601 requires RP-603. RP-801 also waits for RP-408, H-205 and OG-6. No revised critical-path estimate is established for the five unestimated drafts.

Start recruiting authors and a second labeller early. The owner controls distribution, private labels, sealing and pre-registration.

## Order of the written contracts

[checked] The original line and its target totals are preserved here. Proposed new work follows RP-603. The figures are contract targets, not current results.

| Phase | Order | Suite at the end |
| --- | --- | --- |
| 0 | RP-001, RP-002, RP-003, RP-004, RP-005 | 318 passed, 8 expected failures |
| 1 | RP-101, RP-102, RP-103, RP-104, RP-107, RP-108, RP-109, RP-110, RP-105, RP-106, RP-111 | 430 passed, 1 expected failure |
| 2 | RP-201, RP-204, RP-202, RP-208, RP-203, RP-205, RP-206, RP-207 | 565 passed, 1 expected failure |
| 3 | RP-301, RP-302, RP-306, RP-304, RP-303, RP-305 | 657 passed, 1 expected failure |
| 5 | RP-501, RP-502, RP-503, RP-504, RP-505, RP-506, RP-507, RP-508 | 793 passed, 1 expected failure |
| 6 | RP-601, RP-604, RP-606, RP-605, RP-603 | 914 passed, 10 expected failures |

Do not hand two tasks to two agents at once, and do not reorder. Some tasks have no code dependency on the one before them. Their dependency is on the totals.

Phase 5 was written to start after RP-305 and joins the end of the line. The written part of Phase 6 was written to start after RP-508 and joins after it. A contract written later (Phase 4, Phase 7 onward, RP-307, RP-602 and RP-607) must state the tree it starts from. If it is written to start after RP-603, it joins the end of this line. If it is written to start on an earlier tree, every written contract after that point must be re-derived on top of it: the totals of only one line can stand.

## Proposed continuation

| Task | Phase | Depends on | Start tree | Review | Hours |
| --- | --- | --- | --- | --- | --- |
| [RP-509](tasks/RP-509.md) | 5 | RP-603, RP-501 | RP-603 | Architect | Unestimated |
| [RP-209](tasks/RP-209.md) | 2 | RP-509, RP-202 | RP-509 | Architect, then Owner | Unestimated |
| [RP-210](tasks/RP-210.md) | 2 | RP-209, RP-205 | RP-209 | Architect | Unestimated |
| [RP-309](tasks/RP-309.md) | 3 | RP-210, RP-301 | RP-210 | Architect | Unestimated |
| [RP-308](tasks/RP-308.md) | 3 | RP-309, RP-302, RP-303, RP-304, RP-305, RP-306, H-205, OG-5 | RP-309 | Architect, then Owner | Unestimated |

[checked] For RP-509 use the accepted RP-603 result plus any separately accepted specification and guide revision that leaves code and test totals unchanged. Record its actual parent and re-run the full suite. If the revision remains external, use RP-603 itself. For each later draft use the accepted tip of the previous row. Require the owner’s H-205 records and OG-5 decision at the RP-308 boundary. If owner records change the starting commit, capture that commit and rerun preflight before releasing the draft. No other task may intervene.

[checked] The four correction cards add 1, 2, 3 and 1 passing tests by design. RP-308 proposes 18 more. Conditional pairs are 914/10, 915/10, 917/10, 920/10, 921/10 and 939/10. Measure each on both interpreters before release. No old suite pin is changed. The revised RP-507 test is in the original 21 cases. An earlier insertion requires renewed derivation of every later written contract, including any new one already bound to a start.

**Owner review required.** RP-408 and RP-801 carry both RP-206 and H-205 provisionally. The source index named RP-206 while the source graph named H-205. Do not start either until the owner confirms how the two requirements are recorded. The owner’s H-205 work requires H-201, H-203, H-204, RP-207, OG-4 and the accepted RP-209 and RP-210 corrections in this proposal. H-601 is refreshed after any later mutation target change. The task table below lists direct RP successors. Human work is listed separately in the index.

## What can run in parallel

| Lane | Tasks | Condition |
| --- | --- | --- |
| Human seed work | H-201, H-202, then H-203 and H-204 | Start recruitment now. Require OG-3, accepted instructions and guide hash before distribution. |
| Live model runs | H-302 | Require RP-305, OG-5 and H-205. Record the exact prompt generation and freeze the policy and comparison inputs before sealed access. |

Phase 7 (from RP-701) opens after Phase 1 by dependency. Its contracts are not written, and the same rule applies: a contract states totals for one start tree.

## Rules for scheduling

1. One authorization-critical task in flight at a time.
2. A task that removes a probe marker runs alone, and the full suite is the first thing the reviewer runs.
3. RP-105 and RP-705 require owner lock regeneration following the input edit. For RP-505 the builder compiled the single development lock under Python 3.9 under OD-6. Owner review remains required. Nothing lands between an input change and its lock. RP-603 uses the standard library (DD-30).
4. RP-302 and RP-401 wait for `audit/v1/` (RP-111), so every later measurement is taken on the corrected verifier.
5. RP-801 runs once. A second run needs a written reason in the access log before it starts.
6. Nothing outside the written order is merged between RP-001 and RP-603 unless its contract was written for that exact start tree.

## Complete edge table

| Task | Depends on | Unblocks |
| --- | --- | --- |
| RP-001 | OG-0 | RP-002 |
| RP-002 | RP-001 | RP-003 |
| RP-003 | RP-002 | RP-004 |
| RP-004 | RP-003 | RP-005 |
| RP-005 | RP-004 | RP-101 |
| RP-101 | RP-005, OG-1 | RP-102, RP-701 |
| RP-102 | RP-101 | RP-103, RP-106, RP-501 |
| RP-103 | RP-102 | RP-104 |
| RP-104 | RP-103 | RP-107 |
| RP-105 | RP-110, OG-2 | RP-106, RP-601 |
| RP-106 | RP-105, RP-102 | RP-111, RP-506, RP-601 |
| RP-107 | RP-104 | RP-108 |
| RP-108 | RP-107 | RP-109, RP-403 |
| RP-109 | RP-108 | RP-110 |
| RP-110 | RP-109 | RP-105, RP-111, RP-407, RP-507, RP-601, RP-604, RP-605, RP-606, RP-703 |
| RP-111 | RP-110, RP-106 | RP-201, RP-401 |
| RP-201 | RP-111 | RP-204 |
| RP-202 | RP-204 | RP-208, RP-209 |
| RP-203 | RP-208 | RP-205 |
| RP-204 | RP-201 | RP-202 |
| RP-205 | RP-203 | RP-206, RP-210 |
| RP-206 | RP-205 | RP-207, RP-408, RP-801 |
| RP-207 | RP-206 | RP-301 |
| RP-208 | RP-202 | RP-203 |
| RP-209 | RP-509, RP-202 | RP-210 |
| RP-210 | RP-209, RP-205 | RP-309 |
| RP-301 | RP-207 | RP-302, RP-309 |
| RP-302 | RP-301 | RP-306, RP-308 |
| RP-303 | RP-304 | RP-305, RP-308 |
| RP-304 | RP-306 | RP-303, RP-308 |
| RP-305 | RP-303 | RP-307, RP-308, RP-405, RP-501 |
| RP-306 | RP-302 | RP-304, RP-308, RP-408 |
| RP-307 | RP-305, OG-5 | none |
| RP-308 | RP-309, RP-302, RP-303, RP-304, RP-305, RP-306, H-205, OG-5 | none |
| RP-309 | RP-210, RP-301 | RP-308 |
| RP-401 | RP-111 | RP-402, RP-403 |
| RP-402 | RP-401 | RP-404 |
| RP-403 | RP-401, RP-108 | RP-406 |
| RP-404 | RP-402 | RP-405, RP-406 |
| RP-405 | RP-404, RP-305 | RP-408 |
| RP-406 | RP-403, RP-404 | RP-407 |
| RP-407 | RP-406, RP-110 | RP-408 |
| RP-408 | RP-407, RP-405, RP-306, RP-206, H-205 | RP-602, RP-801 |
| RP-501 | RP-305, RP-102 | RP-502, RP-505, RP-509 |
| RP-502 | RP-501 | RP-503 |
| RP-503 | RP-502 | RP-504 |
| RP-504 | RP-503 | RP-505, RP-506 |
| RP-505 | RP-504, RP-501, OG-2 | RP-506 |
| RP-506 | RP-505, RP-504, RP-106 | RP-507 |
| RP-507 | RP-506, RP-110 | RP-508, RP-603, RP-801, RP-803, RP-901 |
| RP-508 | RP-507 | RP-601 |
| RP-509 | RP-603, RP-501 | RP-209 |
| RP-601 | RP-508, RP-106, RP-110, RP-105 | RP-603, RP-604, RP-605 |
| RP-602 | RP-408, H-205 | none |
| RP-603 | RP-605, RP-601, RP-507 | RP-509, RP-607 |
| RP-604 | RP-601, RP-110 | RP-606 |
| RP-605 | RP-606, RP-601, RP-110 | RP-603, RP-803 |
| RP-606 | RP-604, RP-110 | RP-605 |
| RP-607 | RP-603 | none |
| RP-701 | RP-101 | RP-702, RP-704 |
| RP-702 | RP-701 | none |
| RP-703 | RP-110 | none |
| RP-704 | RP-701 | none |
| RP-705 | OG-2 | none |
| RP-801 | RP-408, RP-507, RP-206, H-205, H-601, OG-6 | RP-802 |
| RP-802 | RP-801 | RP-804 |
| RP-803 | RP-507, RP-605 | RP-804 |
| RP-804 | RP-802, RP-803 | none |
| RP-901 | RP-507 | none |

## Task view

<details>
<summary>Task-level graph (69 RP tasks and their direct gates)</summary>

```mermaid
flowchart LR
    subgraph P0["Phase 0. Freeze and measure"]
        RP001["RP-001"]
        RP002["RP-002"]
        RP003["RP-003"]
        RP004["RP-004"]
        RP005["RP-005"]
    end
    subgraph P1["Phase 1. Close the soundness gaps"]
        RP101["RP-101"]
        RP102["RP-102"]
        RP103["RP-103"]
        RP104["RP-104"]
        RP105["RP-105"]
        RP106["RP-106"]
        RP107["RP-107"]
        RP108["RP-108"]
        RP109["RP-109"]
        RP110["RP-110"]
        RP111["RP-111"]
    end
    subgraph P2["Phase 2. RemitBench v1"]
        RP201["RP-201"]
        RP202["RP-202"]
        RP203["RP-203"]
        RP204["RP-204"]
        RP205["RP-205"]
        RP206["RP-206"]
        RP207["RP-207"]
        RP208["RP-208"]
        RP209["RP-209"]
        RP210["RP-210"]
    end
    subgraph P3["Phase 3. Baselines and statistics"]
        RP301["RP-301"]
        RP302["RP-302"]
        RP303["RP-303"]
        RP304["RP-304"]
        RP305["RP-305"]
        RP306["RP-306"]
        RP307["RP-307"]
        RP308["RP-308"]
        RP309["RP-309"]
    end
    subgraph P4["Phase 4. Reader study"]
        RP401["RP-401"]
        RP402["RP-402"]
        RP403["RP-403"]
        RP404["RP-404"]
        RP405["RP-405"]
        RP406["RP-406"]
        RP407["RP-407"]
        RP408["RP-408"]
    end
    subgraph P5["Phase 5. Exact solver"]
        RP501["RP-501"]
        RP502["RP-502"]
        RP503["RP-503"]
        RP504["RP-504"]
        RP505["RP-505"]
        RP506["RP-506"]
        RP507["RP-507"]
        RP508["RP-508"]
        RP509["RP-509"]
    end
    subgraph P6["Phase 6. Robustness"]
        RP601["RP-601"]
        RP602["RP-602"]
        RP603["RP-603"]
        RP604["RP-604"]
        RP605["RP-605"]
        RP606["RP-606"]
        RP607["RP-607"]
    end
    subgraph P7["Phase 7. Engineering"]
        RP701["RP-701"]
        RP702["RP-702"]
        RP703["RP-703"]
        RP704["RP-704"]
        RP705["RP-705"]
    end
    subgraph P8["Phase 8. Final run and write-up"]
        RP801["RP-801"]
        RP802["RP-802"]
        RP803["RP-803"]
        RP804["RP-804"]
    end
    subgraph P9["Optional"]
        RP901["RP-901"]
    end
    OG0(["OG-0"])
    OG1(["OG-1"])
    OG2(["OG-2"])
    OG5(["OG-5"])
    OG6(["OG-6"])
    H205(["H-205"])
    H601(["H-601"])
    OG0 --> RP001
    RP001 --> RP002
    RP002 --> RP003
    RP003 --> RP004
    RP004 --> RP005
    RP005 --> RP101
    OG1 --> RP101
    RP101 --> RP102
    RP102 --> RP103
    RP103 --> RP104
    RP110 --> RP105
    OG2 --> RP105
    RP105 --> RP106
    RP102 --> RP106
    RP104 --> RP107
    RP107 --> RP108
    RP108 --> RP109
    RP109 --> RP110
    RP110 --> RP111
    RP106 --> RP111
    RP111 --> RP201
    RP204 --> RP202
    RP208 --> RP203
    RP201 --> RP204
    RP203 --> RP205
    RP205 --> RP206
    RP206 --> RP207
    RP202 --> RP208
    RP509 --> RP209
    RP202 --> RP209
    RP209 --> RP210
    RP205 --> RP210
    RP207 --> RP301
    RP301 --> RP302
    RP304 --> RP303
    RP306 --> RP304
    RP303 --> RP305
    RP302 --> RP306
    RP305 --> RP307
    OG5 --> RP307
    RP309 --> RP308
    RP302 --> RP308
    RP303 --> RP308
    RP304 --> RP308
    RP305 --> RP308
    RP306 --> RP308
    H205 --> RP308
    OG5 --> RP308
    RP210 --> RP309
    RP301 --> RP309
    RP111 --> RP401
    RP401 --> RP402
    RP401 --> RP403
    RP108 --> RP403
    RP402 --> RP404
    RP404 --> RP405
    RP305 --> RP405
    RP403 --> RP406
    RP404 --> RP406
    RP406 --> RP407
    RP110 --> RP407
    RP407 --> RP408
    RP405 --> RP408
    RP306 --> RP408
    RP206 --> RP408
    H205 --> RP408
    RP305 --> RP501
    RP102 --> RP501
    RP501 --> RP502
    RP502 --> RP503
    RP503 --> RP504
    RP504 --> RP505
    RP501 --> RP505
    OG2 --> RP505
    RP505 --> RP506
    RP504 --> RP506
    RP106 --> RP506
    RP506 --> RP507
    RP110 --> RP507
    RP507 --> RP508
    RP603 --> RP509
    RP501 --> RP509
    RP508 --> RP601
    RP106 --> RP601
    RP110 --> RP601
    RP105 --> RP601
    RP408 --> RP602
    H205 --> RP602
    RP605 --> RP603
    RP601 --> RP603
    RP507 --> RP603
    RP601 --> RP604
    RP110 --> RP604
    RP606 --> RP605
    RP601 --> RP605
    RP110 --> RP605
    RP604 --> RP606
    RP110 --> RP606
    RP603 --> RP607
    RP101 --> RP701
    RP701 --> RP702
    RP110 --> RP703
    RP701 --> RP704
    OG2 --> RP705
    RP408 --> RP801
    RP507 --> RP801
    RP206 --> RP801
    H205 --> RP801
    H601 --> RP801
    OG6 --> RP801
    RP801 --> RP802
    RP507 --> RP803
    RP605 --> RP803
    RP802 --> RP804
    RP803 --> RP804
    RP507 --> RP901

```

</details>
