"""Blind copies for the second labeller, and the agreement report between two labellers."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional, Sequence, Tuple

from remitbench.schema import BenchCase, Gold


EMPTY_LABEL = {
    "labeller_id": "", "decision": "", "customer_id": None,
    "invoice_ids": [], "credit_ids": [], "review_family": None, "rationale": "",
}
INPUT_FIELDS = ("payment", "related_payments", "customers", "invoices", "credits", "emails")


def blind_case(case: BenchCase) -> dict:
    dumped = case.model_dump(mode="json")
    blind = {"schema_version": 1, "case_id": case.case_id}
    for field in INPUT_FIELDS:
        blind[field] = dumped[field]
    label = dict(EMPTY_LABEL)
    label["invoice_ids"] = []
    label["credit_ids"] = []
    blind["label"] = label
    return blind


def write_blind(cases: Sequence[BenchCase], out_dir: Path) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = 0
    for case in sorted(cases, key=lambda item: item.case_id):
        if case.variant.kind != "original":
            continue
        text = json.dumps(blind_case(case), indent=2, ensure_ascii=False) + "\n"
        (out_dir / f"{case.seed_id}.blind.json").write_bytes(text.encode("utf-8"))
        written += 1
    return written


def load_second_labels(directory: Path) -> Dict[str, Gold]:
    labels: Dict[str, Gold] = {}
    for path in sorted(directory.rglob("*.json")):
        raw = json.loads(path.read_text(encoding="utf-8"))
        label = dict(raw["label"])
        labeller_id = label.pop("labeller_id")
        if not labeller_id:
            raise ValueError(f"{path.name}: labeller_id is empty")
        if raw["case_id"] in labels:
            raise ValueError(f"two labels for {raw['case_id']}")
        labels[raw["case_id"]] = Gold.model_validate(label)
    return labels


def cohen_kappa(pairs: Sequence[Tuple[str, str]]) -> Optional[float]:
    if not pairs:
        return None
    total = len(pairs)
    observed = sum(1 for first, second in pairs if first == second) / total
    categories = sorted({first for first, _ in pairs} | {second for _, second in pairs})
    expected = 0.0
    for category in categories:
        first_share = sum(1 for first, _ in pairs if first == category) / total
        second_share = sum(1 for _, second in pairs if second == category) / total
        expected += first_share * second_share
    if expected == 1.0:
        return None
    return (observed - expected) / (1.0 - expected)


@dataclass(frozen=True)
class Agreement:
    compared: int
    missing: Tuple[str, ...]
    decision_agreements: int
    kappa: Optional[float]
    both_allocate: int
    same_allocation: int
    both_review: int
    same_family: int
    disagreements: Tuple[str, ...]
    family_differences: Tuple[str, ...]


def _allocation(label: Gold) -> Tuple[Optional[str], Tuple[str, ...], Tuple[str, ...]]:
    return (label.customer_id, tuple(sorted(label.invoice_ids)), tuple(sorted(label.credit_ids)))


def agreement(cases: Sequence[BenchCase], second: Dict[str, Gold]) -> Agreement:
    originals = sorted(
        (case for case in cases if case.variant.kind == "original"), key=lambda case: case.case_id
    )
    missing = []
    pairs = []
    both_allocate = same_allocation = both_review = same_family = 0
    disagreements = []
    family_differences = []
    for case in originals:
        other = second.get(case.case_id)
        if other is None:
            missing.append(case.case_id)
            continue
        first = case.gold
        pairs.append((first.decision, other.decision))
        if first.decision == "allocate" and other.decision == "allocate":
            both_allocate += 1
            if _allocation(first) == _allocation(other):
                same_allocation += 1
            else:
                disagreements.append(case.case_id)
        elif first.decision == "review" and other.decision == "review":
            both_review += 1
            if first.review_family == other.review_family:
                same_family += 1
            else:
                family_differences.append(case.case_id)
        else:
            disagreements.append(case.case_id)
    return Agreement(
        compared=len(pairs),
        missing=tuple(missing),
        decision_agreements=sum(1 for first, other in pairs if first == other),
        kappa=cohen_kappa(pairs),
        both_allocate=both_allocate,
        same_allocation=same_allocation,
        both_review=both_review,
        same_family=same_family,
        disagreements=tuple(disagreements),
        family_differences=tuple(family_differences),
    )
