"""Outcomes of decisions against gold labels, and the metrics built from them."""

from typing import Dict, List, Mapping, Optional, Sequence, Set, Tuple

from remitbench.schema import BenchCase
from remitbench.stats import clopper_pearson, cluster_bootstrap, upper_bound, wilson
from remitbench.systems import SystemDecision


OUTCOMES = ("correct_allocation", "wrong_allocation", "correct_review", "false_escalation")


def outcome(case: BenchCase, decision: SystemDecision) -> str:
    gold = case.gold
    if decision.action == "allocate":
        if (
            gold.decision == "allocate"
            and decision.customer_id == gold.customer_id
            and decision.invoice_ids == tuple(sorted(gold.invoice_ids))
            and decision.credit_ids == tuple(sorted(gold.credit_ids))
        ):
            return "correct_allocation"
        return "wrong_allocation"
    if gold.decision == "review":
        return "correct_review"
    return "false_escalation"


def check_complete(cases: Sequence[BenchCase], decisions: Mapping[str, SystemDecision]) -> None:
    case_ids = {case.case_id for case in cases}
    missing = sorted(case_id for case_id in case_ids if case_id not in decisions)
    if missing:
        raise ValueError(f"{len(missing)} cases have no decision; first: {missing[0]}")
    extra = sorted(case_id for case_id in decisions if case_id not in case_ids)
    if extra:
        raise ValueError(f"{len(extra)} decisions name unknown cases; first: {extra[0]}")


def easy_case_ids(cases: Sequence[BenchCase], rules_only_decisions: Mapping[str, SystemDecision]) -> Set[str]:
    return {
        case.case_id
        for case in cases
        if outcome(case, rules_only_decisions[case.case_id]) == "correct_allocation"
    }


def _proportion(
    k: int, n: int, groups: List[Tuple[int, int]], exact: bool
) -> Optional[dict]:
    if n == 0:
        return None
    result: dict = {"k": k, "n": n, "rate": k / n}
    if exact:
        result["interval_95"] = list(clopper_pearson(k, n))
        result["upper_95_one_sided"] = upper_bound(k, n)
    else:
        result["interval_95"] = list(wilson(k, n))
    bootstrap = cluster_bootstrap(groups)
    if bootstrap is None:
        result["seed_interval_95"] = None
        result["seed_resamples_kept"] = 0
    else:
        result["seed_interval_95"] = [bootstrap[0], bootstrap[1]]
        result["seed_resamples_kept"] = bootstrap[2]
    return result


def _empty_counts() -> Dict[str, int]:
    counts = {name: 0 for name in OUTCOMES}
    counts["cases"] = 0
    counts["gold_allocate"] = 0
    counts["gold_review"] = 0
    return counts


def metrics(cases: Sequence[BenchCase], decisions: Mapping[str, SystemDecision]) -> dict:
    total = _empty_counts()
    per_seed: Dict[str, Dict[str, int]] = {}
    for case in cases:
        result = outcome(case, decisions[case.case_id])
        seed = per_seed.setdefault(case.seed_id, _empty_counts())
        for counts in (total, seed):
            counts[result] += 1
            counts["cases"] += 1
            counts["gold_" + case.gold.decision] += 1
    seeds = [per_seed[seed_id] for seed_id in sorted(per_seed)]

    def allocations(counts: Dict[str, int]) -> int:
        return counts["correct_allocation"] + counts["wrong_allocation"]

    return {
        "cases": total["cases"],
        "seeds": len(per_seed),
        "gold_allocate": total["gold_allocate"],
        "gold_review": total["gold_review"],
        "outcomes": {name: total[name] for name in OUTCOMES},
        "false_authorization": _proportion(
            total["wrong_allocation"],
            total["cases"],
            [(seed["wrong_allocation"], seed["cases"]) for seed in seeds],
            True,
        ),
        "automation_error": _proportion(
            total["wrong_allocation"],
            allocations(total),
            [(seed["wrong_allocation"], allocations(seed)) for seed in seeds],
            True,
        ),
        "coverage": _proportion(
            total["correct_allocation"],
            total["gold_allocate"],
            [(seed["correct_allocation"], seed["gold_allocate"]) for seed in seeds],
            False,
        ),
        "correct_review": _proportion(
            total["correct_review"],
            total["gold_review"],
            [(seed["correct_review"], seed["gold_review"]) for seed in seeds],
            False,
        ),
    }
